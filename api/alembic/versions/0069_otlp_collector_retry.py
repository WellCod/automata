"""Persiste a espera e a recusa de lotes na fila OTLP."""

import sqlalchemy as sa

from alembic import op

revision = "0069"
down_revision = "0068"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "otlp_batch", sa.Column("retry_step", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("otlp_batch", sa.Column("retry_started_at", sa.DateTime(timezone=True)))
    op.add_column(
        "otlp_batch",
        sa.Column("collector_refused", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("otlp_batch", sa.Column("discard_reason", sa.String(32)))
    op.add_column(
        "otlp_delivery_stats", sa.Column("last_rejection_alert_at", sa.DateTime(timezone=True))
    )


def downgrade() -> None:
    op.drop_column("otlp_delivery_stats", "last_rejection_alert_at")
    for column in ("discard_reason", "collector_refused", "retry_started_at", "retry_step"):
        op.drop_column("otlp_batch", column)
