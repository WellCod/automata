import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.config import Base


class DataSubjectRequestItem(Base):
    """Um dos ids do titular num pedido, com a própria situação (ADR-0067)."""

    __tablename__ = "data_subject_request_item"

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_subject_request.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # sha256 do user_id: o histórico não guarda o id em claro
    subject_hash: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # hash da integração, quando o id é de um usuário final dela
    integration_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # id em claro só enquanto o arquivo da exportação vale; a exclusão nunca guarda
    subject: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    counts: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DataSubjectRequest(Base):
    """Pedido de exportação ou exclusão dos dados de um titular (ADR-0032).

    A mesma pessoa pode ter vários ids: cada um é um `DataSubjectRequestItem`. O pedido só
    fica `done` quando todos os ids terminaram.
    """

    __tablename__ = "data_subject_request"
    __table_args__ = (Index("uq_data_subject_request_retry_of", "retry_of_id", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # export, erase
    items: Mapped[list[DataSubjectRequestItem]] = relationship(
        order_by=DataSubjectRequestItem.position,
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    requested_by: Mapped[str] = mapped_column(String(255), nullable=False)
    # panel (owner), integration (token) ou self (o próprio usuário do painel), ADR-0036
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="panel")
    counts: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    # JSON compactado com gzip, só na exportação
    result: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # prazo legal (ADR-0036) e quando cada aviso saiu: um de cada por pedido
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_alerted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    due_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # pedido que este refaz; único, para dois cliques não criarem dois (ADR-0067)
    retry_of_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_subject_request.id", ondelete="SET NULL"),
        nullable=True,
    )
    # quem clicou em refazer; `requested_by` segue sendo o dono do pedido original
    retried_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # comprovante da exclusão como foi emitido, e o sha256 dele
    receipt: Mapped[str | None] = mapped_column(Text, nullable=True, deferred=True)
    receipt_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
