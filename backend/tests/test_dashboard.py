from datetime import UTC, datetime, timedelta

import pytest

from app.core.security import create_access_token
from app.models.activity_log import ActivityLog
from app.models.report import Report, ReportStatus
from app.models.reservation import Reservation, ReservationStatus
from app.models.room import Room
from app.models.user import User, UserRole
from app.services.dashboard import build_dashboard

# Meio-dia em Lisboa (verão, UTC+1), para os testes não dependerem da hora real.
NOW = datetime(2030, 7, 8, 11, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)


@pytest.fixture
def world(session):
    users = {
        role: User(name=role.value, email=f"{role.value}@example.com", password_hash="x", role=role)
        for role in UserRole
    }
    busy, quiet = Room(name="Muito usada", capacity=10), Room(name="Parada", capacity=10)
    closed = Room(name="Fechada", capacity=10, is_active=False)
    session.add_all([*users.values(), busy, quiet, closed])
    session.flush()

    def book(role, start, status=ReservationStatus.confirmada):
        session.add(
            Reservation(
                user_id=users[role].id,
                room_id=busy.id,
                start_time=start,
                end_time=start + HOUR,
                purpose="Aula",
                status=status,
            )
        )

    book(UserRole.professor, NOW + HOUR)  # hoje, do professor
    book(UserRole.admin, NOW + 3 * HOUR)  # hoje, de outra pessoa
    book(UserRole.professor, NOW - 3 * HOUR)  # hoje, já terminou
    book(UserRole.professor, NOW + 24 * HOUR)  # amanhã
    book(UserRole.professor, NOW + 5 * HOUR, ReservationStatus.cancelada)

    for role, status in [
        (UserRole.professor, ReportStatus.pendente),
        (UserRole.admin, ReportStatus.pendente),
        (UserRole.professor, ReportStatus.resolvido),
    ]:
        session.add(
            Report(user_id=users[role].id, room_id=busy.id, description="Avaria", status=status)
        )
    for role in (UserRole.professor, UserRole.admin):
        session.add(
            ActivityLog(user_id=users[role].id, action_type="nova_sala", description=role.value)
        )
    session.commit()
    return users


@pytest.mark.parametrize(
    ("role", "today", "reports", "activities", "users"),
    [
        (UserRole.professor, 1, 1, ["professor"], None),
        (UserRole.funcionario, 2, 2, ["admin", "professor"], None),
        (UserRole.admin, 2, 2, ["admin", "professor"], 3),
    ],
)
def test_each_role_sees_only_what_it_should(
    session, world, role, today, reports, activities, users
):
    data = build_dashboard(session, world[role], NOW)

    assert data["reservations_today"] == today
    assert data["reported_problems"] == reports
    assert sorted(a["target"] for a in data["recent_activities"]) == activities
    assert data["users"] == users


def test_popular_rooms_ignore_cancelled_reservations_and_closed_rooms(session, world):
    data = build_dashboard(session, world[UserRole.admin], NOW)

    assert data["rooms"] == 2
    assert data["chart_data"] == [
        {"name": "Muito usada", "reservas": 4},
        {"name": "Parada", "reservas": 0},
    ]


def test_dashboard_endpoint_uses_the_frontend_format(client, world):
    headers = {"Authorization": f"Bearer {create_access_token(world[UserRole.admin].id)}"}

    response = client.get("/api/reports/dashboard", headers=headers)

    assert response.status_code == 200
    activity = response.json()["recent_activities"][0]
    assert activity["action_label"] == "Sala criada"
    assert len(activity["time"]) == len("2030-07-08 12:00:00")


def test_dashboard_requires_a_session(client):
    assert client.get("/api/reports/dashboard").status_code == 401
