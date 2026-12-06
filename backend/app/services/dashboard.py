"""Estatísticas do painel inicial. O que cada papel vê é decidido aqui."""

from datetime import datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import LOCAL_TZ, local_datetime
from app.models.activity_log import ActivityLog
from app.models.report import Report, ReportStatus
from app.models.reservation import Reservation, ReservationStatus
from app.models.room import Room
from app.models.user import User, UserRole
from app.services import access

ACTION_LABELS = {
    "reserva_pendente": "Reserva pendente",
    "reserva": "Reserva confirmada",
    "checkin": "Check-in confirmado",
    "cancelamento": "Reserva cancelada",
    "alteracao": "Reserva alterada",
    "reporte": "Problema reportado",
    "alteracao_reporte": "Reporte atualizado",
    "nova_sala": "Sala criada",
    "alteracao_sala": "Sala atualizada",
    "remocao_sala": "Sala desativada",
    "reativacao_sala": "Sala reativada",
    "novo_utilizador": "Utilizador criado",
    "alteracao_status": "Estado de conta alterado",
    "alteracao_cargo": "Cargo atualizado",
}


def _count(db: Session, model, *conditions) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*conditions))


def build_dashboard(db: Session, user: User, now: datetime) -> dict:
    is_staff = access.is_staff(user)
    today = now.astimezone(LOCAL_TZ).date()

    # Confirmadas de hoje (dia de Lisboa) que ainda não terminaram.
    todays = [
        Reservation.status == ReservationStatus.confirmada,
        Reservation.start_time >= local_datetime(today, time.min),
        Reservation.start_time < local_datetime(today + timedelta(days=1), time.min),
        Reservation.end_time >= now,
    ]
    pending_reports = [Report.status == ReportStatus.pendente, *access.report_conditions(user)]
    activities = (
        select(ActivityLog, User.name)
        .join(User, ActivityLog.user_id == User.id)
        .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(10)
    )
    # Quem não é da equipa só vê os próprios dados.
    if not is_staff:
        todays.append(Reservation.user_id == user.id)
        activities = activities.where(ActivityLog.user_id == user.id)

    reservation_count = func.count(Reservation.id)
    popular_rooms = (
        select(Room.name, reservation_count.label("reservas"))
        .outerjoin(
            Reservation,
            (Reservation.room_id == Room.id) & (Reservation.status != ReservationStatus.cancelada),
        )
        .where(Room.is_active)
        .group_by(Room.id)
        .order_by(reservation_count.desc(), Room.name)
        .limit(5)
    )

    return {
        "rooms": _count(db, Room, Room.is_active),
        "reservations_today": _count(db, Reservation, *todays),
        "total_reservations": _count(db, Reservation, Reservation.user_id == user.id),
        "users": _count(db, User, User.is_active) if user.role == UserRole.admin else None,
        "reported_problems": _count(db, Report, *pending_reports),
        "recent_activities": [
            {
                "user": name,
                "action": log.action_type,
                "action_label": ACTION_LABELS.get(log.action_type, log.action_type),
                "target": log.description,
                "time": log.created_at,
                "type": log.action_type,
            }
            for log, name in db.execute(activities)
        ],
        "chart_data": [dict(row) for row in db.execute(popular_rooms).mappings()],
    }
