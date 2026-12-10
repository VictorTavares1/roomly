"""Base de dados própria dos evals (nunca toca na de desenvolvimento)."""

from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from evals.env import EVAL_DATABASE_URL

BACKEND_DIR = Path(__file__).resolve().parent.parent


def recreate_database() -> None:
    url = make_url(EVAL_DATABASE_URL)
    # Esta função apaga a base de dados: só aceita nomes acabados em "_eval".
    if not url.database or not url.database.endswith("_eval"):
        raise RuntimeError(f"A base de dados de evals tem de acabar em '_eval': {url.database}")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


def prepare(embedder) -> None:
    """Base vazia, migrações aplicadas e regulamento carregado."""
    from alembic.config import Config
    from sqlalchemy.orm import Session

    from alembic import command
    from app.core import config
    from app.core.db import engine
    from app.services import policies

    recreate_database()
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    with Session(engine) as db:
        for path in policies.default_documents():
            policies.ingest(db, embedder, path, config.EMBEDDING_MODEL)
