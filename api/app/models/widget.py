import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base


class WidgetVisitor(Base):
    """Sessão de quem conversa pelo chat do site (ADR-0060), presa a um canal.

    A pessoa identificada tem uma sessão por aparelho e uma conversa só; a anônima, uma
    sessão e uma conversa.
    """

    __tablename__ = "widget_visitor"
    __table_args__ = (
        Index("ix_widget_visitor_user", "user_id"),
        Index("ix_widget_visitor_expires", "expires_at"),
        # a mesma assinatura do site não abre duas sessões
        Index(
            "uq_widget_visitor_proof",
            "channel_id",
            "proof_hash",
            unique=True,
            postgresql_where=text("proof_hash IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("channel.id", ondelete="CASCADE"), nullable=False
    )
    # web:<canal>:v:<sorteado> ou web:<canal>:u:<id do site>: dono da conversa e titular
    user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    identified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # credencial do navegador; em claro só existe na resposta que abriu a sessão
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    proof_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
