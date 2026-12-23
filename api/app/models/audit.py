import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base


class AuditEvent(Base):
    """Trilha de auditoria (ADR-0041). Sem FK: a trilha sobrevive ao config apagado."""

    __tablename__ = "audit_event"
    __table_args__ = (
        Index("ix_audit_event_created", "created_at"),
        Index("ix_audit_event_actor_created", "actor", "created_at"),
        Index("ix_audit_event_config_created", "config_id", "created_at"),
        Index(
            "ix_audit_event_unnumbered",
            "created_at",
            "id",
            postgresql_where=text("seq IS NULL"),
        ),
        Index("uq_audit_event_seq", "seq", unique=True, postgresql_where=text("seq IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # id do usuário do painel ou integration:<id>; vazio sem autenticação
    actor: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # método e rota modelo, como "POST /api/v1/configs/{config_id}/publish"
    action: Mapped[str] = mapped_column(String(255), nullable=False)
    config_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    params: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    # número no envio ao destino externo (ADR-0062), dado por quem envia, depois do commit;
    # vazio enquanto o evento não entrou na vez
    seq: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class AuditExport(Base):
    """Destino externo da trilha e o ponto em que o envio parou (ADR-0062). Uma linha, id 1.

    A linha fica depois de remover o destino: `last_seq` não pode voltar atrás, ou eventos
    diferentes sairiam com o mesmo número.
    """

    __tablename__ = "audit_export"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    # URL e segredo cifrados juntos; vazio sem destino
    webhook_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # só entram eventos a partir daqui; vazio manda a trilha guardada desde o início
    start_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # último número dado e último confirmado pelo destino com 2xx (o cursor)
    last_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sent_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    # eventos por lote; cai pela metade quando o destino responde 413
    batch_size: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    # quem está enviando agora, e até quando a reserva vale se o processo cair
    lease_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # falhas seguidas e quando tentar de novo
    failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # aviso de falha entregue (vazio depois do aviso de volta) e a próxima tentativa de avisar
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_alert_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # eventos que a retenção apagou sem o destino ter recebido
    lost_events: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    lost_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
