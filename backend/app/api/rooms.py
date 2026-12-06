import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select

from app.api.deps import DbSession, get_current_user, require_roles
from app.core.time import local_datetime
from app.models.reservation import Reservation
from app.models.room import Room
from app.models.user import User, UserRole
from app.schemas.auth import Message
from app.schemas.rooms import (
    QRCodesResponse,
    RoomData,
    RoomOut,
    RoomQRCode,
    RoomRef,
    RoomUpdate,
    RoomWithStatus,
)
from app.services import reservations as reservation_service
from app.services import rooms as room_service
from app.services.activity import log_activity

# Todas as rotas de salas exigem sessão iniciada.
router = APIRouter(prefix="/api/rooms", tags=["rooms"], dependencies=[Depends(get_current_user)])

AdminUser = Annotated[User, Depends(require_roles(UserRole.admin))]
StaffUser = Annotated[User, Depends(require_roles(UserRole.admin, UserRole.funcionario))]


def get_active_room(db: DbSession, room_id: int) -> Room:
    room = db.get(Room, room_id)
    if room is None or not room.is_active:
        raise HTTPException(404, "Sala não encontrada.")
    return room


@router.get("")
def list_rooms(db: DbSession) -> list[RoomWithStatus]:
    reservation_service.expire_pending(db)
    return [
        RoomWithStatus(**RoomOut.model_validate(room).model_dump(), status=status)
        for room, status in room_service.list_active_with_status(db)
    ]


@router.get("/available")
def available_rooms(
    db: DbSession, date: dt.date, start_time: dt.time, end_time: dt.time
) -> list[RoomWithStatus]:
    start, end = local_datetime(date, start_time), local_datetime(date, end_time)
    if end <= start:
        raise HTTPException(400, "A hora de fim tem de ser depois da hora de início.")
    reservation_service.expire_pending(db)
    return [
        RoomWithStatus(**RoomOut.model_validate(room).model_dump(), status="disponivel")
        for room in room_service.find_available(db, start, end)
    ]


@router.get("/qrcodes")
def room_qrcodes(db: DbSession, user: StaffUser) -> QRCodesResponse:
    rooms = db.scalars(select(Room).where(Room.is_active).order_by(Room.name)).all()
    return QRCodesResponse(mensagem="OK", rooms=[RoomQRCode.model_validate(r) for r in rooms])


@router.get("/inactive")
def inactive_rooms(db: DbSession, admin: AdminUser) -> list[RoomOut]:
    """Salas desativadas, para o admin as poder reativar."""
    rooms = db.scalars(select(Room).where(~Room.is_active).order_by(Room.name)).all()
    return [RoomOut.model_validate(room) for room in rooms]


@router.post("", status_code=201)
def create_room(data: RoomData, db: DbSession, admin: AdminUser) -> Message:
    db.add(Room(**data.model_dump()))
    log_activity(db, admin.id, "nova_sala", f'Sala "{data.name}" criada (cap. {data.capacity})')
    db.commit()
    return Message(mensagem="Sala criada com sucesso!")


@router.put("")
def update_room(data: RoomUpdate, db: DbSession, admin: AdminUser) -> Message:
    room = get_active_room(db, data.id)
    for field, value in data.model_dump(exclude={"id"}).items():
        setattr(room, field, value)
    log_activity(db, admin.id, "alteracao_sala", f'Sala "{data.name}" atualizada')
    db.commit()
    return Message(mensagem="Sala atualizada com sucesso!")


@router.delete("")
def deactivate_room(data: RoomRef, db: DbSession, admin: AdminUser) -> Message:
    room = get_active_room(db, data.id)
    # Uma sala desativada deixa de aceitar o check-in por QR: as reservas que ainda estão por
    # terminar ficariam presas. O administrador cancela-as primeiro, de forma explícita.
    open_count = db.scalar(
        select(func.count())
        .select_from(Reservation)
        .where(Reservation.room_id == room.id, reservation_service.open_reservations())
    )
    if open_count:
        raise HTTPException(
            409,
            f"Esta sala tem reservas ativas ({open_count}). "
            "Cancela-as em Gerir Reservas antes de a desativar.",
        )
    room.is_active = False  # desativa em vez de apagar, para manter o histórico
    log_activity(db, admin.id, "remocao_sala", f'Sala "{room.name}" desativada')
    db.commit()
    return Message(mensagem="Sala desativada com sucesso!")


@router.put("/reactivate")
def reactivate_room(data: RoomRef, db: DbSession, admin: AdminUser) -> Message:
    room = db.get(Room, data.id)
    if room is None:
        raise HTTPException(404, "Sala não encontrada.")
    if room.is_active:
        raise HTTPException(409, "A sala já está ativa.")
    room.is_active = True
    log_activity(db, admin.id, "reativacao_sala", f'Sala "{room.name}" reativada')
    db.commit()
    return Message(mensagem="Sala reativada com sucesso!")
