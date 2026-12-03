"""Registra o histórico de aprovações dos contratos MCP."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0067"
down_revision = "0066"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mcp_tool_review_approval",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "server_id",
            UUID(as_uuid=True),
            sa.ForeignKey("mcp_server.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("approved_by", sa.String(255), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("previous_contract", JSONB(), nullable=False),
        sa.Column("approved_contract", JSONB(), nullable=False),
    )
    op.create_index(
        "ix_mcp_tool_review_approval_server_date",
        "mcp_tool_review_approval",
        ["server_id", "approved_at", "id"],
    )


def downgrade() -> None:
    op.drop_table("mcp_tool_review_approval")
