"""Canal de chat no site do cliente (ADR-0060)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0093"
down_revision = "0092"
branch_labels = None
depends_on = None

# soma o gasto do canal no mês só pelo índice, porque a conta é refeita a cada mensagem
_COST_INDEX = "ix_usage_event_channel_cost"


def _timestamp(name: str, *, default_now: bool = False, nullable: bool = False) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.func.now() if default_now else None,
    )


def upgrade() -> None:
    op.add_column("channel", sa.Column("web_settings", postgresql.JSONB(none_as_null=True)))
    op.create_table(
        "widget_visitor",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "channel_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("channel.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("identified", sa.Boolean(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("proof_hash", sa.String(64)),
        _timestamp("created_at", default_now=True),
        _timestamp("last_seen_at", default_now=True),
        _timestamp("expires_at"),
        _timestamp("ended_at", nullable=True),
    )
    op.create_index("ix_widget_visitor_user", "widget_visitor", ["user_id"])
    op.create_index("ix_widget_visitor_expires", "widget_visitor", ["expires_at"])
    # é o que faz a assinatura do site valer uma vez só
    op.create_index(
        "uq_widget_visitor_proof",
        "widget_visitor",
        ["channel_id", "proof_hash"],
        unique=True,
        postgresql_where=sa.text("proof_hash IS NOT NULL"),
    )
    op.add_column("usage_event", sa.Column("channel_id", postgresql.UUID(as_uuid=True)))
    with op.get_context().autocommit_block():
        op.execute(
            f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {_COST_INDEX} "
            "ON usage_event (channel_id, period) INCLUDE (cost) WHERE channel_id IS NOT NULL"
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {_COST_INDEX}")
    op.drop_column("usage_event", "channel_id")
    op.drop_table("widget_visitor")
    # o código anterior não conhece o canal do site e o trataria como Slack
    op.execute("DELETE FROM channel WHERE kind = 'web'")
    op.drop_column("channel", "web_settings")
