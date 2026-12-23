import csv
import io
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select

from app.analytics_range import MAX_SERIES_DAYS as MAX_SERIES_DAYS
from app.analytics_range import AnalyticsRange, analytics_range, parse_period
from app.authz import Scope, require_scopes, sees_everyone
from app.db import SessionDep
from app.models.config import AgentConfig
from app.models.run import AgentRun
from app.repositories.analytics_costs import (
    BillingOrigin,
    CostFilters,
    CostSource,
    ResourceKind,
    cost_rows,
)
from app.repositories.embedding_usage import EmbeddingUsageRepository
from app.repositories.run import AgentRunSummary, DailyRunStats, RunRepository
from app.repositories.usage import AgentUsageSummary, DailyUsage, UsageRepository

router = APIRouter(
    prefix="/api/v1/metrics",
    tags=["metrics"],
    dependencies=[Depends(require_scopes(Scope.METRICS_READ))],
)


RangeDep = Annotated[AnalyticsRange, Depends(analytics_range)]


class CostCoverage(BaseModel):
    cost_events: int = 0
    unpriced_events: int = 0


class GlobalMetricsSummary(CostCoverage):
    total_runs: int
    error_rate: float
    # barrados por guardrail (ADR-0013), fora da taxa de erro
    blocked_runs: int = 0
    blocked_by: dict[str, int] = {}
    # o que as regras em observação teriam barrado (ADR-0063), fora dos bloqueios
    observed_runs: int = 0
    observed_by: dict[str, int] = {}
    p50_ms: float | None
    p95_ms: float | None
    total_tokens: int
    total_cost: float | None
    # embeddings de bases de conhecimento: ingestão e buscas (ADR-0012), fora do total_cost
    embedding_tokens: int = 0
    embedding_cost: float | None = None
    # suítes de teste (ADR-0015): casos e juiz, fora do total_cost
    eval_tokens: int = 0
    eval_cost: float | None = None
    period_days: int
    start: date
    end: date
    latency_samples: int = 0
    embedding_coverage: CostCoverage = CostCoverage()
    eval_coverage: CostCoverage = CostCoverage()


class AgentBreakdownItem(CostCoverage):
    agent_config_id: UUID
    agent_name: str
    kind: str = "agent"
    step_count: int = 0
    total_runs: int
    error_rate: float
    blocked_runs: int = 0
    total_tokens: int
    total_cost: float | None


class DailyMetricsPoint(CostCoverage):
    date: date
    total_runs: int
    error_count: int
    success_count: int = 0
    blocked_count: int = 0
    p50_ms: float | None
    p95_ms: float | None
    total_tokens: int
    total_cost: float | None


def build_series(
    first: date,
    last: date,
    runs: list[DailyRunStats],
    usage: list[DailyUsage],
) -> list[DailyMetricsPoint]:
    """Um ponto por dia de first a last; dia sem dado vem zerado (latência e custo nulos)."""
    runs_by_day = {day_runs.day: day_runs for day_runs in runs}
    usage_by_day = {day_usage.day: day_usage for day_usage in usage}
    points = []
    day = first
    while day <= last:
        day_runs = runs_by_day.get(day)
        day_usage = usage_by_day.get(day)
        points.append(
            DailyMetricsPoint(
                date=day,
                total_runs=day_runs.total_runs if day_runs else 0,
                error_count=day_runs.error_count if day_runs else 0,
                success_count=day_runs.success_count if day_runs else 0,
                cost_events=day_usage.cost_events if day_usage else 0,
                unpriced_events=day_usage.unpriced_events if day_usage else 0,
                blocked_count=day_runs.blocked_count if day_runs else 0,
                p50_ms=day_runs.p50_ms if day_runs else None,
                p95_ms=day_runs.p95_ms if day_runs else None,
                total_tokens=day_usage.total_tokens if day_usage else 0,
                total_cost=day_usage.total_cost if day_usage else None,
            )
        )
        day += timedelta(days=1)
    return points


_parse_period = parse_period


@router.get("/summary", response_model=GlobalMetricsSummary)
def get_summary(
    session: SessionDep, window: RangeDep, agent_id: UUID | None = None
) -> GlobalMetricsSummary:
    return summarize(session, window, agent_id=agent_id)


def _is_workflow(session: SessionDep, agent_id: UUID | None) -> bool:
    if agent_id is None:
        return False
    kind = session.scalar(select(AgentConfig.kind).where(AgentConfig.id == agent_id))
    return kind == "workflow"


def summarize(
    session: SessionDep,
    window: AnalyticsRange,
    cutoff: datetime | None = None,
    *,
    agent_id: UUID | None = None,
) -> GlobalMetricsSummary:
    since, until, days = window.since, cutoff or window.until, window.days
    runs = RunRepository(session)
    metrics = runs.metrics_global(since=since, until=until, period_days=days, config_id=agent_id)
    usage_repo = UsageRepository(session)
    include_steps = _is_workflow(session, agent_id)
    usage = usage_repo.usage_summary(
        since=since,
        until=until,
        period_days=days,
        agent_config_id=agent_id,
        include_workflow_steps=include_steps,
    )
    embeddings = EmbeddingUsageRepository(session).summary(
        since=since, until=until, agent_config_id=agent_id
    )
    evals = usage_repo.eval_summary(
        since=since, until=until, agent_config_id=agent_id, include_workflow_steps=include_steps
    )
    observed_runs, observed_by = runs.observed_by_rule(
        since=since, until=until, config_id=agent_id, top_level=agent_id is None
    )
    return GlobalMetricsSummary(
        observed_runs=observed_runs,
        observed_by=observed_by,
        total_runs=metrics.total_runs,
        error_rate=metrics.error_rate,
        blocked_runs=metrics.blocked_runs,
        blocked_by=runs.blocked_by_rule(
            since=since, until=until, config_id=agent_id, top_level=agent_id is None
        ),
        p50_ms=metrics.p50_ms,
        p95_ms=metrics.p95_ms,
        latency_samples=metrics.latency_samples,
        total_tokens=usage.total_tokens,
        total_cost=usage.total_cost,
        cost_events=usage.cost_events,
        unpriced_events=usage.unpriced_events,
        embedding_tokens=embeddings.tokens,
        embedding_cost=embeddings.cost,
        embedding_coverage=CostCoverage(
            cost_events=embeddings.cost_events, unpriced_events=embeddings.unpriced_events
        ),
        eval_tokens=evals.total_tokens,
        eval_cost=evals.total_cost,
        eval_coverage=CostCoverage(
            cost_events=evals.cost_events, unpriced_events=evals.unpriced_events
        ),
        start=window.start,
        end=window.end,
        period_days=days,
    )


@router.get("/by-agent", response_model=list[AgentBreakdownItem])
def get_by_agent(
    session: SessionDep, window: RangeDep, agent_id: UUID | None = None
) -> list[AgentBreakdownItem]:
    """Execuções principais, etapas e custo de modelos por recurso."""
    since, until = window.since, window.until
    runs = {
        row.agent_config_id: row
        for row in RunRepository(session).runs_by_agent(
            since=since, until=until, config_id=agent_id
        )
    }
    usage_repo = UsageRepository(session)
    if agent_id is None:
        usages = {
            row.agent_config_id: row for row in usage_repo.usage_by_agent(since=since, until=until)
        }
    else:
        scoped_usage = usage_repo.usage_summary(
            since=since,
            until=until,
            agent_config_id=agent_id,
            include_workflow_steps=_is_workflow(session, agent_id),
        )
        usages = {}
        if scoped_usage.cost_events:
            usages[agent_id] = AgentUsageSummary(
                agent_config_id=agent_id,
                total_tokens=scoped_usage.total_tokens,
                total_cost=scoped_usage.total_cost,
                cost_events=scoped_usage.cost_events,
                unpriced_events=scoped_usage.unpriced_events,
            )
    all_ids = runs.keys() | usages.keys()
    configs = {
        item.id: item
        for item in session.execute(
            select(AgentConfig.id, AgentConfig.name, AgentConfig.kind).where(
                AgentConfig.id.in_(all_ids)
            )
        )
    }

    items = []
    include_steps = agent_id is not None
    for resource_id in all_ids:
        run = runs.get(resource_id, AgentRunSummary(resource_id, 0, 0))
        usage = usages.get(resource_id, AgentUsageSummary(resource_id, 0, None))
        config = configs.get(resource_id)
        total = run.total_runs + (run.step_count if include_steps else 0)
        errors = run.error_count + (run.step_error_count if include_steps else 0)
        items.append(
            AgentBreakdownItem(
                agent_config_id=resource_id,
                agent_name=config.name if config else str(resource_id)[:8],
                kind=config.kind if config else "agent",
                step_count=run.step_count,
                total_runs=run.total_runs,
                error_rate=errors / total if total else 0.0,
                blocked_runs=run.blocked_count + (run.step_blocked_count if include_steps else 0),
                total_tokens=usage.total_tokens,
                total_cost=usage.total_cost,
                cost_events=usage.cost_events,
                unpriced_events=usage.unpriced_events,
            )
        )
    return sorted(
        items, key=lambda item: (-item.total_runs, item.agent_name, str(item.agent_config_id))
    )


@router.get("/timeseries", response_model=list[DailyMetricsPoint])
def get_timeseries(
    session: SessionDep,
    window: RangeDep,
    agent_id: UUID | None = Query(default=None),  # noqa: B008
) -> list[DailyMetricsPoint]:
    runs = RunRepository(session).daily(
        since=window.since, until=window.until, config_id=agent_id, top_level=agent_id is None
    )
    usage = UsageRepository(session).daily(
        since=window.since,
        until=window.until,
        agent_config_id=agent_id,
        include_workflow_steps=_is_workflow(session, agent_id),
    )
    return build_series(window.start, window.end, runs, usage)


class ReconciliationRow(CostCoverage):
    provider: str
    day: date
    reported_usd: float
    estimated_usd: float | None
    diff_usd: float | None
    diff_percent: float | None
    closed: bool
    fetched_at: datetime


class Reconciliation(BaseModel):
    providers: list[str]
    alert_percent: float
    rows: list[ReconciliationRow]


@router.get("/reconciliation", response_model=Reconciliation)
def get_reconciliation(
    session: SessionDep, window: RangeDep, days: int | None = Query(default=None, ge=1, le=90)
) -> Reconciliation:
    from app import reconciliation

    today = datetime.now(UTC).date()
    rows = (
        reconciliation.report(session, days, today)
        if days is not None
        else reconciliation.report_range(session, window.start, window.until.date(), today)
    )
    return Reconciliation(
        providers=sorted(reconciliation.configured()),
        alert_percent=reconciliation.alert_percent(),
        rows=[ReconciliationRow(**row) for row in rows],
    )


class PeriodComparison(BaseModel):
    current: GlobalMetricsSummary
    previous: GlobalMetricsSummary
    partial_day: bool


@router.get("/comparison", response_model=PeriodComparison)
def compare_periods(
    session: SessionDep, window: RangeDep, agent_id: UUID | None = None
) -> PeriodComparison:
    """Compara janelas adjacentes de mesma duração, com o mesmo corte intradiário."""
    previous = window.previous()
    now = datetime.now(UTC)
    partial = window.end == now.date()
    return PeriodComparison(
        current=summarize(session, window, now if partial else None, agent_id=agent_id),
        previous=summarize(
            session,
            previous,
            now - timedelta(days=window.days) if partial else None,
            agent_id=agent_id,
        ),
        partial_day=partial,
    )


class DayRun(BaseModel):
    id: UUID
    config_id: UUID
    name: str
    kind: str
    created_at: datetime


class DayRuns(BaseModel):
    items: list[DayRun]
    total: int


@router.get(
    "/day-runs",
    response_model=DayRuns,
    dependencies=[Depends(require_scopes(Scope.CONFIGS_READ))],
)
def day_runs(
    session: SessionDep,
    request: Request,
    day: date,
    page: int = Query(default=1, ge=1, le=1000000),
    agent_id: UUID | None = None,
) -> DayRuns:
    """Falhas de execução da data. Fora do owner, só aparecem as próprias."""
    window = analytics_range(start=day, end=day)
    match = [
        AgentRun.created_at >= window.since,
        AgentRun.created_at < window.until,
        AgentRun.status == "error",
        AgentRun.eval_run_id.is_(None),
        (
            AgentRun.parent_run_id.is_(None)
            if agent_id is None
            else AgentRun.agent_config_id == agent_id
        ),
    ]
    if not sees_everyone(request):
        match.append(AgentRun.user_id == (getattr(request.state, "user_id", None) or ""))
    query = (
        select(
            AgentRun.id,
            AgentRun.agent_config_id.label("config_id"),
            AgentConfig.name,
            AgentConfig.kind,
            AgentRun.created_at,
        )
        .join(AgentConfig, AgentConfig.id == AgentRun.agent_config_id)
        .where(*match)
        .order_by(AgentRun.created_at.desc(), AgentRun.id)
        .offset((page - 1) * 25)
        .limit(25)
    )
    return DayRuns(
        items=[DayRun.model_validate(row) for row in session.execute(query).mappings()],
        total=session.scalar(select(func.count()).select_from(AgentRun).where(*match)) or 0,
    )


class AnalyticsCostRow(CostCoverage):
    source: CostSource
    config_id: UUID | None
    name: str | None
    kind: ResourceKind | None
    model: str
    version: int | None
    billing_origin: BillingOrigin
    tokens: int | None
    total_cost: float | None


def cost_filters(
    source: CostSource | None = None,
    kind: ResourceKind | None = None,
    name: Annotated[str | None, Query(max_length=120)] = None,
    model: Annotated[str | None, Query(max_length=120)] = None,
    version: Annotated[int | None, Query(ge=1, le=2147483647)] = None,
    agent_id: UUID | None = None,
    billing_origin: BillingOrigin | None = None,
) -> CostFilters:
    return CostFilters(source, kind, name, model, version, agent_id, billing_origin)


CostFiltersDep = Annotated[CostFilters, Depends(cost_filters)]


@router.get("/costs", response_model=list[AnalyticsCostRow])
def analytics_costs(
    session: SessionDep, window: RangeDep, filters: CostFiltersDep
) -> list[AnalyticsCostRow]:
    """Consumo e cobertura de preço por origem, recurso, modelo e versão."""
    return [AnalyticsCostRow.model_validate(row) for row in cost_rows(session, window, filters)]


@router.get("/costs/export", response_class=Response)
def export_costs(session: SessionDep, window: RangeDep, filters: CostFiltersDep) -> Response:
    """Exporta os filtros de custo da tela, sem identidade de usuários."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(
        [
            "inicio_utc",
            "fim_utc",
            "origem",
            "tipo",
            "recurso",
            "modelo",
            "versao",
            "tokens",
            "custo_conhecido_usd",
            "eventos",
            "eventos_sem_preco",
            "origem_do_custo",
        ]
    )

    def safe_cell(value: str | None) -> str:
        text = value or ""
        return "'" + text if text.lstrip()[:1] in ("=", "+", "-", "@") else text

    for row in cost_rows(session, window, filters):
        writer.writerow(
            [
                window.start,
                window.end,
                row.source,
                row.kind,
                safe_cell(row.name),
                safe_cell(row.model),
                row.version,
                row.tokens,
                row.total_cost,
                row.cost_events,
                row.unpriced_events,
                row.billing_origin,
            ]
        )
    filename = f"analytics-{window.start}-{window.end}.csv"
    return Response(
        "\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
