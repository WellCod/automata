"""Saúde, checklist e teto de custo da instância (ADR-0053)."""

import os
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import delete, update
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.fake_models import FixedReplyModel


@pytest.fixture(scope="module")
def db_url() -> Generator[str]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        os.environ["DATABASE_URL"] = url
        os.environ.setdefault("JWT_PRIVATE_KEY", "x")
        os.environ.setdefault("JWT_PUBLIC_KEY", "x")
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        yield url
        os.environ.pop("DATABASE_URL", None)
        get_settings.cache_clear()


@pytest.fixture
def client(db_url: str, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    import app.agents.factory as factory
    import app.budget as budget
    from app import instance_budget
    from app.db import get_engine
    from app.main import create_app
    from app.models.instance import InstanceBudget, InstanceHeartbeat

    # sem o cache de 30 s, cada run lê o gasto que o anterior acabou de gravar
    monkeypatch.setattr(budget, "CACHE_S", 0.0)
    instance_budget._retry_after.clear()
    with Session(get_engine()) as session:
        session.execute(delete(InstanceBudget))
        session.execute(delete(InstanceHeartbeat))
        session.commit()
    # 1.000 tokens de saída do haiku: US$ 0,005 por run, pela tabela de preços
    model = FixedReplyModel(id="claude-haiku-4-5", reply="ok", tokens=1_000)
    monkeypatch.setattr(factory, "resolve_model", lambda *a, **k: model)
    app = create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def session(client: TestClient) -> Generator[Session]:
    from app.db import get_engine

    with Session(get_engine()) as db_session:
        yield db_session


def _agent(client: TestClient, name: str) -> str:
    config_id = client.post(
        "/api/v1/configs", json={"name": name, "description": "x", "kind": "agent"}
    ).json()["id"]
    client.put(
        f"/api/v1/configs/{config_id}/draft",
        json={"name": name, "description": "x", "payload": {"model_id": "claude-haiku-4-5"}},
    ).raise_for_status()
    client.post(f"/api/v1/configs/{config_id}/publish").raise_for_status()
    return str(config_id)


def _run(client: TestClient, agent: str) -> str:
    response = client.post(f"/agents/{agent}/runs", data={"message": "oi", "stream": "false"})
    response.raise_for_status()
    return str(response.json()["content"])


def _parts(client: TestClient) -> dict[str, dict[str, Any]]:
    body = client.get("/api/v1/instance/health").raise_for_status().json()
    return {part["key"]: part for part in body["parts"]}


# --- saúde ---


def test_parte_desligada_aparece_como_desligada_e_nao_como_falha(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("BACKUP_BUCKET", raising=False)
    monkeypatch.setenv("BACKGROUND_QUEUE_DURABLE", "false")
    monkeypatch.setenv("INGEST_WORKER", "false")
    get_settings.cache_clear()
    parts = _parts(client)
    assert parts["database"]["status"] == "ok" and "MB" in parts["database"]["message"]
    assert {key for key, part in parts.items() if part["status"] == "off"} == {
        "poller",
        "ingest_worker",
        "retention",
        "backup",
        "queue",
        "channels",
        "audit_export",
    }
    body = client.get("/api/v1/instance/health").json()
    # a ponta sai do alembic: com o número fixo, toda migration nova quebraria este teste
    head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    assert body["version"] == "dev" and body["migration"] == head


def test_batimento_muda_de_ainda_nao_rodou_para_em_dia_e_parado(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.alerts import poll_once
    from app.heartbeat import beat
    from app.models.instance import InstanceHeartbeat

    monkeypatch.setenv("EVAL_SCHEDULER_ENABLED", "true")
    monkeypatch.setenv("INGEST_WORKER", "true")
    get_settings.cache_clear()
    assert _parts(client)["poller"]["status"] == "attention"

    poll_once()
    beat("ingest_worker")
    parts = _parts(client)
    assert parts["poller"]["status"] == "ok" and parts["poller"]["last_ok_at"]
    assert parts["ingest_worker"]["status"] == "ok"

    session.execute(
        update(InstanceHeartbeat).values(last_ok_at=datetime.now(UTC) - timedelta(minutes=11))
    )
    session.commit()
    parts = _parts(client)
    assert parts["poller"]["status"] == parts["ingest_worker"]["status"] == "failing"


def test_retencao_grava_a_rodada_e_a_falha(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import retention

    monkeypatch.setenv("CONVERSATION_RETENTION_DAYS", "30")
    monkeypatch.setenv("EVAL_SCHEDULER_ENABLED", "false")
    get_settings.cache_clear()
    # prazo configurado sem poller que o cumpra não é "desligada"
    assert _parts(client)["retention"]["status"] == "failing"

    monkeypatch.setenv("EVAL_SCHEDULER_ENABLED", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(retention, "_last_run", None)
    retention.purge_daily()
    assert _parts(client)["retention"]["status"] == "ok"

    def broken_purge(*_: object) -> dict[str, int]:
        raise RuntimeError("banco recusou")

    monkeypatch.setattr(retention, "_last_run", None)
    monkeypatch.setattr(retention, "purge", broken_purge)
    with pytest.raises(RuntimeError):
        retention.purge_daily()
    retention_part = _parts(client)["retention"]
    # a última vez que funcionou continua à vista
    assert retention_part["status"] == "failing" and retention_part["last_ok_at"]


def test_backup_vem_do_arquivo_do_outro_container(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import instance_health

    monkeypatch.setattr(instance_health, "BACKUP_STATUS_DIR", tmp_path)
    monkeypatch.setenv("BACKUP_BUCKET", "s3://exemplo/automata")
    now = datetime.now(UTC).replace(microsecond=0)

    def write(name: str, moment: datetime) -> None:
        (tmp_path / name).write_text(moment.strftime("%Y-%m-%dT%H:%M:%SZ\n"), encoding="utf-8")

    assert _parts(client)["backup"]["status"] == "attention"
    write("last-success", now - timedelta(hours=5))
    backup = _parts(client)["backup"]
    assert backup["status"] == "ok"
    assert datetime.fromisoformat(backup["last_ok_at"]) == now - timedelta(hours=5)
    write("last-failure", now - timedelta(hours=1))
    assert _parts(client)["backup"]["status"] == "failing"
    write("last-success", now)
    assert _parts(client)["backup"]["status"] == "ok"
    write("last-success", now - timedelta(hours=27))
    (tmp_path / "last-failure").unlink()
    assert _parts(client)["backup"]["status"] == "failing"
    (tmp_path / "last-success").write_text("lixo", encoding="utf-8")
    assert _parts(client)["backup"]["status"] == "attention"


def test_consulta_que_falha_derruba_so_a_parte_dela(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy import text

    from app import instance_health

    def broken(session: Session, now: datetime) -> Any:
        session.execute(text("SELECT * FROM tabela_que_nao_existe"))

    checks = tuple(
        (key, broken if key == "retention" else check) for key, check in instance_health._CHECKS
    )
    monkeypatch.setattr(instance_health, "_CHECKS", checks)
    parts = _parts(client)
    assert parts["retention"]["status"] == "failing"
    assert parts["database"]["status"] == "ok" and parts["channels"]["status"] == "off"


def test_fila_mostra_espera_longa_e_falha_recente(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import job_queue

    now = datetime.now(UTC)
    jobs: dict[str, list[dict[str, int]]] = {"queued": [], "failed": [], "completed": []}

    class FakeJobs:
        def list_jobs(self, *, status: str, **_: object) -> tuple[list[dict[str, int]], int]:
            return jobs[status], len(jobs[status])

    monkeypatch.setattr(job_queue, "jobs_db", FakeJobs)
    assert _parts(client)["queue"]["status"] == "ok"
    jobs["failed"] = [{"completed_at": int((now - timedelta(hours=2)).timestamp())}]
    queue = _parts(client)["queue"]
    assert queue["status"] == "attention" and "1 falhou" in queue["message"]
    jobs["failed"] = [{"completed_at": int((now - timedelta(hours=30)).timestamp())}]
    assert _parts(client)["queue"]["status"] == "ok"
    jobs["queued"] = [{"created_at": int((now - timedelta(minutes=20)).timestamp())}]
    assert _parts(client)["queue"]["status"] == "failing"


# --- checklist ---


def test_checklist_sai_do_estado_real(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.models.alert import AlertDestination
    from app.models.config import AgentConfig
    from app.models.user import User, UserRole

    def steps() -> dict[str, bool]:
        body = client.get("/api/v1/instance/setup").raise_for_status().json()
        return {step["key"]: step["done"] for step in body}

    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "SMTP_HOST", "BACKUP_BUCKET"):
        monkeypatch.delenv(name, raising=False)
    session.execute(update(AgentConfig).values(archived_at=datetime.now(UTC)))
    owner = User(email="dona@exemplo.com", role=UserRole.owner, must_change_password=True)
    session.add(owner)
    session.commit()
    assert not any(steps().values())

    monkeypatch.setenv("ANTHROPIC_API_KEY", "chave-de-teste")
    monkeypatch.setenv("SMTP_HOST", "smtp.exemplo.com")
    # bucket preenchido sem nenhum backup enviado ainda não conta
    monkeypatch.setenv("BACKUP_BUCKET", "s3://exemplo/automata")
    owner.must_change_password = False
    session.add(
        AlertDestination(
            name="plantão",
            kind="email",
            webhook_host="",
            email_to=["ti@exemplo.com"],
            events=["budget.warning"],
            created_by="x",
        )
    )
    session.commit()
    _agent(client, "primeiro publicado")
    assert steps() == {
        "password_changed": True,
        "model_key": True,
        "published_agent": True,
        "backup": False,
        "email": True,
        "alert_destination": True,
    }


# --- teto ---


def test_teto_com_bloqueio_barra_todos_os_agentes(client: TestClient, session: Session) -> None:
    from app.instance_budget import INSTANCE_BUDGET_MESSAGE
    from app.models.usage import UsageEvent

    session.execute(delete(UsageEvent))
    session.commit()
    first, second = _agent(client, "teto um"), _agent(client, "teto dois")
    saved = client.put("/api/v1/instance/budget", json={"monthly_usd": 0.01, "hard_stop": True})
    assert saved.status_code == 200, saved.text
    assert saved.json()["level"] == "ok"

    assert _run(client, first) == "ok"
    assert _run(client, second) == "ok"
    state = client.get("/api/v1/instance/budget").json()
    assert state["level"] == "exceeded" and state["spent_usd"] == pytest.approx(0.01)
    # a soma é dos dois, e os dois param
    assert _run(client, first) == INSTANCE_BUDGET_MESSAGE
    assert _run(client, second) == INSTANCE_BUDGET_MESSAGE
    run = client.get(f"/api/v1/configs/{second}/runs").json()["items"][0]
    assert run["status"] == "blocked" and run["blocked_by"] == "budget_exceeded"

    # sem o bloqueio o teto só avisa, e sem teto não sobra nada
    client.put("/api/v1/instance/budget", json={"monthly_usd": 0.01, "hard_stop": False})
    assert _run(client, first) == "ok"
    removed = client.put("/api/v1/instance/budget", json={"monthly_usd": None}).json()
    assert removed["monthly_usd"] is None and removed["level"] is None
    assert client.put("/api/v1/instance/budget", json={"monthly_usd": 0}).status_code == 422


def _spend(session: Session, config_id: str, cost: float, created_at: datetime) -> None:
    from app.models.usage import UsageEvent

    session.add(
        UsageEvent(
            agent_config_id=UUID(config_id),
            user_id="u",
            model_id="claude-haiku-4-5",
            period=created_at.strftime("%Y%m"),
            cost=cost,
            created_at=created_at,
        )
    )
    session.commit()


def test_previsao_projeta_a_media_dos_ultimos_7_dias(client: TestClient, session: Session) -> None:
    from app.instance_budget import forecast, month_spend
    from app.models.usage import UsageEvent

    session.execute(delete(UsageEvent))
    session.commit()
    agent = _agent(client, "previsão")
    now = datetime(2026, 11, 21, tzinfo=UTC)
    # consumo com um dia de vida: a média é do que existe, não de 7 dias
    _spend(session, agent, 3.0, now - timedelta(hours=12))
    young = forecast(session, month_spend(session, "202611"), now)
    assert young.daily_average_usd == pytest.approx(3.0)
    # de 21 a 30 de novembro faltam 10 dias
    assert young.month_usd == pytest.approx(3 + 3 * 10)

    # gasto antigo do mês entra no realizado e não na média
    _spend(session, agent, 50.0, now - timedelta(days=15))
    _spend(session, agent, 11.0, now - timedelta(days=6))
    month = forecast(session, month_spend(session, "202611"), now)
    assert month.daily_average_usd == pytest.approx(14 / 7)
    assert month.month_usd == pytest.approx(64 + 2 * 10)


def test_avisos_do_teto_saem_uma_vez_e_dizem_que_vale_para_todos(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import alerts
    from app.instance_budget import check_instance_budget
    from app.models.usage import UsageEvent

    session.execute(delete(UsageEvent))
    session.commit()
    agent = _agent(client, "avisos do teto")
    sent: list[tuple[str, str]] = []
    delivered = 1

    def fake_broadcast(_: Session, event: str, data: dict[str, Any], message: str) -> int:
        assert data["scope"] == "instance"
        sent.append((event, message))
        return delivered

    monkeypatch.setattr(alerts, "broadcast", fake_broadcast)
    monkeypatch.setattr(alerts, "destinations_for", lambda *_: [object()])
    now = datetime.now(UTC)
    client.put("/api/v1/instance/budget", json={"monthly_usd": 10, "hard_stop": True})
    assert check_instance_budget(session, now) is None

    _spend(session, agent, 8.0, now)
    # ninguém recebeu: tenta de novo só na hora seguinte
    delivered = 0
    assert check_instance_budget(session, now) is None
    delivered = 1
    assert check_instance_budget(session, now + timedelta(minutes=5)) is None
    assert check_instance_budget(session, now + timedelta(hours=1)) == "budget.warning"
    assert check_instance_budget(session, now + timedelta(hours=2)) is None
    assert len(sent) == 2 and "80%" in sent[-1][1] and "Previsão para o mês" in sent[-1][1]

    _spend(session, agent, 3.0, now)
    assert check_instance_budget(session, now) == "budget.exceeded"
    assert "todos os agentes" in sent[-1][1]
    assert check_instance_budget(session, now) is None

    # teto novo volta a avisar no mesmo mês
    client.put("/api/v1/instance/budget", json={"monthly_usd": 11, "hard_stop": False})
    session.expire_all()
    assert check_instance_budget(session, now) == "budget.exceeded"
    assert "continuam atendendo" in sent[-1][1]
