import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base


class RunFeedback(Base):
    """Avaliação de uma resposta (ADR-0054): uma por run e pessoa, e a nova troca a antiga."""

    __tablename__ = "run_feedback"
    __table_args__ = (
        Index("uq_run_feedback_run_person", "run_id", "rated_by", unique=True),
        Index("ix_run_feedback_config", "agent_config_id", "created_at"),
        # consulta e exclusão por titular
        Index("ix_run_feedback_person", "rated_by"),
        Index("ix_run_feedback_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[str] = mapped_column(String(255), nullable=False)
    agent_config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_config.id", ondelete="CASCADE"), nullable=False
    )
    # vazio depois da retenção ou da exclusão do titular: a nota segue contando
    rated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # avaliação de quem teve a conversa; a da equipe não entra na satisfação
    own: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # good | bad; vazio é reação retirada, guardada para o evento atrasado não a trazer de volta
    rating: Mapped[str | None] = mapped_column(String(8), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(24), nullable=True)
    # já mascarado: dado pessoal e credencial saem antes de gravar
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    # panel | integration | channel | share (visitante do link de teste)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    # hora do evento na origem: decide entre reações que chegam fora de ordem
    event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
