"""Limite de tentativas de login por email."""

from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.login_attempt import LoginAttempt

MAX_ATTEMPTS = 5
WINDOW = timedelta(minutes=15)


def register_attempt(db: Session, email: str) -> bool:
    """Regista uma tentativa. Devolve False se o limite já tiver sido atingido."""
    # Bloqueio por email até ao commit: sem ele, vários pedidos em simultâneo
    # contavam o mesmo número de tentativas e passavam todos.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(email))))
    recent = db.scalar(
        select(func.count())
        .select_from(LoginAttempt)
        .where(LoginAttempt.email == email, LoginAttempt.attempted_at > func.now() - WINDOW)
    )
    allowed = recent < MAX_ATTEMPTS
    if allowed:
        db.add(LoginAttempt(email=email))
    db.commit()  # liberta o bloqueio antes da verificação (lenta) da password
    return allowed


def clear_attempts(db: Session, email: str) -> None:
    """Depois de um login certo. Aproveita para apagar registos já fora da janela."""
    db.execute(
        delete(LoginAttempt).where(
            (LoginAttempt.email == email) | (LoginAttempt.attempted_at <= func.now() - WINDOW)
        )
    )
    db.commit()
