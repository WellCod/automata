"""Registra a expiração do conteúdo de execuções de teste."""

import sqlalchemy as sa

from alembic import op

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("eval_run", sa.Column("content_expired_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("eval_run", "content_expired_at")
