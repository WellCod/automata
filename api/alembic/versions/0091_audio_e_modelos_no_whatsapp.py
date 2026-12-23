"""Transcrição de áudio e modelos de mensagem no WhatsApp (ADR-0061)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0091"
down_revision = "0090"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # vazio é desligado: canal existente continua pedindo texto a quem manda áudio
    op.add_column("channel", sa.Column("transcription_model", sa.String(64)))
    op.add_column("channel", sa.Column("business_account_id", sa.String(32)))
    op.add_column("channel_conversation", sa.Column("audio_notice_at", sa.DateTime(timezone=True)))
    op.add_column("channel_message", sa.Column("request_id", postgresql.UUID(as_uuid=True)))
    # segunda barreira contra o clique repetido: a primeira é a trava da conversa. A coluna
    # nasce vazia, então o índice parcial não varre nada além da tabela
    op.create_index(
        "uq_channel_message_request",
        "channel_message",
        ["conversation_id", "request_id"],
        unique=True,
        postgresql_where=sa.text("request_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_channel_message_request", table_name="channel_message")
    op.drop_column("channel_message", "request_id")
    op.drop_column("channel_conversation", "audio_notice_at")
    op.drop_column("channel", "business_account_id")
    op.drop_column("channel", "transcription_model")
