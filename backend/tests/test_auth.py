from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.deps import require_roles
from app.cli import create_admin
from app.core import config
from app.core.db import get_db
from app.core.security import create_access_token, hash_password, verify_password
from app.main import app
from app.models.user import User, UserRole

PASSWORD = "segredo-de-teste"
BAD_LOGIN = {"status": "erro", "mensagem": "Email ou palavra-passe incorretos."}


@pytest.fixture
def client(session):
    app.dependency_overrides[get_db] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def user(session):
    user = User(name="Ana", email="ana@example.com", password_hash=hash_password(PASSWORD))
    session.add(user)
    session.commit()
    return user


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login(client, email="ana@example.com", password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def change_profile(client, token, **data):
    body = {"name": "Ana", "email": "ana@example.com"} | data
    return client.put("/api/auth/profile", json=body, headers=auth_header(token))


def test_password_is_not_stored_in_plain_text():
    password_hash = hash_password(PASSWORD)

    assert PASSWORD not in password_hash
    assert password_hash.startswith("$argon2")
    assert verify_password(PASSWORD, password_hash)
    assert not verify_password("outra", password_hash)


def test_login_returns_token_and_user_without_hash(client, user):
    response = login(client, email="  ANA@example.com ")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "sucesso"
    assert body["token"]
    assert body["user"] == {
        "id": user.id,
        "name": "Ana",
        "email": "ana@example.com",
        "role": "professor",
        "is_active": True,
    }


@pytest.mark.parametrize(
    ("email", "password"),
    [("ana@example.com", "errada"), ("ninguem@example.com", PASSWORD)],
)
def test_login_failure_does_not_reveal_which_field_was_wrong(client, user, email, password):
    response = login(client, email=email, password=password)

    assert response.status_code == 401
    assert response.json() == BAD_LOGIN


def test_inactive_account_is_only_revealed_with_correct_password(client, session, user):
    user.is_active = False
    session.commit()

    assert login(client, password="errada").json() == BAD_LOGIN
    assert login(client).status_code == 403


def test_validation_error_uses_frontend_format_and_hides_values(client):
    response = client.post("/api/auth/login", json={"password": "valor-secreto"})

    assert response.status_code == 400
    assert response.json() == {"status": "erro", "mensagem": "Dados inválidos: email."}


def expired_token(user_id: int) -> str:
    payload = {"sub": str(user_id), "exp": datetime.now(UTC) - timedelta(seconds=1)}
    return jwt.encode(payload, config.JWT_SECRET, algorithm="HS256")


def forged_token(user_id: int) -> str:
    payload = {"sub": str(user_id), "exp": datetime.now(UTC) + timedelta(hours=1)}
    return jwt.encode(payload, "outra-chave-com-mais-de-32-bytes-000", algorithm="HS256")


@pytest.mark.parametrize("make_token", [expired_token, forged_token, lambda _: "lixo"])
def test_invalid_tokens_are_rejected(client, user, make_token):
    response = change_profile(client, make_token(user.id))

    assert response.status_code == 401
    assert response.json()["status"] == "erro"


def test_request_without_token_is_rejected(client):
    response = client.put("/api/auth/profile", json={"name": "X", "email": "x@example.com"})

    assert response.status_code == 401


def test_deactivating_a_user_blocks_an_existing_token(client, session, user):
    token = create_access_token(user.id)
    user.is_active = False
    session.commit()

    assert change_profile(client, token).status_code == 403


def test_profile_update_only_changes_the_token_owner(client, session, user):
    other = User(name="Rui", email="rui@example.com", password_hash="x")
    session.add(other)
    session.commit()

    # Um "id" enviado pelo cliente é ignorado.
    response = change_profile(client, create_access_token(user.id), id=other.id, name="Ana Nova")

    assert response.status_code == 200
    assert response.json()["user"]["id"] == user.id
    session.refresh(other)
    assert other.name == "Rui"


def test_profile_update_rejects_email_in_use(client, session, user):
    session.add(User(name="Rui", email="rui@example.com", password_hash="x"))
    session.commit()

    response = change_profile(client, create_access_token(user.id), email="RUI@example.com")

    assert response.status_code == 409


def test_password_change(client, user):
    headers = auth_header(create_access_token(user.id))

    wrong = client.put(
        "/api/auth/password",
        json={"current_password": "errada", "new_password": "nova-password"},
        headers=headers,
    )
    changed = client.put(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": "nova-password"},
        headers=headers,
    )

    assert wrong.status_code == 400
    assert changed.status_code == 200
    assert login(client).status_code == 401
    assert login(client, password="nova-password").status_code == 200


@pytest.mark.parametrize("role", list(UserRole))
def test_require_roles(role):
    check = require_roles(UserRole.admin, UserRole.funcionario)
    candidate = User(name="T", email="t@example.com", password_hash="x", role=role)

    if role is UserRole.professor:
        with pytest.raises(HTTPException) as error:
            check(candidate)
        assert error.value.status_code == 403
    else:
        assert check(candidate) is candidate


def test_create_admin(client, session):
    create_admin(session, "Admin", "Admin@example.com", PASSWORD)

    body = login(client, email="admin@example.com").json()

    assert body["user"]["role"] == "admin"
    with pytest.raises(ValueError):
        create_admin(session, "Outro", "admin@example.com", PASSWORD)


def test_cors_allows_only_the_frontend_origin(client):
    preflight = {"Access-Control-Request-Method": "POST"}

    allowed = client.options(
        "/api/auth/login", headers={"Origin": "http://localhost:5173"} | preflight
    )
    denied = client.options(
        "/api/auth/login", headers={"Origin": "http://evil.example"} | preflight
    )

    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in denied.headers


def test_login_is_blocked_after_repeated_failures(client, user):
    for _ in range(5):
        assert login(client, password="errada").status_code == 401

    response = login(client)  # mesmo com a password certa

    assert response.status_code == 429
    assert response.json()["status"] == "erro"
