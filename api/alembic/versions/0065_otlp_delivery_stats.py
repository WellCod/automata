"""Registra a idade da fila e os resultados de entrega OTLP."""

import sqlalchemy as sa

from alembic import op

revision = "0065"
down_revision = "0064"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("otlp_batch", sa.Column("enqueued_at", sa.DateTime(timezone=True)))
    op.execute(sa.text("UPDATE otlp_batch SET enqueued_at = LEAST(available_at, now())"))
    op.alter_column("otlp_batch", "enqueued_at", nullable=False, server_default=sa.func.now())
    op.create_table(
        "otlp_delivery_stats",
        sa.Column("destination", sa.String(64), primary_key=True),
        sa.Column("accepted_spans", sa.BigInteger(), nullable=False),
        sa.Column("rejected_spans", sa.BigInteger(), nullable=False),
        sa.Column("partial_batches", sa.BigInteger(), nullable=False),
        sa.Column("discarded_batches", sa.BigInteger(), nullable=False),
        sa.Column("last_delivery_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("otlp_delivery_stats")
    op.drop_column("otlp_batch", "enqueued_at")
