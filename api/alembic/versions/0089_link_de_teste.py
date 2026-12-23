"""Link de teste compartilhável e marca dele em runs e consumo (ADR-0059)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0089"
down_revision = "0088"
branch_labels = None
depends_on = None

# parciais: quase todo run e consumo é de conversa. O segundo soma o teto de custo do link
# só pelo índice, porque a conta é refeita a cada mensagem
_INDEXES = {
    "ix_agent_run_share_link": "agent_run (share_link_id, created_at) "
    "WHERE share_link_id IS NOT NULL",
    "ix_usage_event_share_cost": "usage_event (share_link_id) INCLUDE (cost) "
    "WHERE share_link_id IS NOT NULL",
}


def _timestamp(name: str, *, default_now: bool = False, nullable: bool = False) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.func.now() if default_now else None,
    )


def upgrade() -> None:
    op.create_table(
        "share_link",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "config_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_config.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pinned_versions", postgresql.JSONB(), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("secret_hash", sa.String(64), nullable=False),
        sa.Column("password_hash", sa.String(255)),
        sa.Column("max_messages", sa.Integer(), nullable=False),
        sa.Column("messages_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_cost_usd", sa.Numeric(12, 4), nullable=False),
        sa.Column("accepted_tools", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        _timestamp("created_at", default_now=True),
        _timestamp("expires_at"),
        _timestamp("revoked_at", nullable=True),
    )
    op.create_index("ix_share_link_config", "share_link", ["config_id", "created_at"])
    op.create_table(
        "share_visitor",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "link_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("share_link.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(64), nullable=False),
        _timestamp("running_until", nullable=True),
        _timestamp("erasing_at", nullable=True),
        _timestamp("created_at", default_now=True),
        _timestamp("last_seen_at", default_now=True),
    )
    op.create_index("ix_share_visitor_link", "share_visitor", ["link_id", "created_at"])
    for table in ("agent_run", "usage_event"):
        op.add_column(table, sa.Column("share_link_id", postgresql.UUID(as_uuid=True)))
    with op.get_context().autocommit_block():
        for name, target in _INDEXES.items():
            op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {target}")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        for name in _INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
    for table in ("usage_event", "agent_run"):
        op.drop_column(table, "share_link_id")
    op.drop_table("share_visitor")
    op.drop_table("share_link")
