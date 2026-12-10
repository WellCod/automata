import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.billing_source import BillingCosts
from app.models.config import Base


class UsageEvent(Base):
    """Consumo de uma chamada de modelo: tokens e custo, por config, quem chamou e mês."""

    __tablename__ = "usage_event"
    __table_args__ = (
        # com o custo: a soma do orçamento sai só do índice (Fase 44)
        Index(
            "ix_usage_event_period_config_cost",
            "period",
            "agent_config_id",
            postgresql_include=["cost"],
        ),
        # consumo das etapas filhas do workflow (Fase 44)
        Index("ix_usage_event_run_id", "run_id"),
        Index("ix_usage_event_created_at", "created_at"),
        Index("ix_usage_event_eval_run_id", "eval_run_id"),
        # orçamento por quem chama (ADR-0031)
        Index("ix_usage_event_user_period_cost", "user_id", "period", postgresql_include=["cost"]),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    agent_config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("agent_config.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    run_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    model_id: Mapped[str] = mapped_column(String(255), nullable=False)
    period: Mapped[str] = mapped_column(String(6), nullable=False, index=True)  # YYYYMM
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost: Mapped[float | None] = mapped_column(Numeric(14, 8), nullable=True)
    billing_costs: Mapped[BillingCosts | None] = mapped_column(JSONB(none_as_null=True))
    # run de caso de teste (ADR-0015): custo de teste, separado
    eval_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("eval_run.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
