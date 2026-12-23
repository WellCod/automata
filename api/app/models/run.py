import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base


class AgentRun(Base):
    """Run registrado pelo tracking: status, pendências, bloqueios e a versão que respondeu.

    Runs da suíte têm `eval_run_id` e ficam fora das métricas e da lista de execuções.
    """

    __tablename__ = "agent_run"
    __table_args__ = (
        Index("ix_agent_run_config_created", "agent_config_id", "created_at"),
        # comparação entre a vigente e o canário (ADR-0040)
        Index("ix_agent_run_version_created", "version_id", "created_at"),
        # só conversas: lista de execuções e métricas por agente (Fase 44)
        Index(
            "ix_agent_run_config_conversation",
            "agent_config_id",
            "created_at",
            postgresql_where=text("eval_run_id IS NULL"),
        ),
        Index("ix_agent_run_created_at", "created_at"),
        Index("ix_agent_run_run_id", "run_id"),
        Index("ix_agent_run_status", "status"),
        Index("ix_agent_run_blocked_by", "blocked_by"),
        # consulta e exclusão por titular (ADR-0032)
        Index("ix_agent_run_user_id", "user_id"),
        Index("ix_agent_run_parent_run_id", "parent_run_id"),
        # conversa inteira por sessão (ADR-0054)
        Index("ix_agent_run_session_created", "session_id", "created_at"),
        # só os runs com regra em observação: a contagem por período não varre a tabela
        Index(
            "ix_agent_run_observed",
            "created_at",
            postgresql_where=text("observed_by IS NOT NULL"),
        ),
        Index("ix_agent_run_eval_run_id", "eval_run_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    agent_config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("agent_config.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # versão que respondeu (ADR-0040); vazia nos runs de antes do canário
    version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_type: Mapped[str | None] = mapped_column(String(64))
    error_request_id: Mapped[str | None] = mapped_column(String(36))
    # ToolExecution.to_dict() das tools aguardando confirmação; só em run pausado
    pending_tools: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    # etapas do workflow esperando revisão humana (ADR-0023); resumo, não o requisito do Agno
    pending_steps: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    # decisões humanas no workflow, com quem decidiu e o antes e depois da edição (ADR-0028)
    review_log: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    # resultados de tool retirados por instrução embutida (ADR-0030)
    screened_tools: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    # o que cada membro consumiu num run de time (ADR-0065); a soma já está no usage_event
    member_usage: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    # run encerrado antes do fim sem ser erro, ex.: run_cost_limit (ADR-0031)
    stop_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # status=blocked: regra de guardrail que barrou (ADR-0013) e o detalhe dela
    # (tipos de dado, termo configurado); nunca o valor que o usuário mandou
    blocked_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # run do workflow em que esta etapa rodou
    parent_run_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # run de caso de teste (ADR-0015): fica fora das métricas de conversa
    eval_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("eval_run.id", ondelete="SET NULL"), nullable=True
    )
    block_detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    # regras em observação que teriam barrado (ADR-0063): o run seguiu. O nome das regras fica
    # separado do detalhe para os números sobreviverem à retenção e à exclusão do titular
    observed_by: Mapped[list[str] | None] = mapped_column(ARRAY(String(32)), nullable=True)
    observed_detail: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    # revisão do bloqueio por quem edita (ADR-0063): correct ou undue
    block_review: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
