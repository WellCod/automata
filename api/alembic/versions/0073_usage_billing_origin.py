"""Registra a origem contábil das chamadas sem inferir o histórico."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usage_event", sa.Column("billing_costs", postgresql.JSONB(none_as_null=True)))
    op.add_column("embedding_usage", sa.Column("billing_source", sa.String(32)))


def downgrade() -> None:
    op.drop_column("embedding_usage", "billing_source")
    op.drop_column("usage_event", "billing_costs")
