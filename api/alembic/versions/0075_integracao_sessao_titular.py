"""Vincula a sessão de integração ao titular que a iniciou."""

import sqlalchemy as sa

from alembic import op

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "integration_session",
        sa.Column("session_hash", sa.String(64), primary_key=True),
        sa.Column("owner_hash", sa.String(64), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("integration_session")
