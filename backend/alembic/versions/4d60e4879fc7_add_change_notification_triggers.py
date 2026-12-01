"""triggers de notificação para o SSE

Revision ID: 4d60e4879fc7
Revises: 937bd90c0142
Create Date: 2026-12-01 23:22:00.776458

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4d60e4879fc7"
down_revision: str | Sequence[str] | None = "937bd90c0142"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("reservations", "rooms", "reports")


def upgrade() -> None:
    # Avisa (NOTIFY) quando uma destas tabelas muda. O aviso só leva o nome da tabela e
    # é entregue quando a transação termina; várias alterações na mesma transação juntam-se.
    op.execute(
        """
        CREATE FUNCTION notify_table_change() RETURNS trigger AS $$
        BEGIN
            PERFORM pg_notify('roomly_changes', TG_TABLE_NAME);
            RETURN NULL;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for table in TABLES:
        op.execute(
            f"""
            CREATE TRIGGER {table}_notify
            AFTER INSERT OR UPDATE OR DELETE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION notify_table_change()
            """
        )


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TRIGGER {table}_notify ON {table}")
    op.execute("DROP FUNCTION notify_table_change()")
