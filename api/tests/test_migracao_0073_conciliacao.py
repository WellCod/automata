"""A migração 0073 preserva o histórico e registra a origem do novo consumo."""

import asyncio
import csv
import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from agno.metrics import MessageMetrics
from agno.models.response import ModelResponse
from alembic.config import Config
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app import agno_migrations, reconciliation
from app.agents.models_map import resolve_model
from app.agents.tracking import TrackedAgent
from app.analytics_range import AnalyticsRange
from app.db import get_db, get_engine
from app.models.provider_cost import ProviderCost
from app.models.usage import UsageEvent
from app.routers.metrics import get_summary
from app.routers.usage import export_usage
from app.schemas.config import ConfigPayload
from app.settings import get_settings
from tests.agno_migration_fixture import seed_conversations, snapshot

HISTORICAL_AT = datetime(2024, 11, 3, 15, tzinfo=UTC)
HISTORICAL_DAY = HISTORICAL_AT.date()
TABLES = (
    "agent_config",
    "agent_config_version",
    "agent_run",
    "usage_event",
    "embedding_usage",
    "provider_cost",
)


def _snapshot_public_history(engine: Engine) -> dict[str, list[str]]:
    with engine.connect() as conn:
        return {
            table: list(
                conn.scalars(
                    text(
                        f"SELECT (to_jsonb(record) - 'billing_costs' - 'billing_source')::text "
                        f"FROM {table} AS record ORDER BY 1"
                    )
                )
            )
            for table in TABLES
        }


def _seed_historical_usage(session: Session) -> UUID:
    resource_id = uuid4()
    # O ORM já conhece colunas posteriores à 0072: agente, versão, run e consumo entram pelo
    # schema daquela época.
    session.execute(
        text("""
            INSERT INTO agent_config (id, name, description)
            VALUES (:id, 'Agente fictício da migração', 'Histórico da 0072')
        """),
        {"id": resource_id},
    )
    version_id = uuid4()
    session.execute(
        text("""
            INSERT INTO agent_config_version (
                id, config_id, version_number, name, description, status, payload, author
            )
            VALUES (
                :id, :resource, 1, 'Agente fictício da migração', 'Histórico da 0072',
                'published', CAST(:payload AS jsonb), 'fixture'
            )
        """),
        {
            "id": version_id,
            "resource": resource_id,
            "payload": json.dumps(ConfigPayload(model_id="gpt-4o").model_dump(mode="json")),
        },
    )
    session.execute(
        text("UPDATE agent_config SET current_version_id = :version WHERE id = :id"),
        {"version": version_id, "id": resource_id},
    )
    session.execute(
        text("""
            INSERT INTO agent_run (
                id, agent_config_id, user_id, status, run_id, version_id, duration_ms, created_at
            )
            VALUES (
                :id, :resource, 'fixture', 'success', 'execucao-0072', :version, 220, :at
            )
        """),
        {"id": uuid4(), "resource": resource_id, "version": version_id, "at": HISTORICAL_AT},
    )
    for cost in (Decimal("0.12345678"), None):
        session.execute(
            text("""
                INSERT INTO usage_event (
                    id, agent_config_id, user_id, run_id, model_id, period,
                    input_tokens, output_tokens, total_tokens, cost, created_at
                )
                VALUES (
                    :id, :resource, 'fixture', 'execucao-0072', 'gpt-4o', '202411',
                    30, 15, 45, :cost, :at
                )
            """),
            {"id": uuid4(), "resource": resource_id, "cost": cost, "at": HISTORICAL_AT},
        )
    session.execute(
        text("""
            INSERT INTO embedding_usage (
                id, agent_config_id, kind, model, period, tokens, cost, created_at
            )
            VALUES (
                :id, :resource, 'search', 'text-embedding-3-small', '202411', 91, 0.00700001, :at
            )
        """),
        {"id": uuid4(), "resource": resource_id, "at": HISTORICAL_AT},
    )
    session.add(
        ProviderCost(
            provider="openai",
            day=HISTORICAL_DAY,
            reported_usd=Decimal("4.50"),
            fetched_at=HISTORICAL_AT,
        )
    )
    session.commit()
    return resource_id


async def _record_new_usage(
    config_id: UUID,
    fixtures: tuple[tuple[str, str, float], ...],
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, tuple[str, float]]:
    runs = {}
    for alias, source, cost in fixtures:
        model = resolve_model(alias)

        async def fake_response(*args, reported_cost=cost, **kwargs):
            return ModelResponse(
                role="assistant",
                content="Resposta fictícia",
                response_usage=MessageMetrics(
                    input_tokens=6,
                    output_tokens=4,
                    total_tokens=10,
                    cost=reported_cost,
                ),
            )

        assert model.id == "gpt-4o"
        monkeypatch.setattr(model, "ainvoke", fake_response)
        agent = TrackedAgent(id=str(config_id), model=model, telemetry=False)
        agent.automata_config_id = config_id
        agent.automata_model_id = alias
        output = await agent.arun("Mensagem fictícia", user_id="fixture")
        assert output.content == "Resposta fictícia" and output.run_id
        runs[output.run_id] = (source, cost)
    return runs


def test_migracao_0073_preserva_historico_e_separa_custos_por_origem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setenv("OTEL_EXPORT_ENABLED", "false")
    monkeypatch.setenv("DEMO_REPLAY", "false")
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    monkeypatch.setenv("AZURE_FIXTURE_KEY", "fixture")
    monkeypatch.setenv(
        "EXTRA_MODELS",
        json.dumps(
            [
                {
                    "id": "azure-fixture",
                    "model": "gpt-4o",
                    "provider": "openai",
                    "base_url": "https://fixture.openai.azure.com/openai/v1",
                    "api_key_env": "AZURE_FIXTURE_KEY",
                },
                {
                    "id": "gateway-fixture",
                    "model": "gpt-4o",
                    "provider": "openai",
                    "base_url": "https://gateway.example.test/v1",
                },
            ]
        ),
    )

    with PostgresContainer("pgvector/pgvector:pg17") as postgres:
        monkeypatch.setenv(
            "DATABASE_URL", postgres.get_connection_url().replace("psycopg2", "psycopg")
        )
        get_settings.cache_clear()
        engine = get_engine()
        try:
            config = Config("alembic.ini")
            command.upgrade(config, "0072")
            with Session(engine) as session:
                assert session.scalar(text("SELECT version_num FROM alembic_version")) == "0072"
                config_id = _seed_historical_usage(session)
            agno_migrations.migrate()
            agno_db = get_db()
            seed_conversations(agno_db)
            old_sessions = snapshot(agno_db)
            old_history = _snapshot_public_history(engine)
            assert all(old_history.values())

            command.upgrade(config, "0073")
            assert _snapshot_public_history(engine) == old_history
            assert snapshot(agno_db) == old_sessions
            with Session(engine) as session:
                assert session.scalar(text("SELECT version_num FROM alembic_version")) == "0073"

            # o código atual lê e grava colunas de migrations posteriores à 0073
            command.upgrade(config, "head")
            today = datetime.now(UTC).date()
            with Session(engine) as session:
                assert session.scalars(select(UsageEvent.billing_costs)).all() == [None, None]
                assert session.scalar(text("SELECT billing_source FROM embedding_usage")) is None
                summary = get_summary(session, AnalyticsRange(HISTORICAL_DAY, HISTORICAL_DAY))
                assert (summary.total_runs, summary.total_tokens, summary.unpriced_events) == (
                    1,
                    90,
                    1,
                )
                assert (summary.total_cost, summary.embedding_tokens, summary.embedding_cost) == (
                    0.12345678,
                    91,
                    0.00700001,
                )
                csv_body = export_usage(session, "202411").body.decode("utf-8-sig")
                (row,) = csv.DictReader(io.StringIO(csv_body), delimiter=";")
                assert Decimal(row["custo_usd"]) == Decimal("0.12345678")
                (legacy,) = reconciliation.report_range(
                    session, HISTORICAL_DAY, HISTORICAL_DAY + timedelta(days=1), today
                )
                assert legacy["reported_usd"] == 4.50
                assert legacy["estimated_usd"] is None and legacy["diff_usd"] is None

            fixtures = (
                ("gpt-4o", "openai", 1.25),
                ("azure-fixture", "azure_openai", 4.50),
                ("gateway-fixture", "external_openai", 7.75),
            )
            runs = asyncio.run(_record_new_usage(config_id, fixtures, monkeypatch))

            with Session(engine) as session:
                usage = session.scalars(select(UsageEvent).where(UsageEvent.run_id.in_(runs))).all()
                assert len(usage) == len(fixtures)
                assert {event.model_id for event in usage} == {"gpt-4o"}
                expected = {}
                for event in usage:
                    source, cost = runs[event.run_id]
                    assert event.billing_costs == {source: [cost]}
                    assert event.cost == Decimal(str(cost))
                    day = event.created_at.astimezone(UTC).date()
                    expected[source, day] = (cost, 1)
                    if source == "openai":
                        session.add(
                            ProviderCost(
                                provider="openai",
                                day=day,
                                reported_usd=Decimal("1.25"),
                                fetched_at=datetime.now(UTC),
                            )
                        )
                first = min(day for _, day in expected)
                last = max(day for _, day in expected)
                end = last + timedelta(days=1)
                session.flush()
                breakdown = reconciliation.estimated(session, first, end)
                assert {
                    key: (value.known, value.events) for key, value in breakdown.items()
                } == expected
                (report,) = reconciliation.report_range(session, first, end, last)
                assert report["provider"] == "openai"
                assert (report["estimated_usd"], report["cost_events"], report["diff_usd"]) == (
                    1.25,
                    1,
                    0.0,
                )
                summary = get_summary(session, AnalyticsRange(first, last))
                assert (summary.total_runs, summary.total_tokens, summary.total_cost) == (
                    3,
                    30,
                    13.50,
                )
        finally:
            engine.dispose()
            get_settings.cache_clear()
