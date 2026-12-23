"""Retenção de conversas por instância (ADR-0045, COM-03).

Antes nada apagava sessões, runs, traces e mensagens de canal: o dado pessoal ficava
para sempre e o banco crescia sem limite.
"""

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from openinference.instrumentation.agno import AgnoInstrumentor
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.agents.replay import ReplayModel
from app.settings import get_settings

ANA = "ana@cliente.com"
BIA = "bia@cliente.com"
NOW = datetime.now(UTC)
OLD = NOW - timedelta(days=100)


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        patch = pytest.MonkeyPatch()
        patch.setenv("DATABASE_URL", url)
        patch.setenv("JWT_PRIVATE_KEY", "x")
        patch.setenv("JWT_PUBLIC_KEY", "x")
        patch.setenv("DEMO_REPLAY", "true")
        patch.setenv("TRACING_ENABLED", "true")
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        import app.agents.factory as factory
        from app.main import create_app

        model = ReplayModel(id="claude-haiku-4-5")
        patch.setattr(factory, "resolve_model", lambda *a, **k: model)
        with TestClient(
            create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)
        ) as c:
            yield c
        # o Agno instrumenta o processo inteiro: ligado, cada run dos módulos seguintes
        # tentaria gravar os spans neste banco, que já saiu
        AgnoInstrumentor().uninstrument()
        patch.undo()
        get_settings.cache_clear()


def _agent(client: TestClient) -> str:
    agent_id = str(
        client.post("/api/v1/configs", json={"name": "atendimento", "description": "x"}).json()[
            "id"
        ]
    )
    client.put(
        f"/api/v1/configs/{agent_id}/draft",
        json={
            "name": "atendimento",
            "description": "x",
            "payload": {"model_id": "claude-haiku-4-5"},
        },
    ).raise_for_status()
    client.post(f"/api/v1/configs/{agent_id}/publish").raise_for_status()
    return agent_id


def _channel_messages(agent_id: str) -> None:
    from app.db import get_engine
    from app.models.channel import Channel, ChannelConversation, ChannelMessage

    with Session(get_engine()) as session:
        channel = Channel(
            kind="whatsapp",
            name="wa",
            config_id=agent_id,
            credentials_encrypted="x",
            created_by="owner",
        )
        session.add(channel)
        session.flush()
        for user, when in ((ANA, OLD), (BIA, NOW)):
            conv = ChannelConversation(
                channel_id=channel.id,
                external_id=user,
                user_id=f"whatsapp:{user}",
                last_message_at=when,
            )
            session.add(conv)
            session.flush()
            session.add(
                ChannelMessage(
                    channel_id=channel.id,
                    conversation_id=conv.id,
                    direction="in",
                    author="customer",
                    text=f"oi, aqui é {user}",
                    status="answered",
                    created_at=when,
                )
            )
        session.commit()


def _backdate(user_id: str) -> None:
    """Põe a conversa de `user_id` 100 dias no passado em todas as tabelas."""
    from app.data_subjects import agno_table_names
    from app.db import get_engine
    from app.models.run import AgentRun
    from app.models.usage import UsageEvent

    names = agno_table_names()
    epoch = int(OLD.timestamp())
    with get_engine().begin() as conn:
        params: dict[str, Any] = {"u": user_id, "e": epoch, "iso": OLD.isoformat()}
        conn.execute(
            text(
                f'update ai."{names["sessions"]}" set created_at=:e, updated_at=:e where user_id=:u'
            ),
            params,
        )
        # sem tracing ligado no processo o Agno não cria a tabela de traces
        if _has(names["traces"]):
            conn.execute(
                text(f'update ai."{names["traces"]}" set created_at=:iso where user_id=:u'), params
            )
        conn.execute(update(AgentRun).where(AgentRun.user_id == user_id).values(created_at=OLD))
        conn.execute(update(UsageEvent).where(UsageEvent.user_id == user_id).values(created_at=OLD))


def _has(name: str) -> bool:
    from sqlalchemy import inspect

    from app.db import get_engine

    return inspect(get_engine()).has_table(name, schema="ai")


def _count(table_key: str, user_id: str) -> int:
    from app.data_subjects import agno_table_names
    from app.db import get_engine

    name = agno_table_names()[table_key]
    if not _has(name):
        return 0
    with get_engine().connect() as conn:
        return int(
            conn.scalar(text(f'select count(*) from ai."{name}" where user_id=:u'), {"u": user_id})
            or 0
        )


def test_retencao_apaga_a_conversa_vencida_e_mantem_metricas(client: TestClient) -> None:
    from app.data_subjects import pseudonym
    from app.db import get_engine
    from app.models.channel import ChannelConversation, ChannelMessage
    from app.models.run import AgentRun
    from app.models.usage import UsageEvent
    from app.retention import EXPIRED_USER, purge

    agent_id = _agent(client)
    for user in (ANA, BIA):
        resp = client.post(
            f"/agents/{agent_id}/runs",
            data={"message": f"pedido de {user}", "stream": "false", "user_id": user},
        )
        assert resp.status_code == 200, resp.text
    _channel_messages(agent_id)
    with Session(get_engine()) as session:
        for user in (ANA, BIA):
            session.add(
                UsageEvent(
                    agent_config_id=agent_id,
                    user_id=user,
                    model_id="x",
                    period=OLD.strftime("%Y%m"),
                )
            )
        session.commit()
    _backdate(ANA)
    assert _count("sessions", ANA) == 1

    counts = purge(NOW, 30)

    assert _count("sessions", ANA) == 0
    assert _count("runs", ANA) == 0
    assert _count("traces", ANA) == 0
    # a conversa dentro do prazo fica inteira
    assert _count("sessions", BIA) == 1
    assert _count("runs", BIA) == 1
    with Session(get_engine()) as session:
        runs = session.scalars(select(AgentRun).where(AgentRun.agent_config_id == agent_id)).all()
        users = sorted(r.user_id for r in runs)
        assert users == sorted([BIA, EXPIRED_USER])
        usage = session.scalars(select(UsageEvent.user_id)).all()
        assert pseudonym(ANA) in usage and BIA in usage
        texts = session.scalars(select(ChannelMessage.text)).all()
        assert texts == [f"oi, aqui é {BIA}"]
        conversations = session.scalars(select(ChannelConversation.user_id)).all()
        assert conversations == [f"whatsapp:{BIA}"]
    assert counts["sessions"] == 1 and counts["channel_messages"] == 1

    # rodar de novo não acha mais nada
    assert not any(purge(NOW, 30).values())


def test_retencao_desligada_por_padrao(client: TestClient) -> None:
    import app.retention as retention

    retention._last_run = None
    assert get_settings().conversation_retention_days == 0
    assert retention.purge_daily(NOW) == {}


@pytest.mark.parametrize("erase_subject", [True, False], ids=["exclusao", "retencao"])
def test_lote_otlp_de_trace_excluido_nao_volta_para_fila(
    client: TestClient, erase_subject: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    from uuid import uuid4

    from agno.tracing.schemas import Trace
    from opentelemetry.sdk.trace import ReadableSpan
    from opentelemetry.sdk.trace.export import SpanExportResult
    from opentelemetry.trace import SpanContext, TraceFlags

    from app.db import get_db, get_engine
    from app.models.otlp_batch import OtlpBatch, OtlpErasedTrace
    from app.otlp_queue import PersistentOtlpExporter
    from app.retention import purge

    subject = "teste-otlp-excluir" if erase_subject else "teste-otlp-expirar"
    deleted, kept = uuid4().hex, uuid4().hex
    get_db().upsert_trace(
        Trace(
            trace_id=deleted,
            name="trace fictício",
            status="OK",
            start_time=OLD,
            end_time=OLD,
            duration_ms=0,
            total_spans=1,
            error_count=0,
            run_id=None,
            session_id=None,
            user_id=subject,
            agent_id=None,
            team_id=None,
            workflow_id=None,
            created_at=OLD,
        )
    )
    engine = get_engine()
    with Session(engine) as session:
        for trace_id in (deleted, kept):
            session.add(
                OtlpBatch(
                    destination="destino-teste",
                    batch_id=trace_id,
                    payload=b"lote ficticio",
                    trace_ids=[trace_id],
                )
            )
        session.commit()

    if erase_subject:
        response = client.post(f"/api/v1/data-subjects/{subject}/erase", json={"confirm": subject})
        assert response.status_code == 202
    else:
        assert purge(NOW, 30)["otlp_batches"] == 1

    def no_send(*args: Any) -> bool:
        pytest.fail("um trace revogado foi enviado")

    monkeypatch.setattr(PersistentOtlpExporter, "_send", no_send)
    exporter = PersistentOtlpExporter(
        engine,
        "http://127.0.0.1:1/v1/traces",
        include_content=False,
        destination_key="chave-ficticia-do-teste",
    )
    try:
        span = ReadableSpan(
            name="span atrasado",
            context=SpanContext(int(deleted, 16), 1, False, TraceFlags(TraceFlags.SAMPLED)),
        )
        assert exporter.export([span]) is SpanExportResult.SUCCESS
    finally:
        exporter.shutdown()
    with Session(engine) as session:
        assert session.get(OtlpErasedTrace, deleted) is not None
        assert not session.scalars(
            select(OtlpBatch).where(OtlpBatch.trace_ids.overlap([deleted]))
        ).all()
        assert session.get(OtlpBatch, ("destino-teste", kept)) is not None


def test_expira_detalhes_da_suite_sem_apagar_resultados_ou_metricas(client: TestClient) -> None:
    from uuid import uuid4

    from app.db import get_engine
    from app.models.config import AgentConfig
    from app.models.eval import EvalResult, EvalRun
    from app.models.usage import UsageEvent
    from app.retention import purge

    config_id = (
        client.post(
            "/api/v1/configs", json={"name": "retenção da suíte", "description": "dados fictícios"}
        )
        .raise_for_status()
        .json()["id"]
    )
    client.put(
        f"/api/v1/configs/{config_id}/draft",
        json={
            "name": "retenção da suíte",
            "description": "dados fictícios",
            "payload": {"model_id": "claude-haiku-4-5"},
        },
    ).raise_for_status()
    case_id = uuid4()
    snapshot = [{"id": str(case_id), "name": "rótulo fictício", "input": "entrada privada"}]
    with Session(get_engine()) as session:
        config = session.get(AgentConfig, config_id)
        assert config is not None and config.draft_version_id is not None
        old, recent, running = (
            EvalRun(
                agent_config_id=config.id,
                version_id=config.draft_version_id,
                cases=snapshot,
                status=status,
                total=1,
                passed=1,
                cost=0.25,
                total_tokens=400,
                created_at=created,
                finished_at=finished,
                started_by="teste",
            )
            for status, created, finished in (
                ("completed", OLD, OLD),
                ("completed", NOW, NOW),
                ("running", OLD, None),
            )
        )
        session.add_all((old, recent, running))
        session.flush()
        old_id, recent_id, running_id = old.id, recent.id, running.id
        for run in (old, recent):
            session.add(
                EvalResult(
                    eval_run_id=run.id,
                    case_name="rótulo privado",
                    status="passed",
                    checks=[{"type": "judge", "passed": True, "reason": "justificativa privada"}],
                    output="resposta privada",
                    error="erro privado",
                    tools_called=["tool_privada"],
                    duration_ms=500,
                    session_id="sessao-privada",
                )
            )
        session.add(
            UsageEvent(
                agent_config_id=config.id,
                user_id="teste",
                model_id="fixture",
                eval_run_id=old.id,
                period=OLD.strftime("%Y%m"),
                input_tokens=300,
                output_tokens=100,
                cost=0.25,
                created_at=OLD,
            )
        )
        session.commit()

    counts = purge(NOW, 30)
    assert counts["eval_runs_expired"] == counts["eval_results_expired"] == 1
    root = f"/api/v1/configs/{config_id}/eval-runs"
    history = client.get(f"{root}/{old_id}").raise_for_status().json()
    assert history["content_expired_at"] and history["verdict"] == "passed"
    assert history["passed"] == 1 and history["total_tokens"] == 400 and history["cost"] == 0.25
    [result] = history["results"]
    assert result["status"] == "passed" and result["duration_ms"] == 500
    assert result["checks"] == [{"type": "judge", "passed": True}]
    assert result["output"] is None and result["session_id"] is None
    assert "privad" not in str(result)
    assert client.post(f"{root}/{old_id}/cases/{case_id}/retry").status_code == 409
    recent_data = client.get(f"{root}/{recent_id}").raise_for_status().json()
    assert recent_data["content_expired_at"] is None
    assert recent_data["results"][0]["output"] == "resposta privada"

    with Session(get_engine()) as session:
        expired = session.get(EvalRun, old_id)
        active = session.get(EvalRun, running_id)
        assert expired is not None and expired.cases == []
        assert active is not None and active.cases == snapshot and active.content_expired_at is None
        usage = session.scalars(select(UsageEvent).where(UsageEvent.eval_run_id == old_id)).one()
        assert (
            usage.input_tokens == 300
            and usage.output_tokens == 100
            and float(usage.cost or 0) == 0.25
        )
    assert purge(NOW, 30)["eval_runs_expired"] == 0


def test_retencao_preserva_gasto_corrente_e_pseudonimiza_competencia_antiga(
    client: TestClient,
) -> None:
    from app.budget import current_period
    from app.caller_budget import month_spend
    from app.data_subjects import pseudonym
    from app.db import get_engine
    from app.models.usage import UsageEvent
    from app.retention import purge

    user = "teste-retencao-custo"
    current, previous = current_period(NOW), current_period(OLD)
    agent = _agent(client)
    with Session(get_engine()) as session:
        for period in (current, previous):
            session.add(
                UsageEvent(
                    agent_config_id=agent,
                    user_id=user,
                    model_id="ficticio",
                    period=period,
                    cost=2,
                    created_at=OLD,
                )
            )
        session.commit()
        assert month_spend(session, user, current) == 2

    purge(NOW, 30)
    with Session(get_engine()) as session:
        assert month_spend(session, user, current) == 2
        assert month_spend(session, user, previous) == 2
        owners = dict(
            session.execute(
                select(UsageEvent.period, UsageEvent.user_id).where(
                    UsageEvent.agent_config_id == agent
                )
            )
            .tuples()
            .all()
        )
        assert owners == {current: user, previous: pseudonym(user)}


def test_retencao_apaga_a_chave_da_pessoa_so_dos_meses_fechados(client: TestClient) -> None:
    """O limite por pessoa (ADR-0065) precisa só do mês corrente; o resto não fica guardado."""
    from app.budget import current_period
    from app.db import get_engine
    from app.models.usage import UsageEvent
    from app.retention import purge
    from app.spend_scope import person_key

    current, previous = current_period(NOW), current_period(OLD)
    key = person_key("integration", "integracao-ficticia", "pessoa-ficticia")
    agent = _agent(client)
    with Session(get_engine()) as session:
        for period in (current, previous):
            session.add(
                UsageEvent(
                    agent_config_id=agent,
                    user_id="integration:integracao-ficticia",
                    model_id="ficticio",
                    period=period,
                    cost=2,
                    person_key=key,
                    created_at=OLD,
                )
            )
        session.commit()

    purge(NOW, 30)
    with Session(get_engine()) as session:
        rows = session.execute(
            select(UsageEvent.period, UsageEvent.person_key).where(
                UsageEvent.agent_config_id == agent
            )
        ).tuples()
        assert dict(rows.all()) == {current: key, previous: None}
