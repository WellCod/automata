"""Preserva o contrato MCP aprovado e registra o catálogo observado."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0066"
down_revision = "0065"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mcp_server", sa.Column("observed_tools", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("mcp_server", "observed_tools")
