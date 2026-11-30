"""Fila persistente dos lotes OTLP já filtrados.

Revision ID: 0063
Revises: 0062
"""

import sqlalchemy as sa

from alembic import op

revision = "0063"
down_revision = "0062"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "otlp_batch",
        sa.Column("destination", sa.String(64), primary_key=True),
        sa.Column("batch_id", sa.String(64), primary_key=True),
        sa.Column("payload", sa.LargeBinary(), nullable=True),
        sa.Column(
            "available_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "ix_otlp_batch_ready",
        "otlp_batch",
        ["destination", "available_at"],
        postgresql_where=sa.text("payload IS NOT NULL"),
    )


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM otlp_batch WHERE payload IS NOT NULL LIMIT 1")):
        raise RuntimeError("Há lotes OTLP aguardando envio")
    op.drop_table("otlp_batch")
