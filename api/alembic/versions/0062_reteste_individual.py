"""Distingue retestes individuais de execuções da suíte.

Revision ID: 0062
Revises: 0061

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0062"
down_revision: str | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "eval_run",
        sa.Column("is_case_retry", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM eval_run WHERE is_case_retry LIMIT 1")):
        raise RuntimeError("Há retestes individuais que a versão anterior não distingue")
    op.drop_column("eval_run", "is_case_retry")
