"""Guarda nome e descrição no histórico de versões."""

import sqlalchemy as sa

from alembic import op

revision = "0068"
down_revision = "0067"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_config_version", sa.Column("name", sa.String(255), nullable=True))
    op.add_column("agent_config_version", sa.Column("description", sa.Text(), nullable=True))
    op.execute("""
        UPDATE agent_config_version AS version
        SET name = config.name, description = config.description
        FROM agent_config AS config
        WHERE version.config_id = config.id
    """)
    op.alter_column("agent_config_version", "name", nullable=False)
    op.alter_column("agent_config_version", "description", nullable=False)


def downgrade() -> None:
    op.drop_column("agent_config_version", "description")
    op.drop_column("agent_config_version", "name")
