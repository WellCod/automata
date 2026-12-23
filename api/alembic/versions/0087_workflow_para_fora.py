"""Workflow, webhook de saída e credencial de teste nas integrações (ADR-0057)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0087"
down_revision = "0086"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "integration",
        sa.Column("workflow_ids", postgresql.JSONB(), nullable=False, server_default="[]"),
    )
    op.add_column("integration", sa.Column("webhook_encrypted", sa.Text()))
    op.add_column("integration", sa.Column("webhook_host", sa.String(255)))
    op.add_column(
        "integration",
        sa.Column("webhook_events", postgresql.JSONB(), nullable=False, server_default="[]"),
    )
    op.add_column("integration", sa.Column("webhook_last_status", sa.String(255)))
    op.add_column("integration", sa.Column("webhook_last_at", sa.DateTime(timezone=True)))
    op.add_column("integration_token", sa.Column("test_config_id", postgresql.UUID(as_uuid=True)))
    op.create_table(
        "integration_delivery",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "integration_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("integration.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("event", sa.String(40), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("session_id", sa.String(255), index=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_result", sa.String(255)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Index("ix_integration_delivery_due", "status", "next_attempt_at"),
    )


def downgrade() -> None:
    op.drop_table("integration_delivery")
    # sem a coluna, a credencial de teste apareceria como a atual da integração
    op.execute("DELETE FROM integration_token WHERE test_config_id IS NOT NULL")
    op.drop_column("integration_token", "test_config_id")
    # o acesso a workflow sairia da tela e continuaria valendo nos scopes
    op.execute("""
        UPDATE integration SET scopes = coalesce(
            (SELECT jsonb_agg(scope) FROM jsonb_array_elements_text(scopes) AS scope
             WHERE scope NOT LIKE 'workflows:%'), '[]'::jsonb)
    """)
    for column in (
        "webhook_last_at",
        "webhook_last_status",
        "webhook_events",
        "webhook_host",
        "webhook_encrypted",
        "workflow_ids",
    ):
        op.drop_column("integration", column)
