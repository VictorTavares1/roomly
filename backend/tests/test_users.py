import pytest
from sqlalchemy import select

from app.core.security import create_access_token, verify_password
from app.models.user import User, UserRole

NEW_USER = {
    "name": "Rui Silva",
    "email": "Rui@Example.com",
    "password": "uma frase segura para o Rui",  # D5: pelo menos 15 caracteres
    "role": "funcionario",
}


@pytest.fixture
def admin(session):
    user = User(name="Admin", email="chefe@example.com", password_hash="x", role=UserRole.admin)
    session.add(user)
    session.commit()
    return user


@pytest.fixture
def headers(admin):
    return {"Authorization": f"Bearer {create_access_token(admin.id)}"}


def create(client, headers, **changes):
    return client.post("/api/users", json=NEW_USER | changes, headers=headers)


def created_user(session) -> User:
    return session.scalars(select(User).where(User.email == "rui@example.com")).one()


@pytest.mark.parametrize("role", [UserRole.professor, UserRole.funcionario])
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/users"),
        ("POST", "/api/users"),
        ("PUT", "/api/users/status"),
        ("PUT", "/api/users/role"),
    ],
)
def test_user_management_is_only_for_admins(client, headers_for, role, method, path):
    body = NEW_USER | {"id": 1, "is_active": 0}

    response = client.request(method, path, json=body, headers=headers_for(role))

    assert response.status_code == 403


def test_create_user_hashes_the_password(client, session, headers):
    response = create(client, headers)

    assert response.status_code == 201
    user = created_user(session)
    assert user.role == UserRole.funcionario
    assert user.password_hash != NEW_USER["password"]
    assert verify_password(NEW_USER["password"], user.password_hash)


@pytest.mark.parametrize(
    "change",
    [
        {"name": " ab "},
        {"email": "nao-e-email"},
        {"password": "a1"},
        {"password": "sofletras"},
        {"password": "12345678"},
        {"role": "diretor"},
    ],
)
def test_create_user_rejects_invalid_data(client, headers, change):
    assert create(client, headers, **change).status_code == 400


@pytest.mark.parametrize(
    ("password", "reason"),
    [("curta-demais12", "15 caracteres"), ("passwordpassword", "comum")],
)
def test_create_user_explains_why_a_password_is_refused(client, headers, password, reason):
    response = create(client, headers, password=password)

    assert response.status_code == 400
    assert reason in response.json()["mensagem"]


def test_a_long_passphrase_needs_no_digits_or_symbols(client, headers):
    # D5: sem regras de composição (antes, exigia-se uma letra e um número).
    assert create(client, headers, password="o gato do vizinho come bolachas").status_code == 201


def test_duplicate_email_returns_409(client, headers):
    create(client, headers)

    assert create(client, headers, email="rui@example.com").status_code == 409


def test_list_never_exposes_password_hashes(client, headers):
    create(client, headers)

    body = client.get("/api/users", headers=headers).json()

    assert [set(user) for user in body] == [{"id", "name", "email", "role", "is_active"}] * 2


def test_deactivate_and_change_role(client, session, headers):
    create(client, headers)
    user = created_user(session)
    token = {"Authorization": f"Bearer {create_access_token(user.id)}"}

    role = client.put("/api/users/role", json={"id": user.id, "role": "admin"}, headers=headers)
    status = client.put("/api/users/status", json={"id": user.id, "is_active": 0}, headers=headers)

    assert (role.status_code, status.status_code) == (200, 200)
    session.refresh(user)
    assert (user.role, user.is_active) == (UserRole.admin, False)
    # O token que já existia deixa de funcionar.
    assert client.get("/api/rooms", headers=token).status_code == 403


@pytest.mark.parametrize(
    ("path", "change"),
    [("/api/users/status", {"is_active": 0}), ("/api/users/role", {"role": "professor"})],
)
def test_admin_cannot_change_their_own_account(client, session, admin, headers, path, change):
    response = client.put(path, json={"id": admin.id} | change, headers=headers)

    assert response.status_code == 400
    session.refresh(admin)
    assert (admin.role, admin.is_active) == (UserRole.admin, True)


def test_unknown_user_returns_404(client, headers):
    response = client.put("/api/users/status", json={"id": 999999, "is_active": 1}, headers=headers)

    assert response.status_code == 404
