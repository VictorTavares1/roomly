from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.rate_limit import MAX_ATTEMPTS, clear_attempts, register_attempt
from app.models.login_attempt import LoginAttempt

EMAIL = "limite@example.com"


def count(session, email=EMAIL) -> int:
    query = select(func.count()).select_from(LoginAttempt).where(LoginAttempt.email == email)
    return session.scalar(query)


def exhaust(session, email=EMAIL) -> None:
    for _ in range(MAX_ATTEMPTS):
        assert register_attempt(session, email)


def test_blocks_after_the_maximum_attempts(session):
    exhaust(session)

    assert not register_attempt(session, EMAIL)
    assert count(session) == MAX_ATTEMPTS  # pedidos bloqueados não prolongam o castigo


def test_limit_is_per_email(session):
    exhaust(session)

    assert register_attempt(session, "outro@example.com")


def test_old_attempts_stop_counting(session):
    exhaust(session)
    session.execute(
        update(LoginAttempt).values(attempted_at=datetime.now(UTC) - timedelta(minutes=16))
    )
    session.commit()

    assert register_attempt(session, EMAIL)


def test_successful_login_clears_attempts(session):
    exhaust(session)

    clear_attempts(session, EMAIL)

    assert count(session) == 0


def test_simultaneous_attempts_cannot_exceed_the_limit(engine):
    # Usa ligações reais em paralelo, por isso limpa no fim.
    def attempt(_):
        with Session(engine) as db:
            return register_attempt(db, EMAIL)

    try:
        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(attempt, range(30)))

        assert results.count(True) == MAX_ATTEMPTS
    finally:
        with Session(engine) as db:
            db.execute(delete(LoginAttempt).where(LoginAttempt.email == EMAIL))
            db.commit()
