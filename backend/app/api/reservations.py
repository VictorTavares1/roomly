import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, get_current_user, require_roles
from app.core.time import local_datetime
from app.models.reservation import Reservation, ReservationStatus, overlapping
from app.models.room import Room
from app.models.user import User, UserRole
from app.schemas.auth import Message
from app.schemas.reservations import (
    CalendarEvent,
    CheckInRequest,
    CheckInResponse,
    MyReservation,
    ReservationAdminView,
    ReservationData,
    ReservationId,
    ReservationPublic,
    ReservationUpdate,
    RoomReservation,
)
from app.services import access
from app.services import reservations as service

router = APIRouter(
    prefix="/api/reservations", tags=["reservations"], dependencies=[Depends(get_current_user)]
)

AdminUser = Annotated[User, Depends(require_roles(UserRole.admin))]
StaffUser = Annotated[User, Depends(require_roles(UserRole.admin, UserRole.funcionario))]

# Reserva com os nomes da sala e do utilizador, que o frontend mostra.
with_names = (
    select(
        *Reservation.__table__.columns,
        Room.name.label("room_name"),
        Room.type.label("room_type"),
        User.name.label("user_name"),
    )
    .join(Room, Reservation.room_id == Room.id)
    .join(User, Reservation.user_id == User.id)
)
not_cancelled = Reservation.status != ReservationStatus.cancelada

# As listas de reservas pedem sempre uma janela de datas: nunca o histórico inteiro.
MAX_WINDOW_DAYS = 62


def date_window(start: dt.date, end: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """A janela [start, end) em hora de Lisboa, com tamanho limitado (o fim é exclusivo)."""
    if end <= start:
        raise HTTPException(400, "A data de fim tem de ser depois da data de início.")
    if (end - start).days > MAX_WINDOW_DAYS:
        raise HTTPException(400, f"O intervalo máximo é de {MAX_WINDOW_DAYS} dias.")
    return local_datetime(start, dt.time.min), local_datetime(end, dt.time.min)


def fetch(db: DbSession, query) -> list[dict]:
    return [dict(row) for row in db.execute(query).mappings()]


def as_seen_by(viewer: User, rows: list[dict], detailed: type[BaseModel]) -> list[BaseModel]:
    """Cada reserva no formato que esta pessoa pode ver (a regra está em services/access.py)."""
    return [
        detailed(**row)
        if access.sees_reservation_details(viewer, row["user_id"])
        else ReservationPublic(**row)
        for row in rows
    ]


@router.post("", status_code=201)
def create(data: ReservationData, db: DbSession, user: CurrentUser) -> Message:
    service.create_reservation(db, user, data.room_id, data.start_time, data.end_time, data.purpose)
    return Message(mensagem="Reserva criada com sucesso!")


@router.put("")
def update(data: ReservationUpdate, db: DbSession, user: CurrentUser) -> Message:
    service.update_reservation(
        db, user, data.id, data.room_id, data.start_time, data.end_time, data.purpose
    )
    return Message(mensagem="Reserva atualizada com sucesso!")


@router.delete("")
def cancel(data: ReservationId, db: DbSession, user: CurrentUser) -> Message:
    service.cancel_reservation(db, user, data.id)
    return Message(mensagem="Reserva cancelada com sucesso!")


@router.post("/checkin")
def check_in(data: CheckInRequest, db: DbSession, user: CurrentUser) -> CheckInResponse:
    reservation, room = service.check_in(db, user, data.qr_token)
    return CheckInResponse(
        mensagem=f"Check-in confirmado! Boa utilização da {room.name}.",
        reservation_id=reservation.id,
        room_name=room.name,
        start_time=reservation.start_time,
        end_time=reservation.end_time,
    )


@router.post("/confirm-manual")
def confirm_manual(data: ReservationId, db: DbSession, admin: AdminUser) -> Message:
    service.confirm_manually(db, admin, data.id)
    return Message(mensagem="Reserva confirmada manualmente.")


@router.get("/my")
def my_reservations(db: DbSession, user: CurrentUser) -> list[MyReservation]:
    service.expire_pending(db)
    query = with_names.where(Reservation.user_id == user.id).order_by(Reservation.start_time.desc())
    now = service.now_utc()
    return [MyReservation(**row, is_past=row["end_time"] < now) for row in fetch(db, query)]


@router.get("/all")
def all_reservations(db: DbSession, staff: StaffUser) -> list[ReservationAdminView]:
    service.expire_pending(db)
    return fetch(db, with_names.order_by(Reservation.start_time.desc()))


@router.get("/calendar")
def calendar(
    db: DbSession, user: CurrentUser, start: dt.date, end: dt.date
) -> list[CalendarEvent | ReservationPublic]:
    window_start, window_end = date_window(start, end)
    service.expire_pending(db)
    query = with_names.where(not_cancelled, overlapping(window_start, window_end))
    return as_seen_by(user, fetch(db, query.order_by(Reservation.start_time)), CalendarEvent)


@router.get("/by-room")
def by_room(
    db: DbSession,
    user: CurrentUser,
    room_id: Annotated[int, Query(gt=0)],
    start: dt.date,
    end: dt.date,
) -> list[RoomReservation | ReservationPublic]:
    """As reservas atuais e futuras de uma sala, numa janela de datas (filtrada aqui)."""
    window_start, window_end = date_window(start, end)
    service.expire_pending(db)
    query = with_names.where(
        Reservation.room_id == room_id,
        not_cancelled,
        Reservation.end_time >= service.now_utc(),
        overlapping(window_start, window_end),
    ).order_by(Reservation.start_time)
    return as_seen_by(user, fetch(db, query), RoomReservation)
