"""Destinos de aviso da instância (ADR-0021): cadastro, orçamento e pico de erro."""

import hashlib
import hmac
import json
import os
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.fake_models import FixedReplyModel
from tests.test_eval_webhook import Receiver

ALL_EVENTS = [
    "budget.warning",
    "budget.exceeded",
    "errors.spike",
    "suite.regressed",
    "suite.failing",
    "suite.recovered",
]


@pytest.fixture(scope="module")
def receiver() -> Generator[Receiver]:
    r = Receiver()
    yield r
    r.server.shutdown()


@pytest.fixture(scope="module")
def db_url() -> Generator[str]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        env = {
            "DATABASE_URL": url,
            "MCP_SECRETS_KEY": Fernet.generate_key().decode(),
            # o receptor local é http em 127.0.0.1: só passa pela allowlist
            "MCP_ALLOWED_HOSTS": "127.0.0.1",
        }
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        os.environ.setdefault("JWT_PRIVATE_KEY", "x")
        os.environ.setdefault("JWT_PUBLIC_KEY", "x")
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        yield url
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()


@pytest.fixture
def client(db_url: str, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    import app.agents.factory as factory
    from app.main import create_app

    # US$ 0,005 por run: 1.000 tokens de saída do haiku pela tabela de preços
    model = FixedReplyModel(id="claude-haiku-4-5", reply="ok", tokens=1_000)
    monkeypatch.setattr(factory, "resolve_model", lambda *a, **k: model)
    app = create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)
    with TestClient(app) as c:
        yield c


def _agent(client: TestClient, name: str) -> str:
    body = {"name": name, "description": "x"}
    config_id = client.post("/api/v1/configs", json={**body, "kind": "agent"}).json()["id"]
    client.put(
        f"/api/v1/configs/{config_id}/draft",
        json={**body, "payload": {"model_id": "claude-haiku-4-5"}},
    ).raise_for_status()
    client.post(f"/api/v1/configs/{config_id}/publish").raise_for_status()
    return str(config_id)


def _events(receiver: Receiver, since: int) -> list[str]:
    return [json.loads(r["body"])["event"] for r in receiver.requests[since:]]


def test_destino_cadastra_testa_assina_e_nao_expoe_a_url(
    client: TestClient, receiver: Receiver
) -> None:
    created = client.post(
        "/api/v1/alert-destinations",
        json={"name": "canal do time", "url": receiver.url, "events": ["errors.spike"]},
    )
    assert created.status_code == 201, created.text
    dest = created.json()
    assert dest["host"] == "127.0.0.1"
    listed = client.get("/api/v1/alert-destinations").json()
    assert receiver.url not in json.dumps(listed)
    assert "secret" not in listed[0]

    tested = client.post(f"/api/v1/alert-destinations/{dest['id']}/test").json()
    assert tested == {"status": "HTTP 200", "delivered": True}
    sent = receiver.requests[-1]
    expected = hmac.new(dest["secret"].encode(), sent["body"], hashlib.sha256).hexdigest()
    assert sent["headers"]["X-Automata-Signature"] == "sha256=" + expected
    assert json.loads(sent["body"])["event"] == "alert.test"

    updated = client.put(
        f"/api/v1/alert-destinations/{dest['id']}",
        json={"name": "canal novo", "events": ["budget.warning", "budget.warning"]},
    ).json()
    assert updated["events"] == ["budget.warning"]
    assert updated["last_status"] == "HTTP 200"
    assert client.delete(f"/api/v1/alert-destinations/{dest['id']}").status_code == 204
    assert client.get("/api/v1/alert-destinations").json() == []


@pytest.mark.parametrize(
    "body",
    [
        {"name": "x", "url": "https://10.0.0.5/aviso", "events": ["errors.spike"]},
        {"name": "x", "url": "https://exemplo.com/aviso", "events": []},
        {"name": "x", "url": "https://exemplo.com/aviso", "events": ["evento.inventado"]},
    ],
)
def test_destino_invalido_e_recusado(client: TestClient, body: dict[str, object]) -> None:
    assert client.post("/api/v1/alert-destinations", json=body).status_code == 422


def test_orcamento_avisa_uma_vez_por_nivel_no_mes(client: TestClient, receiver: Receiver) -> None:
    from app import alerts

    dest = client.post(
        "/api/v1/alert-destinations",
        json={"name": "orçamento", "url": receiver.url, "events": ALL_EVENTS},
    ).json()
    agent = _agent(client, "gasta")
    client.put(
        f"/api/v1/configs/{agent}/budget",
        json={"monthly_usd": 0.01, "alert_percent": 50, "hard_stop": False},
    ).raise_for_status()
    start = len(receiver.requests)

    client.post(f"/agents/{agent}/runs", data={"message": "oi", "stream": "false"})
    alerts.poll_once()
    alerts.poll_once()
    assert _events(receiver, start) == ["budget.warning"]
    warning = json.loads(receiver.requests[-1]["body"])
    assert warning["config_name"] == "gasta" and warning["percent"] == 50
    assert "50%" in warning["text"] and "US$ 0,01" in warning["text"]

    client.post(f"/agents/{agent}/runs", data={"message": "oi", "stream": "false"})
    alerts.poll_once()
    alerts.poll_once()
    assert _events(receiver, start) == ["budget.warning", "budget.exceeded"]
    assert "estourou" in json.loads(receiver.requests[-1]["body"])["text"]
    client.delete(f"/api/v1/alert-destinations/{dest['id']}").raise_for_status()


def test_pico_de_erro_avisa_uma_vez_por_hora(client: TestClient, receiver: Receiver) -> None:
    from sqlalchemy.orm import Session

    from app import alerts
    from app.db import get_engine
    from app.models.run import AgentRun

    dest = client.post(
        "/api/v1/alert-destinations",
        json={"name": "erros", "url": receiver.url, "events": ["errors.spike"]},
    ).json()
    quebrado = _agent(client, "quebrado")
    pouco = _agent(client, "pouco movimento")
    with Session(get_engine()) as session:
        # 3 erros em 5 runs: 60%
        for status in ("error", "error", "error", "success", "success"):
            session.add(AgentRun(agent_config_id=quebrado, user_id="u", status=status))
        # bloqueio não é erro
        for _ in range(5):
            session.add(AgentRun(agent_config_id=quebrado, user_id="u", status="blocked"))
        # 4 erros em 4 runs: abaixo do mínimo de 5
        for _ in range(4):
            session.add(AgentRun(agent_config_id=pouco, user_id="u", status="error"))
        session.commit()
    start = len(receiver.requests)

    alerts.poll_once()
    alerts.poll_once(datetime.now(UTC))
    assert _events(receiver, start) == ["errors.spike"]
    spike = json.loads(receiver.requests[-1]["body"])
    assert spike["config_name"] == "quebrado"
    assert (spike["runs"], spike["errors"]) == (5, 3)
    assert "60%" in spike["text"]
    client.delete(f"/api/v1/alert-destinations/{dest['id']}").raise_for_status()


def test_sem_destino_nada_e_reservado(client: TestClient) -> None:
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from app import alerts
    from app.db import get_engine
    from app.models.alert import AlertSent

    agent = _agent(client, "sem destino")
    client.put(f"/api/v1/configs/{agent}/budget", json={"monthly_usd": 0.001}).raise_for_status()
    client.post(f"/agents/{agent}/runs", data={"message": "oi", "stream": "false"})
    alerts.poll_once()
    with Session(get_engine()) as session:
        count = session.scalar(
            select(func.count()).select_from(AlertSent).where(AlertSent.agent_config_id == agent)
        )
    # sem reserva, um destino cadastrado depois ainda recebe o aviso do mês
    assert count == 0


def test_evento_da_suite_chega_ao_destino_sem_webhook_no_agendamento(
    client: TestClient, receiver: Receiver
) -> None:
    from tests.test_eval_webhook import _scheduled_agent, _set_check, _tick

    dest = client.post(
        "/api/v1/alert-destinations",
        json={"name": "suítes", "url": receiver.url, "events": ["suite.failing"]},
    ).json()
    agent = _scheduled_agent(client, "suíte da instância")
    _set_check(client, agent, {"type": "text", "kind": "contains", "value": "palavra-ausente"})
    start = len(receiver.requests)

    assert _tick(agent) == "suite.failing"
    assert _events(receiver, start) == ["suite.failing"]
    assert json.loads(receiver.requests[-1]["body"])["config_name"] == "suíte da instância"
    client.delete(f"/api/v1/alert-destinations/{dest['id']}").raise_for_status()


def test_aprovacao_parada_avisa_uma_vez_por_pendencia(
    client: TestClient, receiver: Receiver
) -> None:
    from sqlalchemy import update
    from sqlalchemy.orm import Session

    from app import alerts
    from app.db import get_engine
    from app.models.run import AgentRun

    config_id = _agent(client, "com aprovação")
    destination = client.post(
        "/api/v1/alert-destinations",
        json={"name": "aprovadores", "url": receiver.url, "events": ["approval.waiting"]},
    ).json()
    now = datetime.now(UTC)

    def pending(call: str, minutes: int) -> dict[str, str]:
        paused_at = (now - timedelta(minutes=minutes)).isoformat()
        return {"tool_call_id": call, "tool_name": "estornar", "paused_at": paused_at}

    with Session(get_engine()) as session:
        for run_id, minutes in (("espera-longa", 20), ("espera-curta", 5)):
            session.add(
                AgentRun(
                    agent_config_id=config_id,
                    user_id="ana@exemplo.com",
                    run_id=run_id,
                    status="paused",
                    pending_tools=[pending("c1", minutes)],
                )
            )
        session.commit()
    since = len(receiver.requests)
    alerts.poll_once(now)
    alerts.poll_once(now)
    [sent] = [json.loads(request["body"]) for request in receiver.requests[since:]]
    assert sent["event"] == "approval.waiting"
    assert "com aprovação" in sent["text"] and "20 minutos" in sent["text"]
    # sem dado de quem pediu nem o que a ferramenta recebeu
    assert "ana@exemplo.com" not in json.dumps(sent, ensure_ascii=False)

    # decidida, o mesmo run pausou de novo em outra chamada: é outra pendência
    with Session(get_engine()) as session:
        session.execute(
            update(AgentRun)
            .where(AgentRun.run_id == "espera-longa")
            .values(pending_tools=[pending("c2", 16)])
        )
        session.commit()
    alerts.poll_once(now)
    assert _events(receiver, since) == ["approval.waiting"] * 2
    client.delete(f"/api/v1/alert-destinations/{destination['id']}")


def test_conversa_esperando_atendente_avisa_uma_vez_por_espera(
    client: TestClient, receiver: Receiver
) -> None:
    from uuid import UUID

    from sqlalchemy.orm import Session

    from app import alerts
    from app.db import get_engine
    from app.models.channel import Channel, ChannelConversation, ChannelMessage

    config_id = UUID(_agent(client, "atendimento"))
    destination = client.post(
        "/api/v1/alert-destinations",
        json={"name": "atendentes", "url": receiver.url, "events": ["conversation.waiting"]},
    ).json()
    now = datetime.now(UTC)

    with Session(get_engine()) as session:
        channel = Channel(
            kind="whatsapp",
            name="Loja",
            config_id=config_id,
            credentials_encrypted="x",
            created_by="dona",
        )
        session.add(channel)
        session.flush()

        def conversation(numero: str, status: str) -> ChannelConversation:
            row = ChannelConversation(
                channel_id=channel.id, external_id=numero, user_id=numero, status=status
            )
            session.add(row)
            session.flush()
            return row

        def message(row: ChannelConversation, author: str, minutes: int) -> None:
            entered = author == "customer"
            session.add(
                ChannelMessage(
                    channel_id=channel.id,
                    conversation_id=row.id,
                    direction="in" if entered else "out",
                    author=author,
                    text="texto da conversa",
                    status="answered" if entered else "sent",
                    created_at=now - timedelta(minutes=minutes),
                )
            )

        # o agente respondeu e passou a conversa: só o aviso da passagem veio depois
        esperando = conversation("5511900000001", "human")
        message(esperando, "customer", 40)
        message(esperando, "agent", 31)
        message(esperando, "system", 30)
        respondida = conversation("5511900000002", "human")
        message(respondida, "customer", 40)
        message(respondida, "attendant:dona", 30)
        recente = conversation("5511900000003", "human")
        message(recente, "customer", 5)
        do_bot = conversation("5511900000004", "bot")
        message(do_bot, "customer", 40)
        session.commit()
        waiting_id, channel_id = esperando.id, channel.id

    since = len(receiver.requests)
    alerts.poll_once(now)
    alerts.poll_once(now)
    [sent] = [json.loads(request["body"]) for request in receiver.requests[since:]]
    assert sent["event"] == "conversation.waiting"
    assert "Loja" in sent["text"] and "30 minutos" in sent["text"]
    assert "5511900000001" not in json.dumps(sent)

    # o atendente respondeu e o cliente voltou a esperar: é outra espera
    with Session(get_engine()) as session:
        for author, minutes in (("attendant:dona", 25), ("customer", 20)):
            session.add(
                ChannelMessage(
                    channel_id=channel_id,
                    conversation_id=waiting_id,
                    direction="in" if author == "customer" else "out",
                    author=author,
                    text="texto da conversa",
                    status="answered" if author == "customer" else "sent",
                    created_at=now - timedelta(minutes=minutes),
                )
            )
        session.commit()
    alerts.poll_once(now)
    assert _events(receiver, since) == ["conversation.waiting"] * 2
    client.delete(f"/api/v1/alert-destinations/{destination['id']}")


def test_aviso_de_orcamento_que_ninguem_recebeu_volta_a_sair(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import timedelta

    from sqlalchemy.orm import Session

    from app import alerts
    from app.db import get_engine

    agent = _agent(client, "aviso perdido")
    client.put(
        f"/api/v1/configs/{agent}/budget",
        json={"monthly_usd": 0.001, "alert_percent": 50, "hard_stop": False},
    ).raise_for_status()
    client.post(f"/agents/{agent}/runs", data={"message": "oi", "stream": "false"})
    attempts: list[str] = []
    delivered = 0

    def broadcast(_session: Session, event: str, data: dict[str, object], _text: str) -> int:
        if data["config_id"] == agent:
            attempts.append(event)
        return delivered

    monkeypatch.setattr(alerts, "destinations_for", lambda *_args: ["destino"])
    monkeypatch.setattr(alerts, "broadcast", broadcast)
    # início do mês: as rodadas do teste, de hora em hora, ficam no mesmo mês
    now = datetime.now(UTC).replace(day=2, hour=1)

    def check(moment: datetime) -> int:
        before = len(attempts)
        with Session(get_engine()) as session:
            alerts.check_budgets(session, moment)
        return len(attempts) - before

    # destino fora do ar: uma tentativa por hora, não uma por minuto
    assert [check(now), check(now + timedelta(minutes=1))] == [1, 0]
    delivered = 1
    assert check(now + timedelta(hours=1)) == 1
    assert check(now + timedelta(hours=2)) == 0
