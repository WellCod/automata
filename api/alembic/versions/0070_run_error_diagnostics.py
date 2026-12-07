"""Guarda o tipo de falha da execução para diagnóstico do owner."""

import sqlalchemy as sa

from alembic import op

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_run", sa.Column("error_type", sa.String(64)))
    op.add_column("agent_run", sa.Column("error_request_id", sa.String(36)))


def downgrade() -> None:
    op.drop_column("agent_run", "error_request_id")
    op.drop_column("agent_run", "error_type")
