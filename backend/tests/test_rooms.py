from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.activity_log import ActivityLog
from app.models.reservation import Reservation, ReservationStatus
from app.models.room import Room, RoomType
from app.models.user import User, UserRole

NEW_ROOM = {"name": "Lab A", "capacity": "24", "has_projector": 1, "type": "LABORATÓRIO"}


@pytest.fixture
def room(session):
    room = Room(name="Sala 101", capacity=20)
    session.add(room)
    session.commit()
    return room


def book(session, room, start, end, status=ReservationStatus.confirmada):
    user = User(name="R", email=f"r{start.timestamp()}@example.com", password_hash="x")
    session.add(user)
    session.flush()
    session.add(
        Reservation(
            user_id=user.id,
            room_id=room.id,
            start_time=start,
            end_time=end,
            purpose="Aula",
            status=status,
        )
    )
    session.commit()


def available(client, headers, start="10:00", end="11:00", day="2030-07-08"):
    params = {"date": day, "start_time": start, "end_time": end}
    return client.get("/api/rooms/available", params=params, headers=headers)


@pytest.mark.parametrize(
    ("method", "path"),
    [("get", "/api/rooms"), ("get", "/api/rooms/qrcodes"), ("post", "/api/rooms")],
)
def test_rooms_require_a_session(client, method, path):
    assert client.request(method, path, json=NEW_ROOM).status_code == 401


@pytest.mark.parametrize("role", [UserRole.professor, UserRole.funcionario])
@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_only_admins_change_rooms(client, headers_for, room, role, method):
    body = NEW_ROOM | {"id": room.id}

    response = client.request(method, "/api/rooms", json=body, headers=headers_for(role))

    assert response.status_code == 403


def test_create_room_accepts_the_frontend_payload(client, session, headers_for):
    response = client.post("/api/rooms", json=NEW_ROOM, headers=headers_for(UserRole.admin))

    assert response.status_code == 201
    assert response.json()["status"] == "sucesso"
    room = session.scalars(select(Room)).one()
    assert (room.name, room.capacity, room.has_projector, room.type) == (
        "Lab A",
        24,
        True,
        RoomType.LABORATORIO,
    )
    assert session.scalars(select(ActivityLog.action_type)).all() == ["nova_sala"]


@pytest.mark.parametrize(
    "change", [{"name": " a "}, {"capacity": 0}, {"capacity": -1}, {"type": "GARAGEM"}]
)
def test_create_room_rejects_invalid_data(client, headers_for, change):
    response = client.post(
        "/api/rooms", json=NEW_ROOM | change, headers=headers_for(UserRole.admin)
    )

    assert response.status_code == 400
    assert response.json()["status"] == "erro"


def test_list_never_exposes_qr_tokens(client, headers_for, room):
    body = client.get("/api/rooms", headers=headers_for()).json()

    assert body == [
        {
            "id": room.id,
            "name": "Sala 101",
            "capacity": 20,
            "has_projector": False,
            "is_active": True,
            "type": "AULA",
            "status": "disponivel",
        }
    ]
    assert "qr_token" not in available(client, headers_for(UserRole.admin)).json()[0]


@pytest.mark.parametrize(
    ("role", "expected"),
    [(UserRole.professor, 403), (UserRole.funcionario, 200), (UserRole.admin, 200)],
)
def test_qr_codes_are_only_for_staff(client, headers_for, room, role, expected):
    response = client.get("/api/rooms/qrcodes", headers=headers_for(role))

    assert response.status_code == expected
    if expected == 200:
        assert response.json()["rooms"][0]["qr_token"] == room.qr_token


@pytest.mark.parametrize(
    ("status", "expected"),
    [(ReservationStatus.confirmada, "em_curso"), (ReservationStatus.cancelada, "disponivel")],
)
def test_list_shows_rooms_in_use(client, session, headers_for, room, status, expected):
    now = datetime.now(UTC)
    book(session, room, now - timedelta(minutes=10), now + timedelta(minutes=50), status)

    body = client.get("/api/rooms", headers=headers_for()).json()

    assert body[0]["status"] == expected


@pytest.mark.parametrize(
    ("start", "end", "is_free"),
    [
        ("10:00", "11:00", False),  # exatamente a reserva
        ("10:30", "10:45", False),  # dentro dela
        ("09:00", "12:00", False),  # por cima dela
        ("09:30", "10:30", False),  # apanha só o início
        ("10:30", "11:30", False),  # apanha só o fim
        ("09:00", "10:00", True),  # colado antes: o fim exclui-se
        ("11:00", "12:00", True),  # colado depois
    ],
)
def test_availability_uses_lisbon_time(client, session, headers_for, room, start, end, is_free):
    # Em julho Lisboa está em UTC+1: 09h-10h UTC são 10h-11h em Lisboa.
    book(session, room, datetime(2030, 7, 8, 9, tzinfo=UTC), datetime(2030, 7, 8, 10, tzinfo=UTC))

    body = available(client, headers_for(), start, end).json()

    assert [r["id"] for r in body] == ([room.id] if is_free else [])


def test_availability_rejects_an_inverted_interval(client, headers_for):
    assert available(client, headers_for(), "11:00", "10:00").status_code == 400


def test_update_and_deactivate_room(client, session, headers_for, room):
    headers = headers_for(UserRole.admin)

    updated = client.put("/api/rooms", json=NEW_ROOM | {"id": room.id}, headers=headers)
    deleted = client.request("DELETE", "/api/rooms", json={"id": room.id}, headers=headers)
    again = client.request("DELETE", "/api/rooms", json={"id": room.id}, headers=headers)

    assert (updated.status_code, deleted.status_code, again.status_code) == (200, 200, 404)
    session.refresh(room)
    assert room.name == "Lab A"
    assert room.is_active is False  # continua na base de dados
    assert client.get("/api/rooms", headers=headers).json() == []
    assert available(client, headers).json() == []


@pytest.mark.parametrize(
    ("starts_in", "status"),
    [
        (timedelta(days=1), ReservationStatus.pendente),
        (timedelta(days=1), ReservationStatus.confirmada),
        (timedelta(minutes=-30), ReservationStatus.confirmada),  # a decorrer neste momento
    ],
)
def test_a_room_with_open_reservations_is_not_deactivated(
    client, session, headers_for, room, starts_in, status
):
    start = datetime.now(UTC) + starts_in
    book(session, room, start, start + timedelta(hours=1), status)
    headers = headers_for(UserRole.admin)

    response = client.request("DELETE", "/api/rooms", json={"id": room.id}, headers=headers)

    assert response.status_code == 409
    assert "reservas ativas" in response.json()["mensagem"]
    session.refresh(room)
    assert room.is_active is True
    assert "remocao_sala" not in session.scalars(select(ActivityLog.action_type)).all()


def test_cancelled_and_finished_reservations_do_not_block_deactivation(
    client, session, headers_for, room
):
    tomorrow = datetime.now(UTC) + timedelta(days=1)
    book(session, room, tomorrow, tomorrow + timedelta(hours=1), ReservationStatus.cancelada)
    yesterday = datetime.now(UTC) - timedelta(days=1)
    book(session, room, yesterday, yesterday + timedelta(hours=1))
    headers = headers_for(UserRole.admin)

    response = client.request("DELETE", "/api/rooms", json={"id": room.id}, headers=headers)

    assert response.status_code == 200
    session.refresh(room)
    assert room.is_active is False


def test_admin_reactivates_a_deactivated_room(client, session, headers_for, room):
    headers = headers_for(UserRole.admin)
    client.request("DELETE", "/api/rooms", json={"id": room.id}, headers=headers)

    inactive = client.get("/api/rooms/inactive", headers=headers).json()
    reactivated = client.put("/api/rooms/reactivate", json={"id": room.id}, headers=headers)
    again = client.put("/api/rooms/reactivate", json={"id": room.id}, headers=headers)

    assert [r["name"] for r in inactive] == ["Sala 101"]
    assert "qr_token" not in inactive[0]
    assert (reactivated.status_code, again.status_code) == (200, 409)
    assert [r["name"] for r in client.get("/api/rooms", headers=headers).json()] == ["Sala 101"]
    assert client.get("/api/rooms/inactive", headers=headers).json() == []
    assert [r["name"] for r in available(client, headers).json()] == ["Sala 101"]
    logs = session.scalars(select(ActivityLog.action_type)).all()
    assert logs.count("reativacao_sala") == 1  # a segunda tentativa não regista nada


def test_reactivating_an_unknown_room_returns_404(client, headers_for):
    headers = headers_for(UserRole.admin)

    response = client.put("/api/rooms/reactivate", json={"id": 999}, headers=headers)

    assert response.status_code == 404


@pytest.mark.parametrize("role", [UserRole.professor, UserRole.funcionario])
def test_only_admins_see_and_reactivate_deactivated_rooms(client, headers_for, room, role):
    room.is_active = False
    headers = headers_for(role)

    listing = client.get("/api/rooms/inactive", headers=headers)
    reactivation = client.put("/api/rooms/reactivate", json={"id": room.id}, headers=headers)

    assert (listing.status_code, reactivation.status_code) == (403, 403)
    assert room.is_active is False
