"""Cria a base de dados de carga (roomly_bench) e enche-a de reservas.

Uso: uv run python -m bench.seed --reservations 100000

Nunca toca na base de desenvolvimento: só apaga bases cujo nome acaba em "_bench".
"""

import argparse
import os
import time
from pathlib import Path

BENCH_URL = os.getenv(
    "BENCH_DATABASE_URL", "postgresql+psycopg://roomly:roomly_dev@localhost:5432/roomly_bench"
)
os.environ["DATABASE_URL"] = BENCH_URL  # tem de ficar definido antes de importar a aplicação

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent
PASSWORD = "bench-password-123"  # base descartável, só em localhost


def recreate_database() -> None:
    url = make_url(BENCH_URL)
    if not url.database or not url.database.endswith("_bench"):
        raise RuntimeError(f"A base de carga tem de acabar em '_bench': {url.database}")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reservations", type=int, default=10_000)
    parser.add_argument("--rooms", type=int, default=50)
    parser.add_argument("--users", type=int, default=200)
    parser.add_argument("--reports", type=int, default=1000)
    args = parser.parse_args()

    from alembic.config import Config

    from alembic import command
    from app.core.db import engine
    from app.core.security import hash_password

    started = time.perf_counter()
    recreate_database()
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    password_hash = hash_password(PASSWORD)  # um só hash, partilhado por todas as contas

    slots = -(-args.reservations // args.rooms)  # reservas por sala (arredondado para cima)
    with engine.begin() as db:
        db.execute(
            text(
                "INSERT INTO users (name, email, password_hash, role, is_active) VALUES "
                "('Admin Bench', 'admin@bench.test', :h, 'admin', true)"
            ),
            {"h": password_hash},
        )
        db.execute(
            text(
                "INSERT INTO users (name, email, password_hash, role, is_active) "
                "SELECT 'Utilizador ' || g, 'user' || g || '@bench.test', :h, 'professor', true "
                "FROM generate_series(1, :n) g"
            ),
            {"h": password_hash, "n": args.users},
        )
        db.execute(
            text(
                "INSERT INTO rooms (name, capacity, has_projector, is_active, type, qr_token) "
                "SELECT 'Sala ' || g, 30, true, true, 'AULA', md5(g::text || random()::text) "
                "FROM generate_series(1, :n) g"
            ),
            {"n": args.rooms},
        )
        # Reservas seguidas de 1 hora em cada sala, com o "agora" a meio: metade no passado
        # (confirmadas, 10% canceladas) e metade no futuro (pendentes). Sem sobreposições.
        db.execute(
            text(
                """
                INSERT INTO reservations
                    (user_id, room_id, start_time, end_time, purpose, status, confirmed_at)
                SELECT 2 + (g % :users), 1 + (g % :rooms), s.t, s.t + interval '1 hour',
                       'Reserva de carga ' || g,
                       CASE WHEN s.t + interval '1 hour' <= now()
                            THEN (CASE WHEN g % 10 = 0 THEN 'cancelada' ELSE 'confirmada' END)
                            ELSE 'pendente' END::reservationstatus,
                       CASE WHEN s.t + interval '1 hour' <= now() AND g % 10 <> 0
                            THEN s.t END
                FROM generate_series(0, :total - 1) g
                CROSS JOIN LATERAL (
                    SELECT date_trunc('hour', now())
                           + ((g / :rooms) - :half) * interval '1 hour' AS t
                ) s
                """
            ),
            {
                "users": args.users,
                "rooms": args.rooms,
                "total": args.reservations,
                "half": slots // 2,
            },
        )
        db.execute(
            text(
                """
                INSERT INTO reports (user_id, room_id, description, status, created_at)
                SELECT 2 + (g % :users), 1 + (g % :rooms),
                       'Avaria de carga número ' || g || ' reportada nesta sala.',
                       (CASE WHEN g % 3 = 0 THEN 'pendente' ELSE 'resolvido' END)::reportstatus,
                       now() - (g % 90) * interval '1 day' - (g % 24) * interval '1 hour'
                FROM generate_series(1, :reports) g
                """
            ),
            {"users": args.users, "rooms": args.rooms, "reports": args.reports},
        )
        db.execute(
            text(
                """
                INSERT INTO activity_logs (user_id, action_type, description, created_at)
                SELECT user_id, 'reserva_pendente', 'Reserva de carga ' || id,
                       -- hora distinta em cada registo (o id desempata): sem empates em massa,
                       -- que não existem num sistema real e distorciam o dashboard
                       LEAST(start_time - interval '1 day', now()) - id * interval '1 millisecond'
                FROM reservations
                """
            )
        )
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        db.execute(text("ANALYZE"))
        size = db.scalar(text("SELECT pg_size_pretty(pg_database_size(current_database()))"))
        total = db.scalar(text("SELECT count(*) FROM reservations"))
        logs = db.scalar(text("SELECT count(*) FROM activity_logs"))
    print(
        f"Base {make_url(BENCH_URL).database}: {total} reservas, {args.rooms} salas, "
        f"{args.users} utilizadores, {args.reports} reportes, {logs} registos de atividade, "
        f"{size} em disco, "
        f"criada em {time.perf_counter() - started:.1f} s"
    )


if __name__ == "__main__":
    main()
