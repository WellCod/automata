"""Regras em observação no run e revisão do bloqueio (ADR-0063).

O índice sai com CONCURRENTLY, fora da transação, para não travar escrita em tabela grande.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0083"
down_revision = "0082"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_run", sa.Column("observed_by", postgresql.ARRAY(sa.String(32))))
    op.add_column("agent_run", sa.Column("observed_detail", postgresql.JSONB()))
    op.add_column("agent_run", sa.Column("block_review", sa.String(16)))
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_agent_run_observed "
            "ON agent_run (created_at) WHERE observed_by IS NOT NULL"
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_agent_run_observed")
    op.drop_column("agent_run", "block_review")
    op.drop_column("agent_run", "observed_detail")
    op.drop_column("agent_run", "observed_by")
