import os
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://roomly:roomly_dev@localhost:5432/roomly",
)

engine = create_engine(DATABASE_URL)


def get_db() -> Iterator[Session]:
    """Uma sessão por pedido, fechada no fim."""
    with Session(engine) as session:
        yield session
