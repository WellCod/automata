"""Pedido do titular com vários ids, refeito a partir de outro e com comprovante (ADR-0067)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0089"
down_revision = "0088"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "data_subject_request_item",
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("data_subject_request.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("subject_hash", sa.String(64), primary_key=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("integration_hash", sa.String(64)),
        sa.Column("subject", sa.String(255)),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("counts", postgresql.JSONB()),
        sa.Column("error", sa.Text()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
    )
    # todo pedido antigo tem um id só, com a situação do próprio pedido
    op.execute(
        "INSERT INTO data_subject_request_item (request_id, subject_hash, position, "
        "integration_hash, subject, status, counts, error, finished_at) "
        "SELECT id, subject_hash, 0, integration_hash, subject, status, counts, error, "
        "finished_at FROM data_subject_request"
    )
    op.create_index(
        "ix_data_subject_request_item_subject_hash", "data_subject_request_item", ["subject_hash"]
    )
    op.create_index(
        "ix_data_subject_request_item_integration_hash",
        "data_subject_request_item",
        ["integration_hash"],
    )
    op.drop_index("ix_data_subject_request_integration_hash", table_name="data_subject_request")
    op.drop_index("ix_data_subject_request_subject_hash", table_name="data_subject_request")
    for column in ("subject", "subject_hash", "integration_hash"):
        op.drop_column("data_subject_request", column)

    op.add_column(
        "data_subject_request",
        sa.Column(
            "retry_of_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("data_subject_request.id", ondelete="SET NULL"),
        ),
    )
    # um pedido só é refeito uma vez: dois cliques não criam dois
    op.create_index(
        "uq_data_subject_request_retry_of", "data_subject_request", ["retry_of_id"], unique=True
    )
    op.add_column("data_subject_request", sa.Column("retried_by", sa.String(255)))
    op.add_column("data_subject_request", sa.Column("receipt", sa.Text()))
    op.add_column("data_subject_request", sa.Column("receipt_sha256", sa.String(64)))


def downgrade() -> None:
    """O pedido com vários ids fica só com o primeiro: a versão anterior guarda um por pedido."""
    for column in ("receipt_sha256", "receipt", "retried_by"):
        op.drop_column("data_subject_request", column)
    op.drop_index("uq_data_subject_request_retry_of", table_name="data_subject_request")
    op.drop_column("data_subject_request", "retry_of_id")
    op.add_column("data_subject_request", sa.Column("subject", sa.String(255)))
    op.add_column("data_subject_request", sa.Column("subject_hash", sa.String(64)))
    op.add_column("data_subject_request", sa.Column("integration_hash", sa.String(64)))
    op.execute(
        "UPDATE data_subject_request AS request SET subject = item.subject, "
        "subject_hash = item.subject_hash, integration_hash = item.integration_hash "
        "FROM data_subject_request_item AS item "
        "WHERE item.request_id = request.id AND item.position = 0"
    )
    op.execute("DELETE FROM data_subject_request WHERE subject_hash IS NULL")
    op.alter_column("data_subject_request", "subject_hash", nullable=False)
    op.create_index(
        "ix_data_subject_request_subject_hash", "data_subject_request", ["subject_hash"]
    )
    op.create_index(
        "ix_data_subject_request_integration_hash", "data_subject_request", ["integration_hash"]
    )
    op.drop_table("data_subject_request_item")
