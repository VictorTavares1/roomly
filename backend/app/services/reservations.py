"""Regras de negócio das reservas.

Não dependem do FastAPI, para serem usadas pelas rotas e, no R2, pelo assistente de IA.
O utilizador recebido aqui vem sempre do token, nunca do pedido nem do modelo.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, and_, exists, func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core import config
from app.core.time import LOCAL_TZ
from app.models.reservation import Reservation, ReservationStatus, overlapping
from app.models.room import Room
from app.models.user import User, UserRole
from app.services.activity import log_activity

MIN_DURATION = timedelta(minutes=15)
CHANGE_NOTICE = timedelta(minutes=15)  # antecedência para editar ou cancelar
CHECKIN_BEFORE = timedelta(minutes=5)
CHECKIN_AFTER = timedelta(minutes=15)


# Espaço dos bloqueios por utilizador (pg_advisory_xact_lock com duas chaves).
QUOTA_LOCK = 1

# Código SQLSTATE do PostgreSQL para "deadlock detected".
DEADLOCK_DETECTED = "40P01"


class ReservationError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def now_utc() -> datetime:
    return datetime.now(UTC)


def open_reservations() -> ColumnElement[bool]:
    """Condição das reservas "ativas": não canceladas e ainda por terminar.

    Uma só definição, usada no limite de reservas por utilizador e ao desativar uma sala.
    """
    return and_(
        Reservation.status != ReservationStatus.cancelada,
        Reservation.end_time > now_utc(),
    )


def _hour(value: datetime) -> str:
    return value.astimezone(LOCAL_TZ).strftime("%H:%M")


def expire_pending(db: Session) -> int:
    """Cancela as reservas pendentes cuja janela de check-in já passou."""
    # Um único UPDATE ... RETURNING: dois pedidos em simultâneo não registam a mesma reserva.
    expired = db.execute(
        update(Reservation)
        .where(
            Reservation.status == ReservationStatus.pendente,
            Reservation.start_time < now_utc() - CHECKIN_AFTER,
        )
        .values(status=ReservationStatus.cancelada)
        .returning(Reservation.user_id, Reservation.room_id, Reservation.start_time)
    ).all()
    for user_id, room_id, start in expired:
        room = db.get(Room, room_id)
        log_activity(
            db,
            user_id,
            "cancelamento",
            f'"{room.name}" — reserva das {_hour(start)} cancelada por falta de check-in',
        )
    db.commit()
    return len(expired)


def _check_times(start: datetime, end: datetime) -> None:
    if start < now_utc():
        raise ReservationError(400, "Não é possível reservar uma data/hora que já passou.")
    if end - start < MIN_DURATION:
        raise ReservationError(400, "A reserva deve ter pelo menos 15 minutos de duração.")


def _check_limits(db: Session, user: User, start: datetime, end: datetime, adds_one: bool) -> None:
    """Duração, antecedência e número de reservas ativas. O administrador está isento.

    É a mesma função para a API e para o assistente (que usa este serviço).
    """
    if user.role == UserRole.admin:
        return
    if end - start > timedelta(hours=config.RESERVATION_MAX_HOURS):
        raise ReservationError(
            400, f"Uma reserva pode durar no máximo {config.RESERVATION_MAX_HOURS:g} horas."
        )
    if start > now_utc() + timedelta(days=config.RESERVATION_MAX_DAYS_AHEAD):
        raise ReservationError(
            400,
            f"Só é possível reservar com até {config.RESERVATION_MAX_DAYS_AHEAD} dias "
            "de antecedência.",
        )
    if adds_one:
        # Bloqueio por utilizador até ao commit: sem ele, dois pedidos simultâneos contavam o
        # mesmo número de reservas e passavam os dois (é o mesmo padrão do limite de login).
        db.execute(select(func.pg_advisory_xact_lock(QUOTA_LOCK, user.id)))
        active = db.scalar(
            select(func.count())
            .select_from(Reservation)
            .where(Reservation.user_id == user.id, open_reservations())
        )
        if active >= config.RESERVATION_MAX_ACTIVE:
            raise ReservationError(
                409,
                f"Já tens {config.RESERVATION_MAX_ACTIVE} reservas ativas. "
                "Cancela uma antes de criares outra.",
            )


def _get_active_room(db: Session, room_id: int) -> Room:
    room = db.get(Room, room_id)
    if room is None or not room.is_active:
        raise ReservationError(404, "Sala não encontrada.")
    return room


def _commit_or_conflict(db: Session) -> None:
    """A base de dados é quem garante que não há sobreposições."""
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if error.orig.diag.constraint_name == "reservations_no_overlap":
            raise ReservationError(409, "Sala ocupada neste horário!") from None
        raise
    except OperationalError as error:
        db.rollback()
        # Duas reservas sobrepostas a entrar exatamente ao mesmo tempo: cada uma espera pela
        # outra, o PostgreSQL deteta o bloqueio e aborta uma delas. Para quem perdeu, o resultado
        # é o mesmo de quando a sala já estava ocupada.
        if getattr(error.orig, "sqlstate", None) == DEADLOCK_DETECTED:
            raise ReservationError(409, "Sala ocupada neste horário!") from None
        raise


def check_new_reservation(
    db: Session, user: User, room_id: int, start: datetime, end: datetime
) -> Room:
    """Todas as regras de uma reserva nova, sem gravar nada.

    A API usa-a antes de gravar; o assistente usa-a para propor uma reserva, que só é gravada
    quando o utilizador a confirma (pelo mesmo POST /api/reservations, que volta a verificar).
    """
    expire_pending(db)  # uma reserva expirada não pode continuar a bloquear a sala
    _check_times(start, end)
    room = _get_active_room(db, room_id)
    _check_limits(db, user, start, end, adds_one=True)
    taken = db.scalar(
        select(
            exists().where(
                Reservation.room_id == room.id,
                Reservation.status != ReservationStatus.cancelada,
                overlapping(start, end),
            )
        )
    )
    if taken:  # a base de dados continua a ser a garantia final (pedidos simultâneos)
        raise ReservationError(409, "Sala ocupada neste horário!")
    return room


def create_reservation(
    db: Session, user: User, room_id: int, start: datetime, end: datetime, purpose: str
) -> Reservation:
    room = check_new_reservation(db, user, room_id, start, end)
    reservation = Reservation(
        user_id=user.id, room_id=room.id, start_time=start, end_time=end, purpose=purpose
    )
    db.add(reservation)
    log_activity(db, user.id, "reserva_pendente", f'"{room.name}" — {_hour(start)} às {_hour(end)}')
    _commit_or_conflict(db)
    return reservation


def _get_changeable(db: Session, user: User, reservation_id: int, verb: str) -> Reservation:
    """Reserva que este utilizador ainda pode alterar ou cancelar."""
    reservation = db.get(Reservation, reservation_id)
    if reservation is None:
        raise ReservationError(404, "Reserva não encontrada.")
    is_admin = user.role == UserRole.admin
    if reservation.user_id != user.id and not is_admin:
        raise ReservationError(403, f"Sem permissão para {verb} esta reserva.")
    if reservation.status == ReservationStatus.cancelada:
        raise ReservationError(400, "Esta reserva já está cancelada.")
    if not is_admin and reservation.start_time - now_utc() < CHANGE_NOTICE:
        raise ReservationError(
            400, f"Não é possível {verb} uma reserva com menos de 15 minutos de antecedência."
        )
    return reservation


def update_reservation(
    db: Session,
    user: User,
    reservation_id: int,
    room_id: int,
    start: datetime,
    end: datetime,
    purpose: str,
) -> None:
    expire_pending(db)
    reservation = _get_changeable(db, user, reservation_id, "editar")
    _check_times(start, end)
    room = _get_active_room(db, room_id)
    _check_limits(db, user, start, end, adds_one=False)  # editar não aumenta o número
    reservation.room_id = room.id
    reservation.start_time = start
    reservation.end_time = end
    reservation.purpose = purpose
    # Depois de editada, é preciso fazer check-in outra vez.
    reservation.status = ReservationStatus.pendente
    reservation.confirmed_at = None
    log_activity(db, user.id, "alteracao", f"Reserva #{reservation.id} — {purpose[:40]}")
    _commit_or_conflict(db)


def cancel_reservation(db: Session, user: User, reservation_id: int) -> None:
    expire_pending(db)
    reservation = _get_changeable(db, user, reservation_id, "cancelar")
    room = db.get(Room, reservation.room_id)
    reservation.status = ReservationStatus.cancelada  # não se apaga, para manter o histórico
    log_activity(
        db,
        user.id,
        "cancelamento",
        f'"{room.name}" — reserva das {_hour(reservation.start_time)} cancelada',
    )
    db.commit()


def _confirm(reservation: Reservation) -> None:
    reservation.status = ReservationStatus.confirmada
    reservation.confirmed_at = now_utc()


def check_in(db: Session, user: User, qr_token: str) -> tuple[Reservation, Room]:
    expire_pending(db)
    room = db.scalar(select(Room).where(Room.qr_token == qr_token.strip(), Room.is_active))
    if room is None:
        raise ReservationError(404, "QR Code inválido.")
    now = now_utc()
    reservation = db.scalar(
        select(Reservation)
        .where(
            Reservation.user_id == user.id,
            Reservation.room_id == room.id,
            Reservation.status == ReservationStatus.pendente,
            # Desde 5 minutos antes do início até 15 minutos depois.
            Reservation.start_time.between(now - CHECKIN_AFTER, now + CHECKIN_BEFORE),
        )
        .order_by(Reservation.start_time)
        .limit(1)
        .with_for_update()
    )
    if reservation is None:
        raise ReservationError(
            404, "Não tens nenhuma reserva pendente para esta sala neste horário."
        )
    _confirm(reservation)
    log_activity(
        db,
        user.id,
        "reserva",
        f'Check-in em "{room.name}" — reserva das {_hour(reservation.start_time)} confirmada',
    )
    db.commit()
    return reservation, room


def confirm_manually(db: Session, admin: User, reservation_id: int) -> None:
    expire_pending(db)
    reservation = db.get(Reservation, reservation_id, with_for_update=True)
    if reservation is None:
        raise ReservationError(404, "Reserva não encontrada.")
    if reservation.status == ReservationStatus.confirmada:
        raise ReservationError(400, "Esta reserva já está confirmada.")
    if reservation.status == ReservationStatus.cancelada:
        raise ReservationError(400, "Não é possível confirmar uma reserva cancelada.")
    # A mesma janela do check-in: confirmar uma reserva futura tirava-lhe a expiração automática.
    now = now_utc()
    if not now - CHECKIN_AFTER <= reservation.start_time <= now + CHECKIN_BEFORE:
        raise ReservationError(
            400, "Só é possível confirmar entre 5 minutos antes e 15 minutos depois do início."
        )
    room = db.get(Room, reservation.room_id)
    _confirm(reservation)
    log_activity(
        db,
        admin.id,
        "checkin",
        f'Confirmação manual de "{room.name}" — '
        f"reserva das {_hour(reservation.start_time)} (por admin)",
    )
    db.commit()
