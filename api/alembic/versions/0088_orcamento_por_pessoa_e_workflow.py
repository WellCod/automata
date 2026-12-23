"""Teto por pessoa, orçamento de workflow, consumo por membro e alertas com limite (ADR-0065)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0088"
down_revision = "0087"
branch_labels = None
depends_on = None

# os dois tetos são conferidos antes de cada run e de cada etapa: a soma sai só do índice.
# Parciais porque a maior parte do consumo não tem pessoa nem workflow
_INDEXES = {
    "ix_usage_event_person_cost": "usage_event (person_key, period) INCLUDE (cost) "
    "WHERE person_key IS NOT NULL",
    "ix_usage_event_workflow_cost": "usage_event (workflow_config_id, period) INCLUDE (cost) "
    "WHERE workflow_config_id IS NOT NULL",
}

# só o mês corrente entra no orçamento: sem isto, o workflow que já gastou no mês da
# atualização começaria do zero
_BACKFILL_WORKFLOW = """
UPDATE usage_event AS usage
SET workflow_config_id = parent.agent_config_id
FROM agent_run AS step
JOIN agent_run AS parent ON parent.run_id = step.parent_run_id
WHERE usage.run_id = step.run_id
  AND usage.agent_config_id = step.agent_config_id
  AND usage.period = to_char(now() AT TIME ZONE 'UTC', 'YYYYMM')
"""


def upgrade() -> None:
    for table in ("integration", "channel"):
        op.add_column(table, sa.Column("person_monthly_usd", sa.Numeric(12, 4)))
    op.add_column("usage_event", sa.Column("person_key", sa.String(64)))
    op.add_column("usage_event", sa.Column("workflow_config_id", postgresql.UUID(as_uuid=True)))
    op.execute(_BACKFILL_WORKFLOW)
    op.add_column("agent_run", sa.Column("member_usage", postgresql.JSONB()))

    op.add_column("knowledge_base", sa.Column("stale_after_days", sa.Integer()))
    op.add_column("knowledge_content", sa.Column("last_ok_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE knowledge_content SET last_ok_at = updated_at WHERE status = 'completed'")
    op.add_column(
        "knowledge_content",
        sa.Column("refresh_failures", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "knowledge_connector",
        sa.Column("sync_failures", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "alert_threshold",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "agent_config_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_config.id", ondelete="CASCADE"),
        ),
        sa.Column("error_rate_percent", sa.Integer()),
        sa.Column("p95_ms", sa.Integer()),
        sa.Column("min_runs", sa.Integer(), nullable=False),
        sa.Column("window_minutes", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.String(255), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        # a linha sem config é a da instância: também só pode haver uma
        sa.UniqueConstraint(
            "agent_config_id", name="uq_alert_threshold_config", postgresql_nulls_not_distinct=True
        ),
    )
    op.create_table(
        "alert_episode",
        sa.Column("subject", sa.String(80), primary_key=True),
        sa.Column("event", sa.String(32), primary_key=True),
        sa.Column("known", postgresql.JSONB(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    with op.get_context().autocommit_block():
        for name, target in _INDEXES.items():
            op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {target}")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        for name in _INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
    op.drop_table("alert_episode")
    op.drop_table("alert_threshold")
    op.drop_column("knowledge_connector", "sync_failures")
    op.drop_column("knowledge_content", "refresh_failures")
    op.drop_column("knowledge_content", "last_ok_at")
    op.drop_column("knowledge_base", "stale_after_days")
    op.drop_column("agent_run", "member_usage")
    op.drop_column("usage_event", "workflow_config_id")
    op.drop_column("usage_event", "person_key")
    for table in ("channel", "integration"):
        op.drop_column(table, "person_monthly_usd")
