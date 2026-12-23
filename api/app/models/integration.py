import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base


class Integration(Base):
    """Cadastro do sistema consumidor (ADR-0052).

    O id é a identidade no `sub` dos tokens (`integration:<id>`): memória, sessões, orçamento
    e dados do titular dependem dele, e por isso ele não muda quando a credencial é renovada.
    """

    __tablename__ = "integration"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    agent_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    team_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    workflow_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    # suíte de testes que o token pode rodar e consultar, para o CI do consumidor (ADR-0016)
    eval_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    # valem no lugar dos gravados no JWT: mudar o acesso não exige emitir de novo
    scopes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    # teto mensal de cada usuário final, um valor só para todos (ADR-0065); vazio não limita
    person_monthly_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    # webhook de saída (ADR-0057): URL e segredo cifrados juntos, como nos avisos
    webhook_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    webhook_events: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    webhook_last_status: Mapped[str | None] = mapped_column(String(255), nullable=True)
    webhook_last_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class IntegrationToken(Base):
    """Credencial de uma integração (ADR-0052): um JWT emitido, revogável pelo jti."""

    __tablename__ = "integration_token"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    integration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("integration.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    jti: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    # os gravados no JWT na emissão; quem decide o acesso são os da integração
    scopes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # kid da chave que assinou; vazio = emitido antes do kid (ADR-0026)
    signing_kid: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # renovada: deixa de valer aqui, mesmo que o JWT vença depois
    overlap_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # menor marco do aviso de vencimento que já saiu (14, 7 ou 1 dia)
    expiry_notice_days: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    # credencial de minutos do "testar agora" (ADR-0057) e o único config que ela alcança
    test_config_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class IntegrationDelivery(Base):
    """Evento a entregar no webhook da integração (ADR-0057); o id é o da entrega."""

    __tablename__ = "integration_delivery"
    __table_args__ = (Index("ix_integration_delivery_due", "status", "next_attempt_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    integration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("integration.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event: Mapped[str] = mapped_column(String(40), nullable=False)
    # pronto na criação: a nova tentativa manda exatamente o mesmo corpo
    body: Mapped[str] = mapped_column(Text, nullable=False)
    # conversa citada no corpo, para a exclusão do titular achar a entrega
    session_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    # pending | delivered | failed
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_result: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IntegrationSession(Base):
    """Prova persistida do vínculo da sessão de integração com o titular."""

    __tablename__ = "integration_session"

    session_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_hash: Mapped[str] = mapped_column(String(64), nullable=False)
