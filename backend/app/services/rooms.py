"""Consultas sobre salas. Separadas das rotas para o assistente de IA as poder reutilizar."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Row, case, exists, func, select
from sqlalchemy.orm import Session

from app.models.reservation import Reservation, ReservationStatus
from app.models.room import Room


def _has_reservation(*conditions):
    """Há uma reserva não cancelada desta sala que cumpre as condições?"""
    return exists().where(
        Reservation.room_id == Room.id,
        Reservation.status != ReservationStatus.cancelada,
        *conditions,
    )


def list_active_with_status(db: Session) -> Sequence[Row[tuple[Room, str]]]:
    in_use = _has_reservation(
        Reservation.start_time <= func.now(), Reservation.end_time > func.now()
    )
    status = case((in_use, "em_curso"), else_="disponivel")
    query = select(Room, status.label("status")).where(Room.is_active).order_by(Room.name)
    return db.execute(query).all()


def find_available(db: Session, start: datetime, end: datetime) -> Sequence[Room]:
    """Salas ativas sem reservas que se sobreponham ao intervalo [start, end)."""
    overlapping = _has_reservation(Reservation.start_time < end, Reservation.end_time > start)
    query = select(Room).where(Room.is_active, ~overlapping).order_by(Room.name)
    return db.scalars(query).all()
