import uuid
from datetime import datetime

from sqlalchemy import (
    ColumnElement,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    and_,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.hybrid import hybrid_property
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
        # teto por pessoa e orçamento de workflow (ADR-0065)
        Index(
            "ix_usage_event_person_cost",
            "person_key",
            "period",
            postgresql_include=["cost"],
            postgresql_where=text("person_key IS NOT NULL"),
        ),
        Index(
            "ix_usage_event_workflow_cost",
            "workflow_config_id",
            "period",
            postgresql_include=["cost"],
            postgresql_where=text("workflow_config_id IS NOT NULL"),
        ),
        # teto de custo do link de teste (ADR-0059)
        Index(
            "ix_usage_event_share_cost",
            "share_link_id",
            postgresql_include=["cost"],
            postgresql_where=text("share_link_id IS NOT NULL"),
        ),
        # teto mensal do chat do site (ADR-0060)
        Index(
            "ix_usage_event_channel_cost",
            "channel_id",
            "period",
            postgresql_include=["cost"],
            postgresql_where=text("channel_id IS NOT NULL"),
        ),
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
    # hash da integração ou do canal com a pessoa (ADR-0065): soma o teto sem guardar quem é
    person_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # workflow em que a etapa rodou. Sem chave estrangeira: o consumo é do agente e fica
    # mesmo sem o workflow
    workflow_config_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # link de teste que gerou o gasto (ADR-0059); sem chave estrangeira, como no agent_run
    share_link_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # canal em que a pessoa falou (ADR-0060); sem chave estrangeira: o gasto fica sem o canal
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    @hybrid_property
    def is_conversation(self) -> bool:
        """Se o gasto é de conversa real, e não da suíte nem de um link de teste."""
        return self.eval_run_id is None and self.share_link_id is None

    @is_conversation.inplace.expression
    @classmethod
    def _is_conversation_expression(cls) -> ColumnElement[bool]:
        return and_(cls.eval_run_id.is_(None), cls.share_link_id.is_(None))
