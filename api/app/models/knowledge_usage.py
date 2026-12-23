import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base


class KnowledgeGap(Base):
    """Pergunta que a base não soube responder (ADR-0054), já sem dado pessoal.

    Uma linha por pessoa, conversa e grupo de perguntas parecidas: dá para dizer em
    quantas conversas a dúvida apareceu, e a exclusão do titular tira só as dele.
    """

    __tablename__ = "knowledge_gap"
    __table_args__ = (
        Index(
            "uq_knowledge_gap_group_person",
            "base_id",
            "group_key",
            "user_id",
            "session_id",
            unique=True,
        ),
        # lista do período e corte das mais antigas
        Index("ix_knowledge_gap_base_seen", "base_id", "last_seen_at"),
        Index("ix_knowledge_gap_user", "user_id"),
        Index("ix_knowledge_gap_last_seen", "last_seen_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    base_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("knowledge_base.id", ondelete="CASCADE"), nullable=False
    )
    agent_config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_config.id", ondelete="CASCADE"), nullable=False
    )
    # hash dos termos da pergunta: a mesma dúvida escrita em outra ordem cai no mesmo grupo
    group_key: Mapped[str] = mapped_column(String(64), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    session_id: Mapped[str] = mapped_column(String(255), nullable=False)
    times: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RunSource(Base):
    """Versão do documento que embasou uma resposta (ADR-0054).

    Sem chave estrangeira para a base nem para o documento: o registro diz o que foi usado
    mesmo depois de o documento mudar ou sair.
    """

    __tablename__ = "run_source"
    __table_args__ = (
        Index("uq_run_source", "run_id", "content_id", "content_hash", unique=True),
        # bases consultadas no período, na página de resultados
        Index("ix_run_source_created_at", "created_at"),
        Index("ix_run_source_config", "agent_config_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[str] = mapped_column(String(255), nullable=False)
    agent_config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_config.id", ondelete="CASCADE"), nullable=False
    )
    base_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    base_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    content_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
