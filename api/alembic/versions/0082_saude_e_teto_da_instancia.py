"""Batimento de cada parte da instância e teto mensal de custo (ADR-0053)."""

import sqlalchemy as sa

from alembic import op

revision = "0082"
down_revision = "0081"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "instance_heartbeat",
        sa.Column("part", sa.String(32), primary_key=True),
        sa.Column("last_ok_at", sa.DateTime(timezone=True)),
        sa.Column("last_failed_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "instance_budget",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("monthly_usd", sa.Numeric(12, 4), nullable=False),
        sa.Column("hard_stop", sa.Boolean(), nullable=False),
        sa.Column("warned_period", sa.String(6)),
        sa.Column("exceeded_period", sa.String(6)),
        sa.Column("updated_by", sa.String(255), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("instance_budget")
    op.drop_table("instance_heartbeat")
