import os
from collections.abc import Callable, Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://roomly:roomly_dev@localhost:5432/roomly",
)

# Os valores por defeito do SQLAlchemy, escritos à vista: o limite de pedidos em simultâneo
# (app/core/concurrency.py) depende deles.
POOL_SIZE = 5
MAX_OVERFLOW = 10
POOL_TIMEOUT = 30  # segundos à espera de uma ligação livre antes de desistir

engine = create_engine(
    DATABASE_URL, pool_size=POOL_SIZE, max_overflow=MAX_OVERFLOW, pool_timeout=POOL_TIMEOUT
)


def get_db() -> Iterator[Session]:
    """Uma sessão por pedido, fechada no fim."""
    with Session(engine) as session:
        yield session


SessionFactory = Callable[[], Session]


def new_session() -> Session:
    """Sessão curta, para trabalho que não cabe num pedido normal (os passos do assistente)."""
    return Session(engine)


def get_session_factory() -> SessionFactory:
    """Dependência para quem precisa de abrir várias sessões curtas (os testes trocam-na)."""
    return new_session
