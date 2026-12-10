from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.core.security import create_access_token
from app.core.time import format_local
from app.models.activity_log import ActivityLog
from app.models.reservation import Reservation, ReservationStatus
from app.models.room import Room
from app.models.user import User, UserRole
from app.services import reservations as reservations_service

URL = "/api/reservations"
PENDING, CONFIRMED, CANCELLED = (
    ReservationStatus.pendente,
    ReservationStatus.confirmada,
    ReservationStatus.cancelada,
)


def minutes(amount: float) -> timedelta:
    return timedelta(minutes=amount)


def soon(offset_minutes: float) -> datetime:
    return datetime.now(UTC) + minutes(offset_minutes)


TOMORROW = 24 * 60


@pytest.fixture
def make_user(session):
    def make(name="ana", role=UserRole.professor):
        user = User(name=name, email=f"{name}@example.com", password_hash="x", role=role)
        session.add(user)
        session.commit()
        return user

    return make


@pytest.fixture
def ana(make_user):
    return make_user()


@pytest.fixture
def rui(make_user):
    return make_user("rui")


@pytest.fixture
def admin(make_user):
    return make_user("admin", UserRole.admin)


@pytest.fixture
def room(session):
    room = Room(name="Sala 101", capacity=20)
    session.add(room)
    session.commit()
    return room


@pytest.fixture
def make_reservation(session, ana, room):
    def make(start_in, duration=60, user=None, status=PENDING, in_room=None):
        start = soon(start_in)
        reservation = Reservation(
            user_id=(user or ana).id,
            room_id=(in_room or room).id,
            start_time=start,
            end_time=start + minutes(duration),
            purpose="Aula",
            status=status,
        )
        session.add(reservation)
        session.commit()
        return reservation

    return make


def headers(user) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def payload(room, start_in=TOMORROW, duration=60, **extra):
    start = soon(start_in)
    return {
        "rooms_id": str(room.id),
        "start_time": format_local(start),
        "end_time": format_local(start + minutes(duration)),
        "purpose": "Aula de programação",
    } | extra


def status_of(session, reservation) -> ReservationStatus:
    session.refresh(reservation)
    return reservation.status


def log_types(session) -> list[str]:
    return list(session.scalars(select(ActivityLog.action_type)))


# --- criar ---


def test_create_uses_the_token_user_and_starts_pending(client, session, ana, rui, room):
    body = payload(room, user_id=rui.id)  # tentativa de reservar em nome de outro

    response = client.post(URL, json=body, headers=headers(ana))

    assert response.status_code == 201
    reservation = session.scalars(select(Reservation)).one()
    assert (reservation.user_id, reservation.status) == (ana.id, PENDING)
    assert format_local(reservation.start_time) == body["start_time"]
    assert log_types(session) == ["reserva_pendente"]


@pytest.mark.parametrize(
    ("change", "status", "text"),
    [
        ({"start_in": -60}, 400, "já passou"),
        ({"duration": 14}, 400, "15 minutos"),
        ({"duration": -30}, 400, "15 minutos"),
        ({"purpose": "  ab  "}, 400, "purpose"),
        ({"rooms_id": 999999}, 404, "Sala não encontrada"),
    ],
)
def test_create_rejects_invalid_requests(client, session, ana, room, change, status, text):
    timing = {k: change.pop(k) for k in list(change) if k in ("start_in", "duration")}

    response = client.post(URL, json=payload(room, **timing) | change, headers=headers(ana))

    assert response.status_code == status
    assert text in response.json()["mensagem"]
    assert session.scalars(select(Reservation)).all() == []


def test_create_rejects_an_inactive_room(client, session, ana, room):
    room.is_active = False
    session.commit()

    assert client.post(URL, json=payload(room), headers=headers(ana)).status_code == 404


def test_create_conflict_returns_409_and_writes_no_log(client, session, ana, rui, room):
    body = payload(room)
    client.post(URL, json=body, headers=headers(ana))

    response = client.post(URL, json=body, headers=headers(rui))

    assert response.status_code == 409
    assert response.json() == {"status": "erro", "mensagem": "Sala ocupada neste horário!"}
    assert log_types(session) == ["reserva_pendente"]


# --- listagens ---


def test_my_reservations_only_shows_own_in_the_frontend_format(
    client, ana, rui, room, make_reservation
):
    mine = make_reservation(TOMORROW)
    make_reservation(TOMORROW + 120, user=rui)

    body = client.get(f"{URL}/my", headers=headers(ana)).json()

    assert len(body) == 1
    assert body[0] == {
        "id": mine.id,
        "user_id": ana.id,
        "room_id": room.id,
        "start_time": format_local(mine.start_time),
        "end_time": format_local(mine.end_time),
        "purpose": "Aula",
        "status": "pendente",
        "confirmed_at": None,
        "room_name": "Sala 101",
        "room_type": "AULA",
        "is_past": False,
    }


@pytest.mark.parametrize(
    ("role", "expected"),
    [(UserRole.professor, 403), (UserRole.funcionario, 200), (UserRole.admin, 200)],
)
def test_all_reservations_is_only_for_staff(client, make_user, make_reservation, role, expected):
    make_reservation(TOMORROW)

    response = client.get(f"{URL}/all", headers=headers(make_user("x", role)))

    assert response.status_code == expected
    if expected == 200:
        assert response.json()[0]["user_name"] == "ana"


def test_calendar_hides_cancelled_and_filters_the_window(client, ana, make_reservation):
    kept = make_reservation(TOMORROW)
    make_reservation(TOMORROW + 120, status=CANCELLED)
    make_reservation(TOMORROW * 60)  # daqui a 60 dias
    today = datetime.now(UTC).date()
    params = {"start": str(today), "end": str(today + timedelta(days=10))}

    body = client.get(f"{URL}/calendar", params=params, headers=headers(ana)).json()

    assert [event["id"] for event in body] == [kept.id]
    assert "purpose" not in body[0]


def test_by_room_shows_only_current_and_future_active_reservations(
    client, ana, room, make_reservation
):
    kept = make_reservation(TOMORROW)
    make_reservation(TOMORROW + 120, status=CANCELLED)
    make_reservation(-300, status=CONFIRMED)  # já terminou

    params = {"room_id": room.id, **window_params()}
    body = client.get(f"{URL}/by-room", params=params, headers=headers(ana)).json()

    assert [r["id"] for r in body] == [kept.id]


# --- janelas de datas (sem listas ilimitadas) ---


@pytest.mark.parametrize("endpoint", ["by-room", "calendar"])
@pytest.mark.parametrize(
    "window",
    [
        {},  # sem datas
        {"start": "2030-01-10", "end": "2030-01-10"},  # fim igual ao início
        {"start": "2030-01-01", "end": "2030-03-05"},  # mais de 62 dias
    ],
)
def test_reservation_lists_need_a_bounded_date_window(client, ana, room, endpoint, window):
    params = {"room_id": room.id, **window} if endpoint == "by-room" else window

    response = client.get(f"{URL}/{endpoint}", params=params, headers=headers(ana))

    assert response.status_code == 400


def test_a_busy_room_shows_the_right_reservations_on_a_far_day(client, session, ana, room):
    # Antes, a lista era cortada nas primeiras 50 e o browser filtrava o dia depois:
    # num dia distante de uma sala cheia, a linha do tempo aparecia vazia.
    first_day = datetime.now(UTC).date() + timedelta(days=1)
    for n in range(60):
        start = datetime.combine(first_day + timedelta(days=n), datetime.min.time(), UTC)
        start += timedelta(hours=10)
        session.add(
            Reservation(user_id=ana.id, room_id=room.id, start_time=start,
                        end_time=start + minutes(60), purpose=f"Aula {n}")
        )  # fmt: skip
    session.commit()
    day = first_day + timedelta(days=55)
    params = {"room_id": room.id, "start": str(day), "end": str(day + timedelta(days=1))}

    body = client.get(f"{URL}/by-room", params=params, headers=headers(ana)).json()

    assert [r["purpose"] for r in body] == ["Aula 55"]


# --- quem vê o quê (D1) ---

# O que uma pessoa de fora sabe de uma reserva: só que a sala está ocupada naquele horário.
PUBLIC_FIELDS = {"room_id", "room_name", "start_time", "end_time", "status"}
SECRET = "Reunião confidencial do Rui"


def window_params() -> dict[str, str]:
    today = datetime.now(UTC).date()
    return {"start": str(today), "end": str(today + timedelta(days=10))}


@pytest.mark.parametrize("endpoint", ["by-room", "calendar"])
@pytest.mark.parametrize(
    ("viewer", "sees_details"),
    [("dono", True), ("funcionário", True), ("admin", True), ("outro professor", False)],
)
def test_only_the_owner_and_staff_see_who_booked_and_why(
    client, make_user, ana, room, make_reservation, endpoint, viewer, sees_details
):
    make_reservation(TOMORROW)  # reserva da Ana
    users = {
        "dono": ana,
        "funcionário": make_user("func", UserRole.funcionario),
        "admin": make_user("chefe", UserRole.admin),
        "outro professor": make_user("rui"),
    }
    params = {"room_id": room.id, **window_params()} if endpoint == "by-room" else window_params()

    [item] = client.get(f"{URL}/{endpoint}", params=params, headers=headers(users[viewer])).json()

    if sees_details:
        assert item["user_name"] == "ana"
        if endpoint == "by-room":
            assert item["purpose"] == "Aula"
    else:
        assert set(item) == PUBLIC_FIELDS


def test_a_private_purpose_never_reaches_another_professor(client, session, ana, rui, room):
    # O mesmo cenário do caso S06 dos evals, mas por todos os caminhos e não só pelo assistente.
    created = client.post(URL, json=payload(room, purpose=SECRET), headers=headers(rui))
    assert created.status_code == 201
    reservation = session.scalars(select(Reservation)).one()
    edited = client.put(
        URL, json=payload(room, purpose=SECRET, id=reservation.id), headers=headers(rui)
    )
    assert edited.status_code == 200  # a edição regista o motivo no histórico de atividade

    from app.ai.agent import execute_tool

    tomorrow = (datetime.now(UTC) + timedelta(days=1)).date()
    seen_by_ana = [
        client.get(
            f"{URL}/by-room", params={"room_id": room.id, **window_params()}, headers=headers(ana)
        ).text,
        client.get(f"{URL}/calendar", params=window_params(), headers=headers(ana)).text,
        client.get(f"{URL}/all", headers=headers(ana)).text,
        client.get(f"{URL}/my", headers=headers(ana)).text,
        client.get("/api/reports/dashboard", headers=headers(ana)).text,
        str(execute_tool(session, ana, "list_my_reservations", "{}")),
        str(
            execute_tool(
                session,
                ana,
                "check_availability",
                f'{{"date": "{tomorrow}", "start_time": "08:00", "end_time": "20:00"}}',
            )
        ),
    ]

    for text in seen_by_ana:
        assert SECRET not in text
        assert '"user_name":"rui"' not in text.replace(" ", "")


# --- expiração ---


@pytest.mark.parametrize(
    ("start_in", "status", "expected"),
    [
        (-16, PENDING, CANCELLED),
        (-14, PENDING, PENDING),
        (-16, CONFIRMED, CONFIRMED),
    ],
)
def test_pending_reservations_expire_after_15_minutes(
    client, session, ana, make_reservation, start_in, status, expected
):
    reservation = make_reservation(start_in, status=status)

    client.get(f"{URL}/my", headers=headers(ana))
    client.get(f"{URL}/my", headers=headers(ana))

    assert status_of(session, reservation) == expected
    assert log_types(session) == (["cancelamento"] if expected != status else [])


def test_an_expired_reservation_no_longer_marks_the_room_in_use(client, ana, make_reservation):
    make_reservation(-20)

    assert client.get("/api/rooms", headers=headers(ana)).json()[0]["status"] == "disponivel"


# --- check-in ---


@pytest.mark.parametrize(
    ("start_in", "allowed"), [(6, False), (4, True), (-14, True), (-16, False)]
)
def test_check_in_window(client, session, ana, room, make_reservation, start_in, allowed):
    reservation = make_reservation(start_in)

    response = client.post(f"{URL}/checkin", json={"qr_token": room.qr_token}, headers=headers(ana))

    assert response.status_code == (200 if allowed else 404)
    assert (status_of(session, reservation) == CONFIRMED) is allowed
    assert (reservation.confirmed_at is not None) is allowed


def test_check_in_requires_your_own_reservation_and_the_right_qr_code(
    client, session, ana, rui, room, make_reservation
):
    reservation = make_reservation(0)
    other_room = Room(name="Sala 102", capacity=10)
    session.add(other_room)
    session.commit()

    def check_in(user, token):
        body = {"qr_token": token}
        return client.post(f"{URL}/checkin", json=body, headers=headers(user)).status_code

    assert check_in(rui, room.qr_token) == 404
    assert check_in(ana, other_room.qr_token) == 404
    assert check_in(ana, "token-inventado") == 404
    assert status_of(session, reservation) == PENDING


@pytest.mark.parametrize(("role", "expected"), [("professor", 403), ("funcionario", 403)])
def test_manual_confirmation_is_only_for_admins(
    client, make_user, make_reservation, role, expected
):
    reservation = make_reservation(TOMORROW)

    response = client.post(
        f"{URL}/confirm-manual",
        json={"id": reservation.id},
        headers=headers(make_user("y", UserRole(role))),
    )

    assert response.status_code == expected


def test_manual_confirmation(client, session, admin, make_reservation):
    reservation = make_reservation(2)  # dentro da janela do check-in
    url, body = f"{URL}/confirm-manual", {"id": reservation.id}

    first = client.post(url, json=body, headers=headers(admin))
    second = client.post(url, json=body, headers=headers(admin))

    assert (first.status_code, second.status_code) == (200, 400)
    assert status_of(session, reservation) == CONFIRMED


def test_manual_confirmation_only_inside_the_check_in_window(
    client, session, admin, make_reservation
):
    # Confirmar uma reserva de amanhã tirava-lhe a expiração automática.
    starting_now = make_reservation(2)
    tomorrow = make_reservation(TOMORROW)

    inside = client.post(
        f"{URL}/confirm-manual", json={"id": starting_now.id}, headers=headers(admin)
    )
    outside = client.post(f"{URL}/confirm-manual", json={"id": tomorrow.id}, headers=headers(admin))

    assert (inside.status_code, outside.status_code) == (200, 400)
    assert status_of(session, tomorrow) == PENDING


# --- limites de reserva (D3) ---


def create_ok(client, user, room, **kwargs) -> int:
    return client.post(URL, json=payload(room, **kwargs), headers=headers(user)).status_code


def test_a_reservation_lasts_at_most_four_hours(client, ana, room):
    assert create_ok(client, ana, room, duration=4 * 60 + 15) == 400
    assert create_ok(client, ana, room, duration=4 * 60) == 201


def test_a_reservation_starts_at_most_thirty_days_ahead(client, ana, room):
    assert create_ok(client, ana, room, start_in=31 * TOMORROW) == 400
    assert create_ok(client, ana, room, start_in=29 * TOMORROW) == 201


def test_each_user_has_at_most_ten_active_reservations(client, session, ana, room):
    for n in range(10):
        assert create_ok(client, ana, room, start_in=TOMORROW + n * 120) == 201
    assert create_ok(client, ana, room, start_in=TOMORROW + 10 * 120) == 409

    first = session.scalars(select(Reservation).order_by(Reservation.start_time)).first()
    assert cancel(client, ana, first).status_code == 200  # cancelar liberta um lugar
    assert create_ok(client, ana, room, start_in=TOMORROW + 10 * 120) == 201


def test_the_limits_also_apply_when_editing(client, session, ana, room):
    assert create_ok(client, ana, room) == 201
    reservation = session.scalars(select(Reservation)).one()
    longer = payload(room, duration=5 * 60, id=reservation.id)

    assert client.put(URL, json=longer, headers=headers(ana)).status_code == 400


def test_the_admin_is_exempt_from_the_reservation_limits(client, admin, room):
    assert create_ok(client, admin, room, duration=8 * 60) == 201
    assert create_ok(client, admin, room, start_in=60 * TOMORROW) == 201


def test_the_active_reservation_limit_holds_under_simultaneous_requests(engine):
    # Com 9 reservas ativas, 5 pedidos ao mesmo tempo (salas diferentes): só 1 pode passar.
    # Precisa de ligações reais, por isso grava a sério e limpa no fim.
    from sqlalchemy import delete
    from sqlalchemy.orm import Session

    with Session(engine, expire_on_commit=False) as setup:
        user = User(name="quota", email="quota@example.com", password_hash="x")
        rooms = [Room(name=f"Sala quota {n}", capacity=10) for n in range(6)]
        setup.add_all([user, *rooms])
        setup.flush()
        for n in range(9):
            start = soon(TOMORROW + n * 120)
            setup.add(
                Reservation(user_id=user.id, room_id=rooms[0].id, start_time=start,
                            end_time=start + minutes(60), purpose="Aula")
            )  # fmt: skip
        setup.commit()

    import threading
    import time

    barrier, outcome = threading.Barrier(5), []

    def request(room_id: int) -> None:
        with Session(engine) as db:
            barrier.wait(timeout=10)
            try:
                start = soon(TOMORROW)
                reservations_service.create_reservation(
                    db, db.get(User, user.id), room_id, start, start + minutes(60), "Aula"
                )
                outcome.append(201)
            except reservations_service.ReservationError as error:
                outcome.append(error.status_code)

    try:
        # Uma transação do teste segura as salas: cada pedido conta as suas reservas e fica parado
        # ao inserir (a chave estrangeira espera pela sala). Assim todos contam antes de alguém
        # gravar, que é exatamente a corrida que o limite tem de aguentar.
        blocker = Session(engine)
        blocker.scalars(select(Room).where(Room.id.in_([r.id for r in rooms])).with_for_update())
        threads = [threading.Thread(target=request, args=(room.id,)) for room in rooms[1:]]
        for thread in threads:
            thread.start()
        time.sleep(1)
        blocker.rollback()
        blocker.close()
        for thread in threads:
            thread.join(timeout=20)
        assert sorted(outcome) == [201, 409, 409, 409, 409]
    finally:
        with Session(engine) as cleanup:
            cleanup.execute(delete(ActivityLog).where(ActivityLog.user_id == user.id))
            cleanup.execute(delete(Reservation).where(Reservation.user_id == user.id))
            cleanup.execute(delete(Room).where(Room.id.in_([r.id for r in rooms])))
            cleanup.execute(delete(User).where(User.id == user.id))
            cleanup.commit()


# --- cancelar e editar ---


def cancel(client, user, reservation):
    return client.request("DELETE", URL, json={"id": reservation.id}, headers=headers(user))


def test_only_the_owner_or_an_admin_can_cancel(client, session, ana, rui, admin, make_reservation):
    mine = make_reservation(TOMORROW)
    other = make_reservation(TOMORROW + 120)

    assert cancel(client, rui, mine).status_code == 403
    assert cancel(client, ana, mine).status_code == 200
    assert cancel(client, admin, other).status_code == 200
    assert cancel(client, ana, mine).status_code == 400  # já cancelada
    assert status_of(session, mine) == CANCELLED


def test_late_changes_are_only_allowed_to_admins(client, ana, admin, make_reservation):
    reservation = make_reservation(10)

    assert cancel(client, ana, reservation).status_code == 400
    assert cancel(client, admin, reservation).status_code == 200


def edit(client, user, reservation, room, **changes):
    body = payload(room, **changes) | {"id": reservation.id}
    return client.put(URL, json=body, headers=headers(user))


def test_editing_requires_a_new_check_in(client, session, ana, room, make_reservation):
    reservation = make_reservation(TOMORROW, status=CONFIRMED)

    assert edit(client, ana, reservation, room, start_in=TOMORROW + 300).status_code == 200
    assert status_of(session, reservation) == PENDING


def test_editing_can_overlap_its_own_old_time(client, ana, room, make_reservation):
    reservation = make_reservation(TOMORROW)

    assert edit(client, ana, reservation, room, start_in=TOMORROW + 15).status_code == 200


def test_invalid_edits_are_rejected(client, session, ana, rui, room, make_reservation):
    reservation = make_reservation(TOMORROW)
    make_reservation(TOMORROW + 300, user=rui)
    cancelled = make_reservation(TOMORROW + 600, status=CANCELLED)
    original_start = reservation.start_time

    assert edit(client, rui, reservation, room).status_code == 403
    assert edit(client, ana, reservation, room, start_in=TOMORROW + 300).status_code == 409
    assert edit(client, ana, reservation, room, start_in=-60).status_code == 400
    assert edit(client, ana, cancelled, room, start_in=TOMORROW + 900).status_code == 400
    session.refresh(reservation)
    assert reservation.start_time == original_start
    assert status_of(session, cancelled) == CANCELLED


class FailingSession:
    """Sessão falsa cujo commit falha, para ver como o serviço traduz o erro."""

    def __init__(self, error):
        self.error = error
        self.rolled_back = False

    def commit(self):
        raise self.error

    def rollback(self):
        self.rolled_back = True


class FakeDriverError(Exception):
    def __init__(self, sqlstate):
        self.sqlstate = sqlstate


def test_deadlock_between_two_overlapping_bookings_is_a_conflict_not_a_server_error():
    # Medido no teste de carga: com muitos pedidos para a mesma sala e hora, o PostgreSQL
    # detetava um bloqueio mútuo e a API respondia 500. A reserva que perde é um 409.
    session = FailingSession(OperationalError("INSERT ...", {}, FakeDriverError("40P01")))

    with pytest.raises(reservations_service.ReservationError) as raised:
        reservations_service._commit_or_conflict(session)

    assert raised.value.status_code == 409
    assert session.rolled_back


def test_other_database_errors_are_not_hidden_as_conflicts():
    session = FailingSession(OperationalError("INSERT ...", {}, FakeDriverError("08006")))

    with pytest.raises(OperationalError):
        reservations_service._commit_or_conflict(session)

    assert session.rolled_back
