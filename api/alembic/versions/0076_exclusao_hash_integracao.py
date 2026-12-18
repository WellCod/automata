"""Identifica a integração dos pedidos de exclusão em andamento."""

import sqlalchemy as sa

from alembic import op

revision = "0076"
down_revision = "0075"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("data_subject_request", sa.Column("integration_hash", sa.String(64)))
    # O hash do titular antigo não permite descobrir a integração.
    op.execute(
        "UPDATE data_subject_request SET integration_hash = 'unknown' "
        "WHERE kind = 'erase' AND status IN ('pending', 'running')"
    )
    op.create_index(
        "ix_data_subject_request_integration_hash", "data_subject_request", ["integration_hash"]
    )


def downgrade() -> None:
    op.drop_index("ix_data_subject_request_integration_hash", table_name="data_subject_request")
    op.drop_column("data_subject_request", "integration_hash")
