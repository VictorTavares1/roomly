import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.reservation import Reservation, ReservationStatus
from app.models.room import Room, RoomType
from app.models.user import User

TEN = datetime(2030, 1, 7, 10, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)


def make_user() -> User:
    return User(name="Teste", email="teste@example.com", password_hash="hash-falso")


def make_reservation(user, room, start, end, **extra) -> Reservation:
    return Reservation(
        user_id=user.id,
        room_id=room.id,
        start_time=start,
        end_time=end,
        purpose="Aula de teste",
        **extra,
    )


def violated_constraint(error: pytest.ExceptionInfo[IntegrityError]) -> str:
    return error.value.orig.diag.constraint_name


@pytest.fixture
def user(session):
    user = make_user()
    session.add(user)
    session.commit()
    return user


@pytest.fixture
def room(session):
    room = Room(name="Sala 101", capacity=20)
    session.add(room)
    session.commit()
    return room


@pytest.fixture
def booked(session, user, room):
    """Reserva existente das 10h às 11h."""
    reservation = make_reservation(user, room, TEN, TEN + HOUR)
    session.add(reservation)
    session.commit()
    return reservation


@pytest.mark.parametrize(
    ("start_offset", "end_offset"),
    [
        (0, 1),  # mesmo horário
        (-0.5, 0.5),  # sobrepõe o início
        (0.5, 1.5),  # sobrepõe o fim
        (0.25, 0.75),  # dentro da reserva existente
        (-1, 2),  # envolve a reserva existente
    ],
)
def test_overlapping_reservation_is_rejected(session, user, room, booked, start_offset, end_offset):
    session.add(make_reservation(user, room, TEN + start_offset * HOUR, TEN + end_offset * HOUR))

    with pytest.raises(IntegrityError) as error:
        session.commit()

    assert violated_constraint(error) == "reservations_no_overlap"


@pytest.mark.parametrize(("start_offset", "end_offset"), [(-1, 0), (1, 2)])
def test_back_to_back_reservation_is_accepted(
    session, user, room, booked, start_offset, end_offset
):
    session.add(make_reservation(user, room, TEN + start_offset * HOUR, TEN + end_offset * HOUR))

    session.commit()


def test_same_time_in_another_room_is_accepted(session, user, booked):
    other_room = Room(name="Sala 102", capacity=20)
    session.add(other_room)
    session.commit()

    session.add(make_reservation(user, other_room, TEN, TEN + HOUR))

    session.commit()


def test_cancelled_reservation_frees_the_slot(session, user, room, booked):
    booked.status = ReservationStatus.cancelada
    session.commit()

    session.add(make_reservation(user, room, TEN, TEN + HOUR))

    session.commit()


@pytest.mark.parametrize("end_offset", [0, -1])
def test_end_must_be_after_start(session, user, room, end_offset):
    session.add(make_reservation(user, room, TEN, TEN + end_offset * HOUR))

    with pytest.raises(IntegrityError) as error:
        session.commit()

    assert violated_constraint(error) == "reservations_end_after_start"


def test_concurrent_overlapping_reservations_only_one_wins(engine):
    # Este teste precisa de duas ligações reais, por isso faz commit e limpa no fim.
    with Session(engine, expire_on_commit=False) as setup:
        user, room = make_user(), Room(name="Sala concorrida", capacity=10)
        setup.add_all([user, room])
        setup.commit()

    outcome = []

    def second_request():
        with Session(engine) as db:
            db.execute(text("SET lock_timeout = '10s'"))
            db.add(make_reservation(user, room, TEN, TEN + HOUR))
            try:
                db.commit()
                outcome.append("aceite")
            except IntegrityError:
                outcome.append("recusada")

    try:
        with Session(engine) as first:
            first.add(make_reservation(user, room, TEN, TEN + HOUR))
            first.flush()  # inserida, mas ainda sem commit

            thread = threading.Thread(target=second_request)
            thread.start()
            thread.join(timeout=0.5)
            assert thread.is_alive(), "o segundo pedido devia esperar pelo primeiro"

            first.commit()
            thread.join(timeout=15)

        assert outcome == ["recusada"]
    finally:
        with Session(engine) as cleanup:
            cleanup.execute(delete(Reservation).where(Reservation.room_id == room.id))
            cleanup.execute(delete(Room).where(Room.id == room.id))
            cleanup.execute(delete(User).where(User.id == user.id))
            cleanup.commit()


def test_room_defaults_and_unique_qr_tokens(session):
    rooms = [Room(name="A", capacity=1), Room(name="B", capacity=1)]
    session.add_all(rooms)
    session.commit()

    assert rooms[0].type == RoomType.AULA
    assert rooms[0].is_active is True
    assert len(rooms[0].qr_token) == 64
    assert rooms[0].qr_token != rooms[1].qr_token


def test_room_types_are_stored_with_accents(session):
    session.add_all(Room(name=kind.name, capacity=1, type=kind) for kind in RoomType)
    session.commit()

    stored = session.execute(text("SELECT type::text FROM rooms")).scalars().all()

    assert sorted(stored) == sorted(["AULA", "LABORATÓRIO", "REUNIÃO", "AUDITÓRIO"])
