"""Série diária do analytics contra Postgres real (agregação por dia em UTC)."""

import os
import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime, timedelta

import pytest
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.repositories.config import ConfigRepository
from app.repositories.run import DailyRunStats, RunRepository
from app.repositories.usage import DailyUsage, UsageRepository
from app.routers.metrics import build_series
from app.schemas.config import ConfigPayload
from app.services.config import ConfigService
from app.settings import get_settings


@pytest.fixture(scope="module")
def db_url() -> Generator[str]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        os.environ["DATABASE_URL"] = url
        os.environ.setdefault("JWT_PRIVATE_KEY", "pk")
        os.environ.setdefault("JWT_PUBLIC_KEY", "pub")
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        yield url
        os.environ.pop("DATABASE_URL", None)
        get_settings.cache_clear()


@pytest.fixture
def session(db_url: str) -> Generator[Session]:
    engine = create_engine(db_url)
    with engine.connect() as conn:
        transaction = conn.begin()
        with Session(bind=conn) as sess:
            yield sess
        transaction.rollback()
    engine.dispose()


def _agent(session: Session, name: str) -> uuid.UUID:
    svc = ConfigService(ConfigRepository(session))
    config = svc.create_config(name, description="")
    svc.save_draft(config.id, ConfigPayload(model_id="gpt-4o"), "tester")
    svc.publish(config.id, "tester")
    return config.id


def _run(
    session: Session, agent: uuid.UUID, at: datetime, status: str = "success", ms: int = 100
) -> None:
    run = RunRepository(session).record(
        agent_config_id=agent, user_id="u", status=status, duration_ms=ms
    )
    run.created_at = at
    session.flush()


def _usage(session: Session, agent: uuid.UUID, at: datetime, tokens: int, cost: float) -> None:
    event = UsageRepository(session).record_event(
        agent_config_id=agent,
        user_id="u",
        model_id="gpt-4o",
        input_tokens=tokens,
        output_tokens=0,
        total_tokens=tokens,
        cost=cost,
    )
    event.created_at = at
    session.flush()


def test_daily_agrupa_por_dia_e_filtra_agente(session: Session) -> None:
    a = _agent(session, "serie-a")
    b = _agent(session, "serie-b")
    d1 = datetime(2026, 3, 10, 23, 30, tzinfo=UTC)
    d2 = datetime(2026, 3, 12, 0, 15, tzinfo=UTC)
    _run(session, a, d1, ms=100)
    _run(session, a, d1 + timedelta(minutes=10), status="error", ms=300)
    _run(session, a, d2, ms=200)
    _run(session, b, d2, ms=900)
    _usage(session, a, d1, 100, 0.01)
    _usage(session, a, d2, 50, 0.02)
    _usage(session, b, d2, 1000, 1.0)
    since = datetime(2026, 3, 10, tzinfo=UTC)
    until = datetime(2026, 3, 12, 23, 59, 59, tzinfo=UTC)

    runs = RunRepository(session).daily(since=since, until=until, config_id=a)
    assert [(r.day, r.total_runs, r.error_count) for r in runs] == [
        (date(2026, 3, 10), 2, 1),
        (date(2026, 3, 12), 1, 0),
    ]
    assert runs[0].p50_ms == pytest.approx(200)

    usage = UsageRepository(session).daily(since=since, until=until, agent_config_id=a)
    assert [(u.day, u.total_tokens) for u in usage] == [
        (date(2026, 3, 10), 100),
        (date(2026, 3, 12), 50),
    ]

    todos = RunRepository(session).daily(since=since, until=until)
    assert [r.total_runs for r in todos] == [2, 2]


def test_build_series_preenche_dias_vazios() -> None:
    first, last = date(2026, 3, 10), date(2026, 3, 12)
    runs = [DailyRunStats(date(2026, 3, 11), 4, 1, 120.0, 900.0)]
    usage = [DailyUsage(date(2026, 3, 12), 300, 0.5)]

    series = build_series(first, last, runs, usage)

    assert [p.date for p in series] == [date(2026, 3, 10), date(2026, 3, 11), date(2026, 3, 12)]
    assert series[0].total_runs == 0 and series[0].p50_ms is None and series[0].total_cost is None
    assert series[1].total_runs == 4 and series[1].error_count == 1 and series[1].p95_ms == 900.0
    assert series[2].total_tokens == 300 and series[2].total_cost == 0.5


def test_periodo_das_metricas_tem_teto() -> None:
    """Fase 44: `99999d` varria a tabela inteira, e um número enorme estourava a data."""
    from app.routers.metrics import MAX_SERIES_DAYS, _parse_period

    assert _parse_period("30d") == 30
    assert _parse_period("99999d") == MAX_SERIES_DAYS
    assert _parse_period("9" * 40 + "d") == MAX_SERIES_DAYS
    assert _parse_period("0d") == 1


def test_janela_inclusiva_e_estados_reais(session: Session) -> None:
    from app.analytics_range import AnalyticsRange
    from app.routers.metrics import get_by_agent, get_summary, get_timeseries

    agent = _agent(session, "semantica-analytics")
    day = date(2026, 3, 12)
    window = AnalyticsRange(day, day)
    last_moment = window.until - timedelta(microseconds=1)
    for state in ("success", "error", "blocked", "paused", "cancelled"):
        _run(session, agent, last_moment, state)
    _run(session, agent, window.until)
    child = RunRepository(session).record(
        agent_config_id=agent, user_id="u", status="success", parent_run_id="fluxo"
    )
    child.created_at = last_moment
    _usage(session, agent, last_moment, 100, 0.01)
    unknown = UsageRepository(session).record_event(
        agent_config_id=agent,
        user_id="u",
        model_id="sem-tabela",
        input_tokens=200,
        output_tokens=0,
        total_tokens=200,
        cost=None,
    )
    unknown.created_at = last_moment
    session.flush()

    summary = get_summary(session, window)
    assert summary.total_runs == 5 and summary.error_rate == pytest.approx(0.2)
    assert summary.total_tokens == 300
    assert (summary.cost_events, summary.unpriced_events) == (2, 1)
    assert summary.total_cost == pytest.approx(0.01)
    (point,) = get_timeseries(session, window, agent_id=None)
    assert (point.total_runs, point.success_count, point.error_count, point.blocked_count) == (
        5,
        1,
        1,
        1,
    )
    assert (point.cost_events, point.unpriced_events) == (2, 1)
    (resource,) = get_by_agent(session, window)
    assert (resource.total_runs, resource.step_count) == (5, 1)


def test_datas_e_comparacao_têm_janelas_equivalentes(session: Session) -> None:
    from fastapi import HTTPException

    from app.analytics_range import analytics_range
    from app.routers.metrics import compare_periods, get_timeseries

    assert len(get_timeseries(session, analytics_range("7d"), agent_id=None)) == 7
    for start, end in (
        (date(2026, 3, 12), date(2026, 3, 11)),
        (None, date(2026, 3, 11)),
        (date(2024, 1, 1), date(2025, 1, 1)),
    ):
        with pytest.raises(HTTPException) as exc:
            analytics_range(start=start, end=end)
        assert exc.value.status_code == 422
    window = analytics_range(start=date(2024, 1, 1), end=date(2024, 12, 31))
    assert len(get_timeseries(session, window, agent_id=None)) == 366
    comparison = compare_periods(session, window)
    assert comparison.current.period_days == comparison.previous.period_days == 366
    assert comparison.previous.end == date(2023, 12, 31)
    assert comparison.partial_day is False


def test_analytics_filtra_versao_sem_duplicar_e_exporta_cobertura(session: Session) -> None:
    from app.analytics_range import AnalyticsRange
    from app.models.config import AgentConfig, AgentConfigVersion
    from app.repositories.analytics_costs import CostFilters
    from app.routers.metrics import analytics_costs, export_costs

    agent = _agent(session, "=recurso-auditoria")
    config = session.get(AgentConfig, agent)
    assert config is not None and config.current_version_id is not None
    version = session.get(AgentConfigVersion, config.current_version_id)
    assert version is not None
    at = datetime(2026, 3, 12, 14, tzinfo=UTC)
    for _ in range(2):
        run = RunRepository(session).record(
            agent_config_id=agent,
            user_id="u",
            status="success",
            run_id="repetido",
            version_id=version.id,
        )
        run.created_at = at
    event = UsageRepository(session).record_event(
        agent_config_id=agent,
        user_id="identidade-fora-do-csv",
        run_id="repetido",
        model_id="gpt-4o",
        input_tokens=30,
        output_tokens=0,
        total_tokens=30,
        cost=None,
    )
    event.created_at = at
    session.flush()
    window = AnalyticsRange(at.date(), at.date())
    filters = CostFilters(source="runs", kind="agent", model="GPT", version=version.version_number)
    (row,) = analytics_costs(session, window, filters)
    assert row.version == version.version_number
    assert (row.tokens, row.cost_events, row.unpriced_events, row.total_cost) == (30, 1, 1, None)
    response = export_costs(session, window, filters)
    output = bytes(response.body).decode("utf-8-sig")
    assert "eventos_sem_preco" in output and "'=recurso-auditoria" in output
    assert "identidade-fora-do-csv" not in output


def test_custo_de_workflow_agrupa_as_etapas_por_versao_do_pai(session: Session) -> None:
    from app.analytics_range import AnalyticsRange
    from app.models.config import AgentConfig, AgentConfigVersion
    from app.repositories.analytics_costs import CostFilters
    from app.routers.metrics import analytics_costs

    agent = _agent(session, "executor")
    workflow_id = _agent(session, "fluxo")
    workflow = session.get(AgentConfig, workflow_id)
    assert workflow is not None and workflow.current_version_id is not None
    workflow.kind = "workflow"
    version = session.get(AgentConfigVersion, workflow.current_version_id)
    assert version is not None
    at = datetime(2026, 3, 12, 14, tzinfo=UTC)
    repo = RunRepository(session)
    parent = repo.record(
        agent_config_id=workflow_id,
        user_id="u",
        status="success",
        run_id="workflow-raiz",
        version_id=version.id,
    )
    parent.created_at = at
    child = repo.record(
        agent_config_id=agent,
        user_id="u",
        status="success",
        run_id="etapa",
        parent_run_id="workflow-raiz",
    )
    child.created_at = at
    event = UsageRepository(session).record_event(
        agent_config_id=agent,
        user_id="u",
        run_id="etapa",
        model_id="gpt-4o",
        input_tokens=100,
        output_tokens=0,
        total_tokens=100,
        cost=0.01,
    )
    event.created_at = at
    session.flush()
    window = AnalyticsRange(at.date(), at.date())
    (row,) = analytics_costs(
        session, window, CostFilters(kind="workflow", version=version.version_number)
    )
    assert (row.config_id, row.version, row.cost_events) == (workflow_id, version.version_number, 1)
    (direct,) = analytics_costs(session, window, CostFilters())
    assert direct.config_id == agent and direct.cost_events == 1


def test_filtro_de_recurso_alinha_resumo_serie_e_comparacao(session: Session) -> None:
    import csv
    import io

    from app.analytics_range import AnalyticsRange
    from app.models.config import AgentConfig
    from app.models.embedding_usage import EmbeddingUsage
    from app.repositories.analytics_costs import CostFilters
    from app.routers.metrics import (
        analytics_costs,
        compare_periods,
        export_costs,
        get_by_agent,
        get_summary,
        get_timeseries,
    )

    agent = _agent(session, "agente-analytics")
    team = _agent(session, "time-analytics")
    workflow = _agent(session, "workflow-analytics")
    for config_id, kind in ((team, "team"), (workflow, "workflow")):
        config = session.get(AgentConfig, config_id)
        assert config is not None
        config.kind = kind
    day = date(2026, 3, 12)
    at = datetime(2026, 3, 12, 15, tzinfo=UTC)
    runs = RunRepository(session)
    usage = UsageRepository(session)
    for config_id, run_id, parent, tokens, cost in (
        (workflow, "raiz", None, 0, None),
        (agent, "etapa", "raiz", 100, 0.01),
        (agent, "independente", None, 30, None),
        (team, "time", None, 300, 0.03),
    ):
        run = runs.record(
            agent_config_id=config_id,
            user_id="fixture",
            status="error" if parent else "success",
            run_id=run_id,
            parent_run_id=parent,
        )
        run.created_at = at
        if tokens:
            event = usage.record_event(
                agent_config_id=config_id,
                user_id="fixture",
                run_id=run_id,
                model_id="gpt-4o",
                input_tokens=tokens,
                output_tokens=0,
                total_tokens=tokens,
                cost=cost,
            )
            event.created_at = at
    _run(session, team, at - timedelta(days=1))
    _usage(session, team, at - timedelta(days=1), 50, 0.005)
    for config_id, tokens in ((agent, 10), (team, 20)):
        session.add(
            EmbeddingUsage(
                agent_config_id=config_id,
                kind="search",
                model="fixture-embedding",
                period="202603",
                tokens=tokens,
                cost=0.001,
                created_at=at,
            )
        )
    session.flush()

    window = AnalyticsRange(day, day)
    for config_id, run_count, tokens, unpriced, embedding_tokens in (
        (agent, 2, 130, 1, 10),
        (team, 1, 300, 0, 20),
        (workflow, 1, 100, 0, 0),
    ):
        summary = get_summary(session, window, agent_id=config_id)
        (point,) = get_timeseries(session, window, agent_id=config_id)
        comparison = compare_periods(session, window, agent_id=config_id)
        assert summary.total_runs == point.total_runs == comparison.current.total_runs == run_count
        assert (
            summary.total_tokens == point.total_tokens == comparison.current.total_tokens == tokens
        )
        assert summary.unpriced_events == point.unpriced_events == unpriced
        assert summary.embedding_tokens == embedding_tokens
        assert comparison.previous.total_runs == (1 if config_id == team else 0)
        assert comparison.previous.total_tokens == (50 if config_id == team else 0)

        (breakdown,) = get_by_agent(session, window, agent_id=config_id)
        assert breakdown.agent_config_id == config_id and breakdown.total_tokens == tokens
        assert breakdown.unpriced_events == unpriced
        assert breakdown.total_runs + breakdown.step_count == run_count
        assert breakdown.error_rate == summary.error_rate == (0.5 if config_id == agent else 0.0)
        assert point.error_count == (1 if config_id == agent else 0)
        assert breakdown.blocked_runs == summary.blocked_runs

        filters = CostFilters(source="runs", model="gpt", agent_id=config_id)
        (cost,) = analytics_costs(session, window, filters)
        assert cost.config_id == config_id and cost.tokens == tokens
        assert cost.unpriced_events == unpriced

        csv_body = bytes(export_costs(session, window, filters).body).decode("utf-8-sig")
        (row,) = csv.DictReader(io.StringIO(csv_body), delimiter=";")
        assert row["recurso"] == breakdown.agent_name
        assert int(row["tokens"]) == cost.tokens
        assert int(row["eventos_sem_preco"]) == cost.unpriced_events

    aggregate = get_summary(session, window)
    assert aggregate.total_runs == 3
    assert aggregate.total_tokens == 430


def test_costs_split_billing_origins_without_duplication(session: Session) -> None:
    import csv
    import io

    from app.analytics_range import AnalyticsRange
    from app.billing_source import BillingCosts
    from app.repositories.analytics_costs import BillingOrigin, CostFilters
    from app.routers.metrics import analytics_costs, export_costs

    agent = _agent(session, "custos por origem")
    at = datetime(2026, 3, 12, 12, tzinfo=UTC)
    window = AnalyticsRange(at.date(), at.date())
    fixtures: list[tuple[float, BillingCosts | None]] = [
        (1.25, {"openai": [1.25]}),
        (4.5, {"azure_openai": [4.5]}),
        (7.75, {"external_openai": [7], "external_anthropic": [0.75]}),
        (0.5, None),
        (3.25, {"openai": [1.25, None], "azure_openai": [2]}),
        (9, {"openai": [1], "azure_openai": [3]}),
    ]
    for cost, allocation in fixtures:
        event = UsageRepository(session).record_event(
            agent_config_id=agent,
            user_id="fixture",
            model_id="gpt-4o",
            input_tokens=99,
            output_tokens=0,
            total_tokens=99,
            cost=cost,
            billing_costs=allocation,
        )
        event.created_at = at
    session.flush()

    rows = analytics_costs(session, window, CostFilters(agent_id=agent))
    assert len(rows) == 4
    assert sum(row.total_cost or 0 for row in rows) == sum(cost for cost, _ in fixtures)
    expected: list[tuple[BillingOrigin, float, int | None, int, int]] = [
        ("openai", 2.5, None, 2, 1),
        ("azure_openai", 6.5, None, 2, 0),
        ("external", 7.75, 99, 1, 0),
        ("unknown", 9.5, 198, 2, 0),
    ]
    for origin, cost, tokens, events, unpriced in expected:
        filters = CostFilters(agent_id=agent, billing_origin=origin)
        (row,) = analytics_costs(session, window, filters)
        assert row.model == "gpt-4o" and row.billing_origin == origin
        assert (row.total_cost, row.tokens, row.cost_events, row.unpriced_events) == (
            cost,
            tokens,
            events,
            unpriced,
        )

        content = bytes(export_costs(session, window, filters).body).decode("utf-8-sig")
        (exported,) = csv.DictReader(io.StringIO(content), delimiter=";")
        assert exported["origem_do_custo"] == origin
        assert exported["tokens"] == ("" if tokens is None else str(tokens))
        assert int(exported["eventos_sem_preco"]) == unpriced
