"""Torna único o índice de e-mail sem diferença de caixa."""

import sqlalchemy as sa

from alembic import op

revision = "0074"
down_revision = "0073"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_user_account_email_lower", table_name="user_account")
    op.create_index(
        "ix_user_account_email_lower", "user_account", [sa.text("lower(email)")], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_user_account_email_lower", table_name="user_account")
    op.create_index("ix_user_account_email_lower", "user_account", [sa.text("lower(email)")])
