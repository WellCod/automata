from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, Date, cast, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.billing_source import BillingCosts
from app.models.run import AgentRun
from app.models.usage import UsageEvent


@dataclass
class UsageSummary:
    """Tokens e custo somados no período; custo None quando nenhum evento informou."""

    total_tokens: int
    total_cost: float | None
    cost_events: int = 0
    unpriced_events: int = 0


@dataclass
class AgentUsageSummary:
    agent_config_id: UUID
    total_tokens: int
    total_cost: float | None
    cost_events: int = 0
    unpriced_events: int = 0


@dataclass
class DailyUsage:
    day: date
    total_tokens: int
    total_cost: float | None
    cost_events: int = 0
    unpriced_events: int = 0


@dataclass
class UsageRollup:
    """Consumo de um config num mês (`period` no formato AAAAMM)."""

    agent_config_id: UUID
    period: str
    run_count: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost: float | None


def _resource_usage(config_id: UUID, include_workflow_steps: bool) -> ColumnElement[bool]:
    direct = UsageEvent.agent_config_id == config_id
    if not include_workflow_steps:
        return direct
    parent = aliased(AgentRun)
    step = (
        select(1)
        .select_from(AgentRun)
        .join(parent, parent.run_id == AgentRun.parent_run_id)
        .where(
            parent.agent_config_id == config_id,
            AgentRun.run_id == UsageEvent.run_id,
            AgentRun.agent_config_id == UsageEvent.agent_config_id,
        )
        .correlate(UsageEvent)
        .exists()
    )
    return or_(direct, step)


class UsageRepository:
    """Eventos de consumo de modelo; as somas das conversas deixam de fora os da suíte."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record_event(
        self,
        *,
        agent_config_id: UUID,
        user_id: str,
        model_id: str,
        input_tokens: int,
        output_tokens: int,
        total_tokens: int,
        run_id: str | None = None,
        cost: float | None = None,
        period: str | None = None,
        eval_run_id: UUID | None = None,
        billing_costs: BillingCosts | None = None,
        person_key: str | None = None,
        workflow_config_id: UUID | None = None,
        share_link_id: UUID | None = None,
        channel_id: UUID | None = None,
    ) -> UsageEvent:
        """Grava o consumo de uma chamada; sem `period`, o mês corrente em UTC."""
        if period is None:
            period = datetime.now(UTC).strftime("%Y%m")
        event = UsageEvent(
            agent_config_id=agent_config_id,
            user_id=user_id,
            run_id=run_id,
            model_id=model_id,
            period=period,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            cost=cost,
            eval_run_id=eval_run_id,
            billing_costs=billing_costs,
            person_key=person_key,
            workflow_config_id=workflow_config_id,
            share_link_id=share_link_id,
            channel_id=channel_id,
        )
        self._session.add(event)
        self._session.flush()
        return event

    def usage_summary(
        self,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
        period_days: int = 30,
        agent_config_id: UUID | None = None,
        include_workflow_steps: bool = False,
    ) -> UsageSummary:
        """Consumo das conversas da instância; sem `since`, os últimos `period_days` dias."""
        if since is None:
            since = datetime.now(UTC) - timedelta(days=period_days)
        where_clauses = [UsageEvent.created_at >= since, UsageEvent.is_conversation]
        if until is not None:
            where_clauses.append(UsageEvent.created_at < until)
        if agent_config_id is not None:
            where_clauses.append(_resource_usage(agent_config_id, include_workflow_steps))
        row = self._session.execute(
            select(
                func.sum(UsageEvent.total_tokens).label("tokens"),
                func.sum(UsageEvent.cost).label("cost"),
                func.count().label("events"),
                func.count().filter(UsageEvent.cost.is_(None)).label("unpriced"),
            ).where(*where_clauses)
        ).one()
        # a soma de coluna numeric volta como Decimal; o resumo expõe float
        cost = float(row.cost) if isinstance(row.cost, Decimal) else row.cost
        return UsageSummary(
            total_tokens=int(row.tokens or 0),
            total_cost=cost,
            cost_events=row.events,
            unpriced_events=row.unpriced,
        )

    def eval_summary(
        self,
        *,
        since: datetime,
        until: datetime | None = None,
        agent_config_id: UUID | None = None,
        include_workflow_steps: bool = False,
    ) -> UsageSummary:
        """Consumo das suítes de teste (ADR-0015), fora do total das conversas."""
        where_clauses = [UsageEvent.created_at >= since, ~UsageEvent.is_conversation]
        if until is not None:
            where_clauses.append(UsageEvent.created_at < until)
        if agent_config_id is not None:
            where_clauses.append(_resource_usage(agent_config_id, include_workflow_steps))
        row = self._session.execute(
            select(
                func.sum(UsageEvent.total_tokens).label("tokens"),
                func.sum(UsageEvent.cost).label("cost"),
                func.count().label("events"),
                func.count().filter(UsageEvent.cost.is_(None)).label("unpriced"),
            ).where(*where_clauses)
        ).one()
        cost = float(row.cost) if isinstance(row.cost, Decimal) else row.cost
        return UsageSummary(int(row.tokens or 0), cost, row.events, row.unpriced)

    def usage_by_agent(
        self,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
        period_days: int = 30,
    ) -> list[AgentUsageSummary]:
        """Consumo das conversas por config no período."""
        if since is None:
            since = datetime.now(UTC) - timedelta(days=period_days)
        where_clauses = [UsageEvent.created_at >= since, UsageEvent.is_conversation]
        if until is not None:
            where_clauses.append(UsageEvent.created_at < until)
        rows = self._session.execute(
            select(
                UsageEvent.agent_config_id,
                func.sum(UsageEvent.total_tokens).label("tokens"),
                func.sum(UsageEvent.cost).label("cost"),
                func.count().label("events"),
                func.count().filter(UsageEvent.cost.is_(None)).label("unpriced"),
            )
            .where(*where_clauses)
            .group_by(UsageEvent.agent_config_id)
        ).all()
        return [
            AgentUsageSummary(
                agent_config_id=row.agent_config_id,
                total_tokens=int(row.tokens or 0),
                total_cost=float(row.cost) if isinstance(row.cost, Decimal) else row.cost,
                cost_events=row.events,
                unpriced_events=row.unpriced,
            )
            for row in rows
        ]

    def daily(
        self,
        *,
        since: datetime,
        until: datetime | None = None,
        agent_config_id: UUID | None = None,
        include_workflow_steps: bool = False,
    ) -> list[DailyUsage]:
        """Consumo por dia (UTC), da instância ou de um config; dias sem consumo não aparecem."""
        day = cast(func.timezone("UTC", UsageEvent.created_at), Date).label("day")
        where_clauses = [UsageEvent.created_at >= since, UsageEvent.is_conversation]
        if until is not None:
            where_clauses.append(UsageEvent.created_at < until)
        if agent_config_id is not None:
            where_clauses.append(_resource_usage(agent_config_id, include_workflow_steps))
        rows = self._session.execute(
            select(
                day,
                func.sum(UsageEvent.total_tokens).label("tokens"),
                func.sum(UsageEvent.cost).label("cost"),
                func.count().label("events"),
                func.count().filter(UsageEvent.cost.is_(None)).label("unpriced"),
            )
            .where(*where_clauses)
            .group_by(day)
            .order_by(day)
        ).all()
        return [
            DailyUsage(
                day=row.day,
                total_tokens=int(row.tokens or 0),
                total_cost=float(row.cost) if isinstance(row.cost, Decimal) else row.cost,
                cost_events=row.events,
                unpriced_events=row.unpriced,
            )
            for row in rows
        ]

    def rollup(
        self,
        *,
        period: str,
        agent_config_id: UUID | None = None,
    ) -> list[UsageRollup]:
        """Consumo do mês por config, com suíte incluída.

        `run_count` conta execuções distintas: a mesma execução grava um evento do modelo e
        outros do classificador, do HyDE e do cross-encoder. O juiz da suíte não tem `run_id`,
        então entra nos tokens e no custo, mas não na contagem.
        """
        stmt = select(
            UsageEvent.agent_config_id,
            UsageEvent.period,
            func.count(func.distinct(UsageEvent.run_id)).label("run_count"),
            func.sum(UsageEvent.input_tokens).label("input_tokens"),
            func.sum(UsageEvent.output_tokens).label("output_tokens"),
            func.sum(UsageEvent.total_tokens).label("total_tokens"),
            func.sum(UsageEvent.cost).label("cost"),
        ).where(UsageEvent.period == period)

        if agent_config_id is not None:
            stmt = stmt.where(UsageEvent.agent_config_id == agent_config_id)

        stmt = stmt.group_by(UsageEvent.agent_config_id, UsageEvent.period)

        rows = self._session.execute(stmt).all()
        return [
            UsageRollup(
                agent_config_id=row.agent_config_id,
                period=row.period,
                run_count=row.run_count,
                input_tokens=int(row.input_tokens or 0),
                output_tokens=int(row.output_tokens or 0),
                total_tokens=int(row.total_tokens or 0),
                cost=float(row.cost) if isinstance(row.cost, Decimal) else row.cost,
            )
            for row in rows
        ]
