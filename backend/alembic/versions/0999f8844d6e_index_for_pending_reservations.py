"""index for pending reservations

Revision ID: 0999f8844d6e
Revises: 032c28d5a593
Create Date: 2026-12-05 00:04:11.130101

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0999f8844d6e"
down_revision: str | Sequence[str] | None = "032c28d5a593"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # O expire_pending corre em quase todos os pedidos e procura reservas pendentes já
    # passadas. Sem este índice, lia a tabela inteira de cada vez.
    op.create_index(
        "ix_reservations_pending_start",
        "reservations",
        ["start_time"],
        postgresql_where=sa.text("status = 'pendente'"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_reservations_pending_start",
        table_name="reservations",
        postgresql_where=sa.text("status = 'pendente'"),
    )
