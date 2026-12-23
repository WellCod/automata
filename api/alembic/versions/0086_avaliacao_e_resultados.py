"""Avaliação das respostas, conversa inteira, lacunas da base e resultados (ADR-0054)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0086"
down_revision = "0084"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "run_feedback",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("run_id", sa.String(255), nullable=False),
        sa.Column(
            "agent_config_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_config.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rated_by", sa.String(255)),
        sa.Column("own", sa.Boolean(), nullable=False),
        sa.Column("rating", sa.String(8)),
        sa.Column("reason", sa.String(24)),
        sa.Column("comment", sa.Text()),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "uq_run_feedback_run_person", "run_feedback", ["run_id", "rated_by"], unique=True
    )
    op.create_index("ix_run_feedback_config", "run_feedback", ["agent_config_id", "created_at"])
    op.create_index("ix_run_feedback_person", "run_feedback", ["rated_by"])
    op.create_index("ix_run_feedback_created_at", "run_feedback", ["created_at"])
    # tabela grande: fora da transação, para não travar a gravação dos runs
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_agent_run_session_created"
            " ON agent_run (session_id, created_at)"
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_agent_run_session_created")
    op.drop_table("run_feedback")
