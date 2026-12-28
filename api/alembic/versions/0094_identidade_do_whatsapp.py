"""Id da Meta e telefone da mesma pessoa no WhatsApp (ADR-0070)."""

import sqlalchemy as sa

from alembic import op

revision = "0094"
down_revision = "0093"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # nasce vazia: a Meta manda o id junto do telefone, e cada pessoa entra ao escrever
    op.create_table(
        "whatsapp_identity",
        sa.Column("bsuid", sa.String(140), primary_key=True),
        sa.Column("phone", sa.String(20)),
        sa.Column("person", sa.String(140), nullable=False),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_whatsapp_identity_phone", "whatsapp_identity", ["phone"])
    op.create_index("ix_whatsapp_identity_person", "whatsapp_identity", ["person"])


def downgrade() -> None:
    op.drop_table("whatsapp_identity")
