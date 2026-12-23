import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base


class AlertDestination(Base):
    """Destino de aviso da instância (ADR-0021): assina eventos de todos os configs."""

    __tablename__ = "alert_destination"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # webhook ou email (ADR-0037); o e-mail não tem URL nem segredo
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="webhook")
    webhook_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_host: Mapped[str] = mapped_column(String(255), nullable=False)
    email_to: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    events: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    last_status: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AlertSent(Base):
    """Aviso já mandado por config, evento e janela (mês do orçamento, hora do pico de erro).

    A chave primária é a trava: com mais de uma réplica, só quem insere a linha avisa.
    """

    __tablename__ = "alert_sent"

    agent_config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_config.id", ondelete="CASCADE"), primary_key=True
    )
    event: Mapped[str] = mapped_column(String(32), primary_key=True)
    window: Mapped[str] = mapped_column(String(16), primary_key=True)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AlertThreshold(Base):
    """Limites dos avisos de erro e de latência (ADR-0065).

    A linha sem config é a da instância; a de um config substitui todos os valores dela.
    """

    __tablename__ = "alert_threshold"
    __table_args__ = (
        UniqueConstraint(
            "agent_config_id", name="uq_alert_threshold_config", postgresql_nulls_not_distinct=True
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    agent_config_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_config.id", ondelete="CASCADE"), nullable=True
    )
    # vazio desliga o aviso
    error_rate_percent: Mapped[int | None] = mapped_column(Integer, nullable=True)
    p95_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # com menos runs que isso na janela, nenhum dos dois avisa
    min_runs: Mapped[int] = mapped_column(Integer, nullable=False)
    window_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(255), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AlertEpisode(Base):
    """Problemas já avisados de uma base ou de um servidor MCP (ADR-0065).

    Só o que não está em `known` gera aviso novo; a linha some quando tudo se resolve.
    """

    __tablename__ = "alert_episode"

    # base:<id> ou mcp:<id>
    subject: Mapped[str] = mapped_column(String(80), primary_key=True)
    event: Mapped[str] = mapped_column(String(32), primary_key=True)
    known: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
