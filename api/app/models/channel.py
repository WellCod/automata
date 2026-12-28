import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Numeric, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base

DEFAULT_HANDOFF_KEYWORDS = ["atendente", "humano"]
DEFAULT_HANDOFF_MESSAGE = "Vou te passar para uma pessoa da equipe. Um momento."
# aviso ao titular antes da primeira resposta e saída com exclusão (ADR-0045)
DEFAULT_WELCOME_MESSAGE = (
    "Olá! Você está falando com um assistente automático, com inteligência artificial. "
    "As mensagens desta conversa são guardadas para o atendimento. Para falar com uma "
    "pessoa, peça um atendente. Para encerrar e apagar seus dados, envie SAIR."
)
DEFAULT_EXIT_KEYWORDS = ["sair", "apagar meus dados"]


class Channel(Base):
    """Canal de conversa (ADR-0044): um número de WhatsApp, um app de Slack ou o chat de
    um site (ADR-0060) ligado a um agente, time ou workflow."""

    __tablename__ = "channel"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # whatsapp | slack | web
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_config.id", ondelete="CASCADE"), nullable=False
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # credencial do provedor em JSON cifrado com Fernet (ADR-0026); no canal do site, a chave
    # com que o servidor dele assina o id da pessoa, quando há uma
    credentials_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    handoff_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    handoff_keywords: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=lambda: list(DEFAULT_HANDOFF_KEYWORDS)
    )
    handoff_message: Mapped[str] = mapped_column(
        String(500), nullable=False, default=DEFAULT_HANDOFF_MESSAGE
    )
    # vazio não avisa: a responsabilidade pela transparência fica com quem configurou
    welcome_message: Mapped[str] = mapped_column(
        String(1000), nullable=False, default=DEFAULT_WELCOME_MESSAGE
    )
    exit_keywords: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=lambda: list(DEFAULT_EXIT_KEYWORDS)
    )
    # teto mensal de cada remetente, um valor só para todos (ADR-0065); vazio não limita
    person_monthly_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    # modelo que transcreve o áudio do WhatsApp (ADR-0061); vazio é desligado
    transcription_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # conta do WhatsApp Business, de onde saem os modelos de mensagem; não é segredo
    business_account_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # endereços, aparência, limites e teto do chat do site (`WebSettings`); vazio nos outros
    web_settings: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ChannelConversation(Base):
    """Uma pessoa num canal; o id é o `session_id` do agente."""

    __tablename__ = "channel_conversation"
    __table_args__ = (
        Index("uq_channel_conversation_external", "channel_id", "external_id", unique=True),
        Index("ix_channel_conversation_status", "status", "last_message_at"),
        Index("ix_channel_conversation_user", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("channel.id", ondelete="CASCADE"), nullable=False
    )
    # número ou id da Meta no WhatsApp; no Slack, canal e thread; no site, o id do visitante
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    # whatsapp:<número ou id da Meta>, slack:<usuário> ou web:<canal>:<v|u>:<id>: o user_id
    # do run, da memória e do titular
    user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    # bot | human | closed
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="bot")
    assigned_to: Mapped[str | None] = mapped_column(String(255), nullable=True)
    handoff_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # quando o aviso de primeiro contato saiu
    welcomed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # quando a pessoa soube que o áudio dela é transcrito por outro provedor (ADR-0061)
    audio_notice_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class WhatsAppIdentity(Base):
    """Telefone e id da Meta da mesma pessoa no WhatsApp (ADR-0070).

    A Meta esconde o telefone de quem tem nome de usuário e manda só o id por empresa
    (BSUID). Uma linha por id.
    """

    __tablename__ = "whatsapp_identity"
    __table_args__ = (
        Index("ix_whatsapp_identity_phone", "phone"),
        Index("ix_whatsapp_identity_person", "person"),
    )

    bsuid: Mapped[str] = mapped_column(String(140), primary_key=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # a primeira identidade vista: é o que vem depois de `whatsapp:` no `user_id` e não muda
    person: Mapped[str] = mapped_column(String(140), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ChannelMessage(Base):
    """Mensagem de uma conversa de canal, de entrada ou de saída."""

    __tablename__ = "channel_message"
    __table_args__ = (
        # o provedor reenvia o que não recebeu 200 a tempo: a mesma mensagem não roda duas vezes
        Index(
            "uq_channel_message_external",
            "channel_id",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
        # o mesmo envio de modelo pedido duas vezes (clique repetido) é uma linha só
        Index(
            "uq_channel_message_request",
            "conversation_id",
            "request_id",
            unique=True,
            postgresql_where=text("request_id IS NOT NULL"),
        ),
        Index("ix_channel_message_conversation", "conversation_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("channel.id", ondelete="CASCADE"), nullable=False
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("channel_conversation.id", ondelete="CASCADE"),
        nullable=False,
    )
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # in | out
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    # customer | agent | system | attendant:<user_id>
    author: Mapped[str] = mapped_column(String(255), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # entrada: received | transcribing | processing | review | answered...;
    # saída: sending | sent | failed | ignored
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    # id que a tela dá a cada envio de modelo de mensagem (ADR-0061)
    request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
