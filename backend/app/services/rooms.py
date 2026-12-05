"""Consultas sobre salas. Separadas das rotas para o assistente de IA as poder reutilizar."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Row, case, exists, func, literal_column, select
from sqlalchemy.orm import Session

from app.models.reservation import Reservation, ReservationStatus
from app.models.room import Room


def _period():
    """O intervalo [início, fim) da reserva, igual ao da regra que impede sobreposições.

    Escrito assim (e não com duas comparações) para a base de dados poder usar o índice dessa
    regra: com muitas reservas por sala, as comparações obrigavam a ler todas.
    """
    return func.tstzrange(Reservation.start_time, Reservation.end_time, literal_column("'[)'"))


def _has_reservation(*conditions):
    """Há uma reserva não cancelada desta sala que cumpre as condições?"""
    return exists().where(
        Reservation.room_id == Room.id,
        Reservation.status != ReservationStatus.cancelada,
        *conditions,
    )


def list_active_with_status(db: Session) -> Sequence[Row[tuple[Room, str]]]:
    in_use = _has_reservation(_period().op("@>")(func.now()))
    status = case((in_use, "em_curso"), else_="disponivel")
    query = select(Room, status.label("status")).where(Room.is_active).order_by(Room.name)
    return db.execute(query).all()


def find_available(db: Session, start: datetime, end: datetime) -> Sequence[Room]:
    """Salas ativas sem reservas que se sobreponham ao intervalo [start, end)."""
    wanted = func.tstzrange(start, end, literal_column("'[)'"))
    overlapping = _has_reservation(_period().op("&&")(wanted))
    query = select(Room).where(Room.is_active, ~overlapping).order_by(Room.name)
    return db.scalars(query).all()
