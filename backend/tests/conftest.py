import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://roomly:roomly_dev@localhost:5432/roomly_test",
)
# Tem de ficar definido antes de qualquer import de app.core.db,
# para que a aplicação e o Alembic usem a base de dados de testes.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

BACKEND_DIR = Path(__file__).resolve().parent.parent


def recreate_test_database() -> None:
    url = make_url(TEST_DATABASE_URL)
    # Proteção: esta função apaga a base de dados, por isso só aceita bases de testes.
    if not url.database or not url.database.endswith("_test"):
        raise RuntimeError(f"A base de dados de testes tem de acabar em '_test': {url.database}")

    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session")
def engine():
    """Cria uma base de dados vazia e aplica todas as migrações."""
    from alembic.config import Config

    from alembic import command
    from app.core.db import engine as app_engine

    recreate_test_database()
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    yield app_engine
    app_engine.dispose()


@pytest.fixture
def session(engine):
    """Sessão isolada: no fim de cada teste, tudo é anulado."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
            yield db
        transaction.rollback()


@pytest.fixture
def client(session):
    """Cliente HTTP da API que usa a sessão isolada do teste."""
    from contextlib import nullcontext

    from fastapi.testclient import TestClient

    from app.core.db import get_db, get_session_factory
    from app.main import app

    app.dependency_overrides[get_db] = lambda: session
    # As sessões curtas do assistente usam a mesma sessão isolada (e não a fecham).
    app.dependency_overrides[get_session_factory] = lambda: lambda: nullcontext(session)
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def headers_for(session):
    """Cria um utilizador com o papel pedido e devolve o cabeçalho de autenticação."""
    from app.core.security import create_access_token
    from app.models.user import User, UserRole

    def make(role: UserRole = UserRole.professor) -> dict[str, str]:
        user = User(
            name=role.value, email=f"{role.value}@example.com", password_hash="x", role=role
        )
        session.add(user)
        session.commit()
        return {"Authorization": f"Bearer {create_access_token(user.id)}"}

    return make
