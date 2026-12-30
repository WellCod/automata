"""Canais de conversa (ADR-0044): cadastro, webhook assinado e resposta do agente."""

import hashlib
import hmac
import json
import os
import time
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from threading import get_ident
from typing import Any
from uuid import UUID

import httpx
import pytest
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.fake_models import FixedReplyModel

REPLY = "Seu pedido sai amanhã."
WA = {
    "access_token": "token-wa",
    "phone_number_id": "1234567890",
    "app_secret": "segredo-do-app",
    "verify_token": "verifica-123",
}
SLACK = {"bot_token": "xoxb-teste", "signing_secret": "segredo-slack"}


class FakeProviders:
    """Graph API e Slack Web API falsos: guardam o que o canal mandou."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, Any]]] = []
        self.fail_status: int | None = None
        self.fail_code = 131047

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        self.sent.append((str(request.url), body))
        if self.fail_status:
            return httpx.Response(
                self.fail_status,
                json={"error": {"code": self.fail_code, "message": "detalhe privado do provedor"}},
            )
        if "graph.facebook.com" in str(request.url):
            return httpx.Response(200, json={"messages": [{"id": f"wamid.{uuid.uuid4().hex}"}]})
        # ts único por envio, como o Slack: o id externo da mensagem é único no canal
        return httpx.Response(200, json={"ok": True, "ts": f"1700000000.{len(self.sent):06d}"})


@pytest.fixture(scope="module")
def db_url() -> Generator[str]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        os.environ["DATABASE_URL"] = url
        os.environ.setdefault("JWT_PRIVATE_KEY", "x")
        os.environ.setdefault("JWT_PUBLIC_KEY", "x")
        os.environ.setdefault("MCP_SECRETS_KEY", Fernet.generate_key().decode())
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        yield url
        os.environ.pop("DATABASE_URL", None)
        get_settings.cache_clear()


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeProviders:
    from app.channels import providers

    fake = FakeProviders()
    transport = httpx.MockTransport(fake.handler)
    monkeypatch.setattr(providers, "_http", lambda: httpx.Client(transport=transport))
    return fake


@pytest.fixture
def client(
    db_url: str, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient]:
    import app.agents.factory as factory
    from app.main import create_app

    model = FixedReplyModel(id="claude-haiku-4-5", reply=REPLY, tokens=20)
    monkeypatch.setattr(factory, "resolve_model", lambda *a, **k: model)
    app = create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)
    with TestClient(app) as c:
        yield c


def _agent(client: TestClient, name: str, publish: bool = True) -> str:
    config_id = str(
        client.post(
            "/api/v1/configs", json={"name": name, "description": f"Use para {name}"}
        ).json()["id"]
    )
    client.put(
        f"/api/v1/configs/{config_id}/draft",
        json={
            "name": name,
            "description": f"Use para {name}",
            "payload": {"model_id": "claude-haiku-4-5"},
        },
    ).raise_for_status()
    if publish:
        client.post(f"/api/v1/configs/{config_id}/publish").raise_for_status()
    return config_id


def _channel(client: TestClient, kind: str, config_id: str, creds: dict[str, str]) -> str:
    resp = client.post(
        "/api/v1/channels",
        json={
            "kind": kind,
            "name": f"canal {kind}",
            "config_id": config_id,
            "credentials": creds,
            # o aviso de primeiro contato tem teste próprio (test_canais_aviso_e_saida.py)
            "welcome_message": "",
        },
    )
    assert resp.status_code == 201, resp.text
    return str(resp.json()["id"])


def _wa_body(sender: str, text: str | None, msg_id: str | None = None) -> bytes:
    message: dict[str, Any] = {"from": sender, "id": msg_id or f"wamid.{uuid.uuid4().hex}"}
    if text is None:
        message["type"] = "image"
        message["image"] = {"id": "m1"}
    else:
        message["type"] = "text"
        message["text"] = {"body": text}
    payload = {"entry": [{"changes": [{"value": {"messages": [message]}}]}]}
    return json.dumps(payload).encode()


def _wa_post(client: TestClient, channel: str, body: bytes, secret: str = WA["app_secret"]) -> Any:
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        f"/hooks/channels/{channel}",
        content=body,
        headers={"X-Hub-Signature-256": f"sha256={sig}", "Content-Type": "application/json"},
    )


def _slack_post(client: TestClient, channel: str, payload: dict[str, Any], age: int = 0) -> Any:
    body = json.dumps(payload).encode()
    ts = str(int(time.time()) - age)
    sig = hmac.new(
        SLACK["signing_secret"].encode(), b"v0:" + ts.encode() + b":" + body, hashlib.sha256
    ).hexdigest()
    return client.post(
        f"/hooks/channels/{channel}",
        content=body,
        headers={
            "X-Slack-Request-Timestamp": ts,
            "X-Slack-Signature": f"v0={sig}",
            "Content-Type": "application/json",
        },
    )


def _runs(config_id: str) -> list[tuple[str | None, str | None]]:
    from app.db import get_engine
    from app.models.run import AgentRun

    with Session(get_engine()) as session:
        rows = session.execute(
            select(AgentRun.session_id, AgentRun.user_id).where(
                AgentRun.agent_config_id == uuid.UUID(config_id)
            )
        ).all()
    return [(s, u) for s, u in rows]


def test_cadastro_confere_credencial_e_agente_publicado(client: TestClient) -> None:
    agent = _agent(client, "cadastro")
    draft_only = _agent(client, "só rascunho", publish=False)
    missing = client.post(
        "/api/v1/channels",
        json={
            "kind": "whatsapp",
            "name": "x",
            "config_id": agent,
            "credentials": {"access_token": "t"},
        },
    )
    assert missing.status_code == 422
    assert "phone_number_id" in missing.json()["detail"]
    unpublished = client.post(
        "/api/v1/channels",
        json={"kind": "slack", "name": "x", "config_id": draft_only, "credentials": SLACK},
    )
    assert unpublished.status_code == 422

    channel = _channel(client, "whatsapp", agent, WA)
    listed = client.get("/api/v1/channels").json()
    mine = next(c for c in listed if c["id"] == channel)
    assert mine["webhook_path"] == f"/hooks/channels/{channel}"
    assert mine["credential_fields"] == sorted(WA)
    assert "token-wa" not in json.dumps(listed)

    update = {
        "name": "renomeado",
        "config_id": agent,
        "enabled": True,
        "handoff_enabled": False,
        "handoff_keywords": ["Pessoa"],
        "handoff_message": "Já te passo.",
    }
    resp = client.put(f"/api/v1/channels/{channel}", json=update)
    assert resp.status_code == 200, resp.text
    assert resp.json()["handoff_keywords"] == ["pessoa"]
    assert resp.json()["credential_fields"] == sorted(WA)


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_limite_do_webhook_roda_fora_do_loop(method: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.routers import channel_hooks

    threads: dict[str, int] = {}

    def known_client_ip(_request: Request) -> str:
        threads["request"] = get_ident()
        return "192.0.2.1"

    class Limiter:
        def check(self, key: str, limit: int) -> None:
            assert key == "channel-hook:192.0.2.1"
            assert limit == channel_hooks.PER_IP_LIMIT
            threads["check"] = get_ident()

    monkeypatch.setattr(channel_hooks, "known_client_ip", known_client_ip)
    monkeypatch.setattr(channel_hooks, "_channel", lambda _channel_id: None)
    app = FastAPI()
    app.state.rate_limiter = Limiter()
    app.include_router(channel_hooks.router)

    response = TestClient(app).request(method, f"/hooks/channels/{uuid.uuid4()}")
    assert response.status_code == 404
    assert threads["request"] != threads["check"]


def test_verificacao_do_webhook_do_whatsapp(client: TestClient) -> None:
    channel = _channel(client, "whatsapp", _agent(client, "verificação"), WA)
    ok = client.get(
        f"/hooks/channels/{channel}",
        params={"hub.mode": "subscribe", "hub.verify_token": "verifica-123", "hub.challenge": "42"},
    )
    assert ok.status_code == 200 and ok.text == "42"
    wrong = client.get(
        f"/hooks/channels/{channel}",
        params={"hub.mode": "subscribe", "hub.verify_token": "outro", "hub.challenge": "42"},
    )
    assert wrong.status_code == 403
    assert client.get(f"/hooks/channels/{uuid.uuid4()}").status_code == 404


def test_mensagem_do_whatsapp_vira_run_e_resposta(client: TestClient, fake: FakeProviders) -> None:
    agent = _agent(client, "whatsapp")
    channel = _channel(client, "whatsapp", agent, WA)
    body = _wa_body("5511999990000", "Quando chega meu pedido?", "wamid.A1")

    assert _wa_post(client, channel, body, secret="errado").status_code == 401
    assert fake.sent == []
    assert _wa_post(client, channel, body).status_code == 200

    (url, sent) = fake.sent[-1]
    assert url.endswith("/1234567890/messages")
    assert sent["to"] == "5511999990000" and sent["text"]["body"] == REPLY
    ((session_id, user_id),) = _runs(agent)
    assert user_id == "whatsapp:5511999990000"

    # o provedor reenvia a mesma mensagem: o agente não roda de novo
    assert _wa_post(client, channel, body).status_code == 200
    assert len(_runs(agent)) == 1

    # a segunda mensagem da pessoa cai na mesma sessão
    _wa_post(client, channel, _wa_body("5511999990000", "E o rastreio?"))
    assert {s for s, _ in _runs(agent)} == {session_id}


@pytest.mark.parametrize("kind", ["whatsapp", "slack"])
def test_erro_do_modelo_nao_sai_como_resposta(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """O Agno devolve o erro do provedor como texto do run, com modelo e detalhe interno."""
    import app.agents.factory as factory
    from app.channels.service import FAILED

    class BrokenModel(FixedReplyModel):
        async def ainvoke(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("claude-haiku-4-5 fora do ar em http://interno:9000")

    monkeypatch.setattr(factory, "resolve_model", lambda *a, **k: BrokenModel(id="m", reply=""))
    agent = _agent(client, f"modelo caído {kind}")
    channel = _channel(client, kind, agent, WA if kind == "whatsapp" else SLACK)
    if kind == "whatsapp":
        _wa_post(client, channel, _wa_body("5511955550000", "Oi")).raise_for_status()
    else:
        event = {"type": "message", "channel_type": "im", "channel": "D9", "user": "U9"}
        event |= {"text": "Oi", "ts": "1700000099.000001"}
        payload = {"type": "event_callback", "event_id": "EvErro", "event": event}
        _slack_post(client, channel, payload).raise_for_status()
    texts = [body.get("text") for _, body in fake.sent]
    assert [t["body"] if isinstance(t, dict) else t for t in texts] == [FAILED]


def test_mensagem_que_nao_e_texto_recebe_aviso(client: TestClient, fake: FakeProviders) -> None:
    agent = _agent(client, "não texto")
    channel = _channel(client, "whatsapp", agent, WA)
    _wa_post(client, channel, _wa_body("5511888880000", None))
    assert fake.sent[-1][1]["text"]["body"].startswith("Por enquanto eu só entendo")
    assert _runs(agent) == []


def test_envio_recusado_fica_registrado(client: TestClient, fake: FakeProviders) -> None:
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    agent = _agent(client, "envio recusado")
    channel = _channel(client, "whatsapp", agent, WA)
    fake.fail_status = 400
    _wa_post(client, channel, _wa_body("5511777770000", "oi"))
    with Session(get_engine()) as session:
        out = session.scalars(
            select(ChannelMessage).where(
                ChannelMessage.channel_id == uuid.UUID(channel), ChannelMessage.direction == "out"
            )
        ).one()
    assert out.status == "failed"
    assert out.error == "WhatsApp recusou (400, código 131047). A janela de 24 horas está fechada."
    assert "detalhe privado do provedor" not in out.error


def test_slack_responde_na_thread_e_ignora_bot(client: TestClient, fake: FakeProviders) -> None:
    agent = _agent(client, "slack")
    channel = _channel(client, "slack", agent, SLACK)
    challenge = _slack_post(client, channel, {"type": "url_verification", "challenge": "c-1"})
    assert challenge.json() == {"challenge": "c-1"}

    event = {
        "type": "event_callback",
        "event_id": "Ev1",
        "event": {
            "type": "app_mention",
            "user": "U1",
            "text": "<@B1> qual o prazo?",
            "channel": "C1",
            "ts": "1700000000.000100",
        },
    }
    assert _slack_post(client, channel, event).status_code == 200
    (url, sent) = fake.sent[-1]
    assert url.endswith("/chat.postMessage")
    assert sent == {"channel": "C1", "thread_ts": "1700000000.000100", "text": REPLY}
    assert _runs(agent)[0][1] == "slack:U1"

    duplicate = {**event, "event_id": "EvOther", "event": {**event["event"], "type": "message"}}
    assert _slack_post(client, channel, duplicate).status_code == 200
    assert len(_runs(agent)) == 1

    bot = {**event, "event_id": "Ev2", "event": {**event["event"], "bot_id": "B1"}}
    _slack_post(client, channel, bot)
    assert len(_runs(agent)) == 1
    assert _slack_post(client, channel, {**event, "event_id": "Ev3"}, age=900).status_code == 401


def test_canal_desligado_responde_404(client: TestClient) -> None:
    agent = _agent(client, "desligado")
    channel = _channel(client, "whatsapp", agent, WA)
    client.put(
        f"/api/v1/channels/{channel}",
        json={
            "name": "x",
            "config_id": agent,
            "enabled": False,
            "handoff_enabled": True,
            "handoff_keywords": ["atendente"],
            "handoff_message": "Já te passo.",
        },
    ).raise_for_status()
    assert _wa_post(client, channel, _wa_body("5511666660000", "oi")).status_code == 404
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    with Session(get_engine()) as session:
        count = session.scalar(
            select(func.count(ChannelMessage.id)).where(
                ChannelMessage.channel_id == uuid.UUID(channel)
            )
        )
    assert count == 0


def _conversation(channel: str) -> dict[str, Any]:
    from app.db import get_engine
    from app.models.channel import ChannelConversation

    with Session(get_engine()) as session:
        conv = session.scalars(
            select(ChannelConversation).where(ChannelConversation.channel_id == uuid.UUID(channel))
        ).one()
        return {"id": str(conv.id), "status": conv.status, "reason": conv.handoff_reason}


def test_palavra_do_cliente_passa_para_atendente(client: TestClient, fake: FakeProviders) -> None:
    agent = _agent(client, "palavra")
    channel = _channel(client, "whatsapp", agent, WA)
    _wa_post(client, channel, _wa_body("5511555550000", "Quero falar com um ATENDENTE, por favor"))
    assert _runs(agent) == []
    assert fake.sent[-1][1]["text"]["body"].startswith("Vou te passar para uma pessoa")
    conv = _conversation(channel)
    assert conv["status"] == "human" and conv["reason"] == "pedido do cliente"

    # com a pessoa atendendo, o agente não responde
    sent = len(fake.sent)
    _wa_post(client, channel, _wa_body("5511555550000", "alô?"))
    assert _runs(agent) == [] and len(fake.sent) == sent


def test_agente_transfere_pela_tool(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.agents.factory as factory
    from tests.fake_models import ToolCallingModel, tool_args

    model = ToolCallingModel(
        id="claude-haiku-4-5",
        tool_name="transferir_para_atendente",
        tool_args=tool_args(motivo="reembolso acima do limite"),
    )
    monkeypatch.setattr(factory, "resolve_model", lambda *a, **k: model)
    agent = _agent(client, "tool de passagem")
    channel = _channel(client, "whatsapp", agent, WA)
    _wa_post(client, channel, _wa_body("5511444440000", "Quero meu dinheiro de volta"))
    conv = _conversation(channel)
    assert conv["status"] == "human" and conv["reason"] == "reembolso acima do limite"
    bodies = [s[1]["text"]["body"] for s in fake.sent]
    assert bodies[-1].startswith("Vou te passar para uma pessoa")


def test_run_pausado_passa_para_atendente(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service

    class Paused:
        tools: list[Any] = []

        async def arun(self, *args: Any, **kwargs: Any) -> Any:
            return RunOutput(content="", status=RunStatus.paused, run_id="r-pausado")

    monkeypatch.setattr(service, "_responder", lambda *a: Paused())
    agent = _agent(client, "pausado")
    channel = _channel(client, "whatsapp", agent, WA)
    _wa_post(client, channel, _wa_body("5511333330000", "Cancela meu pedido"))
    conv = _conversation(channel)
    assert conv["status"] == "human" and conv["reason"] == "confirmação de tool pendente"


def test_atendente_assume_responde_devolve_e_encerra(
    client: TestClient, fake: FakeProviders
) -> None:
    agent = _agent(client, "atendente")
    channel = _channel(client, "whatsapp", agent, WA)
    _wa_post(client, channel, _wa_body("5511222220000", "oi"))
    conv = _conversation(channel)["id"]

    early = client.post(f"/api/v1/conversations/{conv}/reply", json={"text": "Olá!"})
    assert early.status_code == 409
    taken = client.post(f"/api/v1/conversations/{conv}/take").json()
    assert taken["status"] == "human"
    listed = client.get("/api/v1/conversations", params={"status": "human"}).json()
    assert conv in [c["id"] for c in listed]

    replied = client.post(
        f"/api/v1/conversations/{conv}/reply", json={"text": "Sou a Ana, posso ajudar?"}
    )
    assert replied.status_code == 200, replied.text
    assert fake.sent[-1][1] == {
        "messaging_product": "whatsapp",
        "to": "5511222220000",
        "type": "text",
        "text": {"body": "Sou a Ana, posso ajudar?"},
    }
    last = replied.json()["messages"][-1]
    assert last["author"].startswith("attendant:") and last["status"] == "sent"

    runs = len(_runs(agent))
    client.post(f"/api/v1/conversations/{conv}/release").raise_for_status()
    _wa_post(client, channel, _wa_body("5511222220000", "e o prazo?"))
    assert len(_runs(agent)) == runs + 1

    client.post(f"/api/v1/conversations/{conv}/close").raise_for_status()
    _wa_post(client, channel, _wa_body("5511222220000", "voltei"))
    assert _conversation(channel)["status"] == "bot"

    fake.fail_status = 400
    client.post(f"/api/v1/conversations/{conv}/take").raise_for_status()
    refused = client.post(f"/api/v1/conversations/{conv}/reply", json={"text": "fora da janela"})
    assert refused.status_code == 409
    assert "24 horas" in refused.json()["detail"]


def test_titular_exporta_e_apaga_as_conversas(client: TestClient) -> None:
    from app.data_subjects import build_export, erase, inventory

    agent = _agent(client, "titular canal")
    channel = _channel(client, "whatsapp", agent, WA)
    _wa_post(client, channel, _wa_body("5511111110000", "meu CPF é 123.456.789-09"))
    subject = "whatsapp:5511111110000"
    assert inventory(subject)["channel_messages"] >= 2
    exported = build_export(subject)["channel_conversations"]
    assert exported and exported[0]["messages"][0]["direction"] == "in"
    counts = erase(subject)
    assert counts["channel_conversations"] == 1
    assert inventory(subject)["channel_messages"] == 0


def test_resposta_que_chega_depois_da_passagem_nao_sai(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    class Slow:
        tools: list[Any] = []

        async def arun(self, *args: Any, session_id: str, **kwargs: Any) -> Any:
            # enquanto o agente pensa, outra mensagem passa a conversa para uma pessoa
            service.handoff(uuid.UUID(session_id), "pedido do cliente")
            return RunOutput(content="Seu pedido sai amanhã.", status=RunStatus.completed)

    monkeypatch.setattr(service, "_responder", lambda *a: Slow())
    agent = _agent(client, "resposta atrasada")
    channel = _channel(client, "whatsapp", agent, WA)
    _wa_post(client, channel, _wa_body("5511121210000", "meu pedido?"))
    assert all(s[1]["text"]["body"] != "Seu pedido sai amanhã." for s in fake.sent)
    with Session(get_engine()) as session:
        late = session.scalars(
            select(ChannelMessage).where(
                ChannelMessage.channel_id == uuid.UUID(channel), ChannelMessage.author == "agent"
            )
        ).one()
    assert late.status == "ignored" and late.text == "Seu pedido sai amanhã."


# --- Fase 52: aviso, saída, remetente e assinatura (ADR-0045) -------------------------


def _with_welcome(client: TestClient, channel: str, agent: str) -> None:
    from app.models.channel import DEFAULT_EXIT_KEYWORDS, DEFAULT_WELCOME_MESSAGE

    client.put(
        f"/api/v1/channels/{channel}",
        json={
            "name": "com aviso",
            "config_id": agent,
            "enabled": True,
            "handoff_enabled": True,
            "handoff_keywords": ["atendente"],
            "handoff_message": "Já te passo.",
            "welcome_message": DEFAULT_WELCOME_MESSAGE,
            "exit_keywords": DEFAULT_EXIT_KEYWORDS,
        },
    ).raise_for_status()


def test_primeira_mensagem_recebe_o_aviso_uma_vez(client: TestClient, fake: FakeProviders) -> None:
    from app.models.channel import DEFAULT_WELCOME_MESSAGE

    agent = _agent(client, "aviso")
    channel = _channel(client, "whatsapp", agent, WA)
    _with_welcome(client, channel, agent)

    _wa_post(client, channel, _wa_body("5511333330000", "oi")).raise_for_status()
    bodies = [s[1]["text"]["body"] for s in fake.sent]
    assert bodies == [DEFAULT_WELCOME_MESSAGE, REPLY]

    _wa_post(client, channel, _wa_body("5511333330000", "e o prazo?")).raise_for_status()
    assert [s[1]["text"]["body"] for s in fake.sent][2:] == [REPLY]


def test_palavra_de_saida_encerra_e_apaga(client: TestClient, fake: FakeProviders) -> None:
    from sqlalchemy import select

    from app.channels.service import EXIT_MESSAGE
    from app.data_subjects import subject_hash
    from app.db import get_engine
    from app.models.channel import ChannelConversation
    from app.models.data_subject import DataSubjectRequest

    agent = _agent(client, "saída")
    channel = _channel(client, "whatsapp", agent, WA)
    _with_welcome(client, channel, agent)
    sender = "5511444440000"

    # "sair" numa frase é conversa, não pedido de saída
    _wa_post(client, channel, _wa_body(sender, "quero sair do plano")).raise_for_status()
    assert fake.sent[-1][1]["text"]["body"] == REPLY

    _wa_post(client, channel, _wa_body(sender, "SAIR!")).raise_for_status()
    assert fake.sent[-1][1]["text"]["body"] == EXIT_MESSAGE
    with Session(get_engine()) as session:
        left = session.scalars(
            select(ChannelConversation).where(ChannelConversation.user_id == f"whatsapp:{sender}")
        ).all()
        assert left == []
        request = session.scalars(
            select(DataSubjectRequest).where(
                DataSubjectRequest.items.any(subject_hash=subject_hash(f"whatsapp:{sender}"))
            )
        ).one()
        assert (request.kind, request.source, request.status) == ("erase", "channel", "done")
        assert [item.subject for item in request.items] == [None]


def test_thread_do_slack_roda_como_quem_mandou(client: TestClient, fake: FakeProviders) -> None:
    agent = _agent(client, "thread")
    channel = _channel(client, "slack", agent, SLACK)

    def event(event_id: str, user: str) -> dict[str, Any]:
        return {
            "type": "event_callback",
            "event_id": event_id,
            "event": {
                "type": "message",
                "user": user,
                "text": "e agora?",
                "channel": "C9",
                "ts": f"1700000001.{event_id[-1]}",
                "thread_ts": "1700000001.000001",
            },
        }

    _slack_post(client, channel, event("EvT1", "U_ANA")).raise_for_status()
    _slack_post(client, channel, event("EvT2", "U_BIA")).raise_for_status()
    runs = _runs(agent)
    # mesma conversa (sessão da thread), cada run com quem falou (LLM-04)
    assert len({s for s, _ in runs}) == 1
    assert sorted(u for _, u in runs) == ["slack:U_ANA", "slack:U_BIA"]
    # o Agno grava os dois como de quem abriu a thread; o owner lê o texto de ambos
    detail = client.get(f"/api/v1/sessions/{runs[0][0]}").raise_for_status().json()
    assert [turn["message"] for turn in detail["turns"]] == ["e agora?"] * 2


def test_assinatura_fora_do_ascii_e_recusada_sem_500(client: TestClient) -> None:
    channel = _channel(client, "whatsapp", _agent(client, "assinatura"), WA)
    resp = client.post(
        f"/hooks/channels/{channel}",
        content=_wa_body("5511000000000", "oi"),
        headers={
            "x-hub-signature-256": "sha256=ação".encode(),
            "content-type": "application/json",
        },
    )
    assert resp.status_code == 401
    verify = client.get(
        f"/hooks/channels/{channel}",
        params={"hub.mode": "subscribe", "hub.verify_token": "não", "hub.challenge": "1"},
    )
    assert verify.status_code == 403


def test_aviso_de_tool_com_confirmacao_no_canal() -> None:
    from types import SimpleNamespace
    from uuid import uuid4

    from app.routers.channels import ChannelResponse, _with_warnings

    payload = {
        "model_id": "gpt-4o",
        "mcp_servers": [{"server_id": str(uuid4()), "require_confirmation": ["enviar"]}],
    }
    session = SimpleNamespace(get=lambda model, key: SimpleNamespace(payload=payload))
    response = ChannelResponse(
        id=uuid4(),
        kind="whatsapp",
        name="x",
        config_id=uuid4(),
        config_name="x",
        enabled=True,
        handoff_enabled=True,
        handoff_keywords=[],
        handoff_message="x",
        welcome_message="",
        exit_keywords=[],
        webhook_path="/x",
        credential_fields=[],
        created_at=datetime.now(UTC),
    )
    config = SimpleNamespace(current_version_id=uuid4())
    out = _with_warnings(response, session, config)  # type: ignore[arg-type]
    assert out.warnings and "confirmação humana" in out.warnings[0]


def test_mensagem_sem_resposta_no_deploy_e_retomada(
    client: TestClient, fake: FakeProviders
) -> None:
    import asyncio
    from datetime import timedelta

    from sqlalchemy import select

    from app.channels.service import retry_stuck
    from app.db import get_engine
    from app.models.channel import ChannelConversation, ChannelMessage

    agent = _agent(client, "deploy")
    channel = _channel(client, "whatsapp", agent, WA)
    _wa_post(client, channel, _wa_body("5511777779999", "primeira")).raise_for_status()
    fake.sent.clear()
    # como se o processo tivesse caído entre o 200 ao provedor e a resposta (OPS-07)
    with Session(get_engine()) as session:
        conv = session.scalars(
            select(ChannelConversation).where(
                ChannelConversation.user_id == "whatsapp:5511777779999",
                ChannelConversation.channel_id == uuid.UUID(channel),
            )
        ).one()
        stuck = ChannelMessage(
            channel_id=conv.channel_id,
            conversation_id=conv.id,
            external_id="wamid.preso",
            direction="in",
            author="customer",
            text="ficou sem resposta",
            status="received",
            meta={"reply_to": {"to": "5511777779999"}, "sender": "whatsapp:5511777779999"},
            created_at=datetime.now(UTC) - timedelta(minutes=5),
        )
        old = ChannelMessage(
            channel_id=conv.channel_id,
            conversation_id=conv.id,
            external_id="wamid.velho",
            direction="in",
            author="customer",
            text="de ontem",
            status="received",
            meta={},
            created_at=datetime.now(UTC) - timedelta(hours=3),
        )
        session.add_all([stuck, old])
        session.commit()
        stuck_id, old_id = stuck.id, old.id

    # outras conversas do módulo podem ter mensagem parada também: conta a desta
    assert asyncio.run(retry_stuck()) >= 1
    assert ("5511777779999", REPLY) in [
        (s[1].get("to"), s[1].get("text", {}).get("body")) for s in fake.sent
    ]
    sent = len(fake.sent)
    # a segunda rodada não responde de novo
    asyncio.run(retry_stuck())
    assert all(s[1].get("to") != "5511777779999" for s in fake.sent[sent:])
    with Session(get_engine()) as session:
        assert session.get(ChannelMessage, stuck_id).status == "answered"  # type: ignore[union-attr]
        assert session.get(ChannelMessage, old_id).status == "failed"  # type: ignore[union-attr]


def _backdate(external_id: str, minutes: int = 5) -> uuid.UUID:
    """Envelhece a mensagem recebida para a retomada de mensagem presa enxergá-la."""
    from datetime import timedelta

    from app.db import get_engine
    from app.models.channel import ChannelMessage

    with Session(get_engine()) as session:
        message = session.scalars(
            select(ChannelMessage).where(ChannelMessage.external_id == external_id)
        ).one()
        message.created_at = datetime.now(UTC) - timedelta(minutes=minutes)
        session.commit()
        return message.id


def _message_status(message_id: uuid.UUID) -> str:
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    with Session(get_engine()) as session:
        return session.get(ChannelMessage, message_id).status  # type: ignore[union-attr]


def test_mensagem_respondida_nao_e_respondida_de_novo_pela_retomada(
    client: TestClient, fake: FakeProviders
) -> None:
    import asyncio

    from app.channels.service import retry_stuck

    channel = _channel(client, "whatsapp", _agent(client, "sem repetir"), WA)
    _wa_post(client, channel, _wa_body("5511900010001", "oi", "wamid.respondida"))
    answered = _backdate("wamid.respondida")
    assert _message_status(answered) == "answered"

    fake.sent.clear()
    asyncio.run(retry_stuck())
    assert all(s[1].get("to") != "5511900010001" for s in fake.sent)


def test_mensagem_que_esperava_atendente_nao_vai_ao_agente_ao_devolver(
    client: TestClient, fake: FakeProviders
) -> None:
    import asyncio

    from app.channels.service import handoff, retry_stuck
    from app.db import get_engine
    from app.models.channel import ChannelConversation

    channel = _channel(client, "whatsapp", _agent(client, "devolver"), WA)
    _wa_post(client, channel, _wa_body("5511900010002", "oi", "wamid.antes"))
    with Session(get_engine()) as session:
        conversation_id = session.scalars(
            select(ChannelConversation.id).where(
                ChannelConversation.user_id == "whatsapp:5511900010002"
            )
        ).one()
    assert handoff(conversation_id, "teste")
    _wa_post(client, channel, _wa_body("5511900010002", "ainda aí?", "wamid.com-pessoa"))
    waiting = _backdate("wamid.com-pessoa")
    assert _message_status(waiting) == "attendant"

    # o atendente devolve a conversa ao agente
    with Session(get_engine()) as session:
        conversation = session.get(ChannelConversation, conversation_id)
        conversation.status = "bot"  # type: ignore[union-attr]
        session.commit()
    fake.sent.clear()
    asyncio.run(retry_stuck())
    assert all(s[1].get("to") != "5511900010002" for s in fake.sent)


def test_limite_diario_grava_o_motivo_certo(client: TestClient, fake: FakeProviders) -> None:
    import asyncio

    from fastapi import HTTPException

    from app.channels import providers, service

    class DailyLimitReached:
        """Limitador que só recusa a conta diária."""

        def check(self, key: str, limit: int, window: int = 60) -> None:
            if key.startswith("channel-day:"):
                raise HTTPException(status_code=429)

    channel = _channel(client, "whatsapp", _agent(client, "limite diário"), WA)
    inbound = providers.Inbound(
        sender="5511900010003",
        text="oi",
        external_id="wamid.diario",
        conversation_key="5511900010003",
        reply_to={"to": "5511900010003"},
    )
    asyncio.run(service.handle(uuid.UUID(channel), [inbound], limiter=DailyLimitReached()))

    from app.db import get_engine
    from app.models.channel import ChannelMessage

    with Session(get_engine()) as session:
        message = session.scalars(
            select(ChannelMessage).where(ChannelMessage.external_id == "wamid.diario")
        ).one()
    assert message.status == "ignored"
    assert message.error == "limite por dia"


def test_participante_do_slack_exporta_e_apaga_apenas_suas_mensagens(
    client: TestClient,
    fake: FakeProviders,
) -> None:
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.channels.subject import export
    from app.db import get_engine
    from app.models.channel import ChannelConversation, ChannelMessage

    agent = _agent(client, "thread-privacidade")
    channel = _channel(client, "slack", agent, SLACK)

    def send(index: int, user: str, text: str) -> None:
        _slack_post(
            client,
            channel,
            {
                "type": "event_callback",
                "event_id": f"EvPriv{index}",
                "event": {
                    "type": "message",
                    "user": user,
                    "text": text,
                    "channel": "C_PRIVA",
                    "ts": f"1700000001.{index + 1:06d}",
                    "thread_ts": "1700000001.000001",
                },
            },
        ).raise_for_status()

    with Session(get_engine()) as session:
        from app.models.channel import Channel

        row = session.get(Channel, UUID(channel))
        assert row is not None
        row.exit_keywords = ["sair"]
        session.commit()

    send(0, "U_DONA", "mensagem da dona")
    send(1, "U_VISITA", "mensagem da visita")
    with Session(get_engine()) as session:
        messages = export(session, "slack:U_VISITA")[0]["messages"]
        assert [m["text"] for m in messages if m["direction"] == "in"] == ["mensagem da visita"]

    send(2, "U_VISITA", "sair")
    with Session(get_engine()) as session:
        conversation = session.scalars(
            select(ChannelConversation).where(ChannelConversation.channel_id == UUID(channel))
        ).one()
        assert conversation.status == "bot"
        inbound = list(
            session.scalars(
                select(ChannelMessage.text).where(
                    ChannelMessage.conversation_id == conversation.id,
                    ChannelMessage.direction == "in",
                )
            )
        )
        assert inbound == ["mensagem da dona"]
        assert export(session, "slack:U_VISITA") == []


def test_mensagem_em_processamento_aguarda_prazo_de_retomada(
    client: TestClient,
) -> None:
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.channels import service
    from app.db import get_engine
    from app.models.channel import ChannelConversation, ChannelMessage

    channel = _channel(client, "slack", _agent(client, "processamento"), SLACK)
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        conv = ChannelConversation(
            channel_id=UUID(channel),
            external_id="thread-prazo",
            user_id="slack:U_TESTE",
            status="bot",
        )
        session.add(conv)
        session.flush()
        row = ChannelMessage(
            conversation_id=conv.id,
            channel_id=UUID(channel),
            direction="in",
            author="customer",
            text="mensagem fictícia",
            status=service.PROCESSING,
            created_at=now - timedelta(minutes=5),
            meta={"processing_since": now.timestamp(), "sender": "slack:U_TESTE"},
        )
        session.add(row)
        session.flush()
        message_id = row.id
        session.commit()

    assert message_id not in service._claim_stuck(now + timedelta(seconds=30))
    assert message_id in service._claim_stuck(
        now + service.PROCESSING_EXPIRES + timedelta(seconds=1)
    )
    with Session(get_engine()) as session:
        current = session.scalar(
            select(ChannelMessage.status).where(ChannelMessage.id == message_id)
        )
        assert current == service.RETRYING


@pytest.mark.asyncio
async def test_cancelamento_aguarda_fim_do_modelo_antes_da_exclusao(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    from types import SimpleNamespace
    from uuid import uuid4

    from app.channels import service

    entered = asyncio.Event()
    cancelled = asyncio.Event()
    finishing = asyncio.Event()

    async def respond(*args: Any, **kwargs: Any) -> None:
        entered.set()
        await finishing.wait()
        cancelled.set()

    async def cancel(_run_id: str) -> bool:
        finishing.set()
        return True

    status = service.PROCESSING
    monkeypatch.setattr(service, "_message_status", lambda _message_id: status)
    monkeypatch.setattr(service, "acancel_run", cancel)
    saved = service.Saved(uuid4(), "slack:U_DEMO", "bot", uuid4())
    task = asyncio.create_task(
        service._run_message(
            SimpleNamespace(arun=respond), saved, "oi", str(saved.conversation_id), saved.user_id
        )
    )
    await asyncio.wait_for(entered.wait(), 2)
    status = service.CANCEL_REQUESTED
    assert await asyncio.wait_for(task, 2) is None
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_exclusao_em_andamento_impede_inicio_de_mensagem_da_fila(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from threading import Event
    from types import SimpleNamespace

    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app import data_subjects
    from app.channels import providers, service
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    channel_id = UUID(_channel(client, "slack", _agent(client, "fila de exclusão"), SLACK))
    subject = providers.user_id("slack", "U_EXCLUSAO")
    started = Event()
    release = Event()
    acknowledged: list[str] = []
    real_erase = data_subjects.erase

    def erase_in_background(user_id: str) -> dict[str, int]:
        started.set()
        if not release.wait(10):
            raise RuntimeError("o teste não liberou a exclusão")
        return real_erase(user_id)

    async def reply(_text: str, *, user_id: str, **_kwargs: Any) -> Any:
        acknowledged.append(user_id)
        return RunOutput(content="", status=RunStatus.completed)

    def inbound(index: int, sender: str = "U_EXCLUSAO") -> providers.Inbound:
        return providers.Inbound(
            external_id=f"mensagem-ficticia-{index}",
            conversation_key=f"thread-{sender}",
            sender=sender,
            text="mensagem fictícia",
            reply_to={},
        )

    monkeypatch.setattr(data_subjects, "erase", erase_in_background)
    monkeypatch.setattr(service, "_responder", lambda *_args: SimpleNamespace(arun=reply, tools=[]))

    saved = service._save_inbound(channel_id, "slack", inbound(1))
    assert saved is not None
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        queued = session.get(ChannelMessage, saved.message_id)
        assert queued is not None
        queued.created_at = now - timedelta(minutes=5)
        session.commit()
        request_id = data_subjects.new_erase_request(
            session, subject, "titular-ficticio", "channel"
        )

    erasing = asyncio.create_task(asyncio.to_thread(data_subjects.run_erase, request_id, subject))
    try:
        assert await asyncio.to_thread(started.wait, 5)
        await service.retry_stuck(now)
        await service.handle(channel_id, [inbound(2), inbound(3, "U_OUTRO")])
        assert acknowledged == [providers.user_id("slack", "U_OUTRO")]
        with Session(get_engine()) as session:
            assert (
                session.scalar(
                    select(ChannelMessage.id).where(
                        ChannelMessage.channel_id == channel_id,
                        ChannelMessage.external_id == "mensagem-ficticia-2",
                    )
                )
                is None
            )
    finally:
        release.set()
        await asyncio.wait_for(erasing, 10)

    with Session(get_engine()) as session:
        assert session.get(ChannelMessage, saved.message_id) is None
    await service.handle(channel_id, [inbound(4)])
    assert acknowledged == [providers.user_id("slack", "U_OUTRO"), subject]


@pytest.mark.asyncio
async def test_exclusao_iniciada_durante_montagem_impede_chamada_ao_modelo(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from threading import Event
    from types import SimpleNamespace

    from sqlalchemy.orm import Session

    from app import data_subjects
    from app.channels import providers, service
    from app.db import get_engine

    channel_id = UUID(_channel(client, "slack", _agent(client, "montagem concorrente"), SLACK))
    inbound = providers.Inbound(
        external_id="montagem-mensagem-ficticia",
        conversation_key="montagem-conversa-ficticia",
        sender="U_MONTAGEM",
        text="mensagem fictícia",
        reply_to={},
    )
    subject = providers.user_id("slack", inbound.sender)
    saved = service._save_inbound(channel_id, "slack", inbound)
    assert saved is not None
    building = Event()
    release = Event()
    model_called = asyncio.Event()

    async def reply(*_args: Any, **_kwargs: Any) -> Any:
        model_called.set()
        return RunOutput(content="", status=RunStatus.completed)

    def build(*_args: Any) -> Any:
        building.set()
        if not release.wait(10):
            raise RuntimeError("o teste não liberou a montagem")
        return SimpleNamespace(arun=reply, tools=[])

    monkeypatch.setattr(service, "_responder", build)
    context = service._load(channel_id)
    assert context is not None
    channel, config = context
    answering = asyncio.create_task(service.answer(channel, config, saved, inbound.text, {}))
    request_id = None
    try:
        assert await asyncio.to_thread(building.wait, 5)
        assert service._message_status(saved.message_id) == service.PROCESSING
        with Session(get_engine()) as session:
            request_id = data_subjects.new_erase_request(
                session, subject, "titular-ficticio", "channel"
            )
        release.set()
        await asyncio.wait_for(answering, 10)
        assert not model_called.is_set()
        assert service._message_status(saved.message_id) == "cancelled"
    finally:
        release.set()
        await asyncio.wait_for(answering, 10)
        if request_id is not None:
            await asyncio.to_thread(data_subjects.run_erase, request_id, subject)

    assert service._message_status(saved.message_id) is None


@pytest.mark.asyncio
async def test_retomada_nao_assume_mensagem_com_worker_montando_agente(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from threading import Event
    from types import SimpleNamespace

    from app.channels import providers, service
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    channel_id = UUID(_channel(client, "slack", _agent(client, "retomada concorrente"), SLACK))
    inbound = providers.Inbound(
        external_id="retomada-em-montagem",
        conversation_key="thread-retomada-em-montagem",
        sender="U_RETOMADA",
        text="mensagem fictícia",
        reply_to={},
    )
    saved = service._save_inbound(channel_id, "slack", inbound)
    context = service._load(channel_id)
    assert saved is not None and context is not None
    channel, config = context
    building = Event()
    release = Event()
    builds = 0
    runs = 0

    async def reply(*_args: Any, **_kwargs: Any) -> Any:
        nonlocal runs
        runs += 1
        return RunOutput(content="", status=RunStatus.completed)

    def build(*_args: Any) -> Any:
        nonlocal builds
        builds += 1
        building.set()
        assert release.wait(10)
        return SimpleNamespace(arun=reply, tools=[])

    monkeypatch.setattr(service, "_responder", build)
    answering = asyncio.create_task(service.answer(channel, config, saved, inbound.text, {}))
    try:
        assert await asyncio.to_thread(building.wait, 5)
        expired_at = datetime.now(UTC) + service.PROCESSING_EXPIRES + timedelta(seconds=1)
        claimed = await asyncio.to_thread(service._claim_stuck, expired_at)
        assert saved.message_id not in claimed
        assert service._message_status(saved.message_id) == service.PROCESSING
    finally:
        release.set()
        await asyncio.wait_for(answering, 10)
    assert (builds, runs) == (1, 1)
    with Session(get_engine()) as session:
        row = session.get(ChannelMessage, saved.message_id)
        assert row is not None and row.status == service.ANSWERED
        assert row.meta and row.meta["model_started"] is True
        # Representa um worker encerrado após a admissão, sem concluir a mensagem.
        row.status = service.PROCESSING
        session.commit()
    assert saved.message_id not in await asyncio.to_thread(service._claim_stuck, expired_at)
    assert service._message_status(saved.message_id) == "failed"


@pytest.mark.asyncio
@pytest.mark.parametrize("expires", [False, True], ids=["aguarda", "prazo-vencido"])
async def test_exclusao_aguarda_gravacao_tardia_do_worker(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, expires: bool
) -> None:
    import asyncio
    from threading import Event

    from agno.models.response import ModelResponse
    from sqlalchemy import Connection

    from app import data_subjects
    from app.agents import factory
    from app.channels import locks, providers, service
    from app.db import get_engine
    from app.models.channel import ChannelMessage
    from app.models.data_subject import DataSubjectRequest

    channel_id = UUID(_channel(client, "slack", _agent(client, "gravação tardia"), SLACK))
    inbound = providers.Inbound(
        external_id="gravacao-ficticia-tardia",
        conversation_key="thread-gravacao-tardia",
        sender="U_ERASE_LATE",
        text="mensagem fictícia",
        reply_to={},
    )
    saved = service._save_inbound(channel_id, "slack", inbound)
    context = service._load(channel_id)
    assert saved is not None and context is not None
    channel, config = context
    entered = asyncio.Event()
    release = asyncio.Event()
    cancellation_requested = asyncio.Event()
    erase_waiting = Event()
    stored: list[UUID] = []
    wait_for_work = locks.wait_for_channel_work
    cancel_run = service.acancel_run

    def wait_for_worker(conn: Connection, user_id: str) -> None:
        erase_waiting.set()
        wait_for_work(conn, user_id)

    class SlowReply(FixedReplyModel):
        async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
            entered.set()
            # A gravação tardia ocorre antes de devolver a resposta ao Agno.
            await release.wait()
            stored.append(
                await asyncio.to_thread(
                    service.record_outbound,
                    channel_id,
                    saved.conversation_id,
                    "agent",
                    "resposta fictícia tardia",
                    status="ignored",
                    sender_id=saved.user_id,
                )
            )
            return await super().ainvoke(*args, **kwargs)

    async def cancel(run_id: str) -> bool:
        assert run_id == str(saved.message_id)
        assert await cancel_run(run_id)
        cancellation_requested.set()
        return True

    monkeypatch.setattr(locks, "wait_for_channel_work", wait_for_worker)
    if expires:
        monkeypatch.setattr(locks, "ERASE_LOCK_TIMEOUT", "100ms")
    monkeypatch.setattr(service, "acancel_run", cancel)
    monkeypatch.setattr(
        factory, "resolve_model", lambda *_args, **_kwargs: SlowReply(id="claude-haiku-4-5")
    )
    answering = asyncio.create_task(service.answer(channel, config, saved, inbound.text, {}))
    erasing: asyncio.Task[None] | None = None
    try:
        await asyncio.wait_for(entered.wait(), 5)
        with Session(get_engine()) as session:
            request_id = data_subjects.new_erase_request(
                session, saved.user_id, "titular-ficticio", "panel"
            )
        erasing = asyncio.create_task(
            asyncio.to_thread(data_subjects.run_erase, request_id, saved.user_id)
        )
        assert await asyncio.to_thread(erase_waiting.wait, 5)
        await asyncio.wait_for(cancellation_requested.wait(), 5)
        if expires:
            await asyncio.wait_for(asyncio.shield(erasing), 5)
            with Session(get_engine()) as session:
                request = session.get(DataSubjectRequest, request_id)
                assert request is not None and request.status == "failed"
                assert session.get(ChannelMessage, saved.message_id) is not None
        else:
            done, _ = await asyncio.wait({erasing}, timeout=0.3)
            assert not done
        assert service._message_status(saved.message_id) == service.CANCEL_REQUESTED
    finally:
        release.set()
        await asyncio.wait_for(answering, 10)
        if erasing is not None:
            await asyncio.wait_for(erasing, 10)
    assert len(stored) == 1
    if expires:
        with Session(get_engine()) as session:
            request_id = data_subjects.new_erase_request(
                session, saved.user_id, "titular-ficticio", "panel"
            )
        await asyncio.to_thread(data_subjects.run_erase, request_id, saved.user_id)
    with Session(get_engine()) as session:
        request = session.get(DataSubjectRequest, request_id)
        assert request is not None and request.status == "done"
        assert session.get(ChannelMessage, saved.message_id) is None
        assert session.get(ChannelMessage, stored[0]) is None
    assert data_subjects.inventory(saved.user_id)["sessions"] == 0


def _thread_post(
    client: TestClient, channel: str, key: str, index: int, user: str, text: str
) -> None:
    """Mensagem de `user` na thread `key` do Slack."""
    _slack_post(
        client,
        channel,
        {
            "type": "event_callback",
            "event_id": f"Ev{key}{index}",
            "event": {
                "type": "message",
                "user": user,
                "text": text,
                "channel": f"C_{key}",
                "ts": f"1700000001.{index + 1:06d}",
                "thread_ts": "1700000001.000001",
            },
        },
    ).raise_for_status()


def _thread_rows(channel: str) -> tuple[Any, list[Any]]:
    """Conversa do canal e as mensagens dela, em ordem."""
    from app.db import get_engine
    from app.models.channel import ChannelConversation, ChannelMessage

    with Session(get_engine(), expire_on_commit=False) as session:
        conversation = session.scalars(
            select(ChannelConversation).where(ChannelConversation.channel_id == UUID(channel))
        ).one_or_none()
        messages = session.scalars(
            select(ChannelMessage)
            .where(ChannelMessage.channel_id == UUID(channel))
            .order_by(ChannelMessage.created_at)
        ).all()
        return conversation, list(messages)


def test_saida_de_quem_abriu_a_thread_mantem_as_mensagens_dos_outros(client: TestClient) -> None:
    from app.data_subjects import erase, inventory

    channel = _channel(client, "slack", _agent(client, "thread-dona-sai"), SLACK)
    _thread_post(client, channel, "SAIDA", 0, "U_DONA_SAI", "texto da dona")
    _thread_post(client, channel, "SAIDA", 1, "U_FICA", "texto de quem fica")

    erase("slack:U_DONA_SAI")
    conversation, messages = _thread_rows(channel)
    assert [m.text for m in messages if m.direction == "in"] == ["texto de quem fica"]
    assert {m.meta["sender"] for m in messages} == {"slack:U_FICA"}
    assert conversation.user_id.startswith("apagado:")
    assert inventory("slack:U_DONA_SAI")["channel_messages"] == 0

    # a thread continua funcionando para quem ficou
    _thread_post(client, channel, "SAIDA", 2, "U_FICA", "ainda por aqui")
    _, messages = _thread_rows(channel)
    assert [m.status for m in messages if m.text == "ainda por aqui"] == ["answered"]

    # quando sai a última pessoa, não sobra conversa sem dono
    erase("slack:U_FICA")
    assert _thread_rows(channel) == (None, [])


def test_resposta_do_atendente_na_thread_e_de_quem_ele_respondeu(client: TestClient) -> None:
    from app.data_subjects import build_export, erase

    channel = _channel(client, "slack", _agent(client, "thread-atendente"), SLACK)
    _thread_post(client, channel, "ATEND", 0, "U_DONA_AT", "pergunta da dona")
    _thread_post(client, channel, "ATEND", 1, "U_VISITA_AT", "pergunta da visita")
    conv = _conversation(channel)["id"]
    client.post(f"/api/v1/conversations/{conv}/take").raise_for_status()
    client.post(
        f"/api/v1/conversations/{conv}/reply", json={"text": "Visita, seu pedido é o 42"}
    ).raise_for_status()

    def exported(subject: str) -> str:
        return json.dumps(build_export(subject)["channel_conversations"], ensure_ascii=False)

    assert "pedido é o 42" not in exported("slack:U_DONA_AT")
    assert "pedido é o 42" in exported("slack:U_VISITA_AT")
    erase("slack:U_VISITA_AT")
    assert "Visita, seu pedido é o 42" not in [m.text for m in _thread_rows(channel)[1]]


def test_exclusao_de_quem_so_participou_apaga_o_resumo_da_sessao_da_thread(
    client: TestClient,
) -> None:
    from app.data_subjects import agno_table, erase
    from app.db import get_db, get_engine

    channel = _channel(client, "slack", _agent(client, "thread-resumo"), SLACK)
    _thread_post(client, channel, "RESUMO", 0, "U_DONA_RES", "texto da dona")
    _thread_post(client, channel, "RESUMO", 1, "U_VISITA_RES", "segredo da visita")
    session_id = str(_thread_rows(channel)[0].id)
    # cria a tabela, que o Agno só monta na primeira compactação
    get_db()._get_table(table_type="compactions", create_table_if_not_found=True)
    with get_engine().begin() as conn:
        compactions = agno_table(conn, "compactions")
        assert compactions is not None
        conn.execute(
            compactions.insert().values(
                compaction_id=uuid.uuid4().hex,
                session_id=session_id,
                user_id="slack:U_DONA_RES",
                summary="a visita contou o segredo da visita",
                archived_messages="segredo da visita",
                created_at=int(time.time()),
            )
        )

    erase("slack:U_VISITA_RES")
    with get_engine().connect() as conn:
        compactions, runs = agno_table(conn, "compactions"), agno_table(conn, "runs")
        assert compactions is not None and runs is not None
        assert (
            conn.scalars(
                select(compactions.c.summary).where(compactions.c.session_id == session_id)
            ).all()
            == []
        )
        kept = [
            json.dumps(data, ensure_ascii=False)
            for data in conn.scalars(select(runs.c.run_data).where(runs.c.session_id == session_id))
        ]
    assert any("texto da dona" in data for data in kept)
    assert not any("segredo da visita" in data for data in kept)


def test_saida_repetida_nao_enche_a_lista_de_pedidos(
    client: TestClient, fake: FakeProviders
) -> None:
    """Acima do limite, a saída espera a retomada, que cumpre todas com um pedido só."""
    import asyncio

    from app.channels import providers, service
    from app.data_subjects import subject_hash
    from app.db import get_engine
    from app.models.channel import ChannelConversation
    from app.models.data_subject import DataSubjectRequest
    from app.rate_limit import MemoryRateLimiter

    channel = _channel(client, "whatsapp", _agent(client, "saída repetida"), WA)
    sender = "5511900010055"
    subject = f"whatsapp:{sender}"
    limiter = MemoryRateLimiter()

    def leave(number: int) -> None:
        inbound = providers.Inbound(
            sender=sender,
            text="SAIR",
            external_id=f"wamid.sair.{number}",
            conversation_key=sender,
            reply_to={"to": sender},
        )
        asyncio.run(service.handle(uuid.UUID(channel), [inbound], limiter=limiter))

    def requests() -> int:
        with Session(get_engine()) as session:
            return len(
                session.scalars(
                    select(DataSubjectRequest).where(
                        DataSubjectRequest.items.any(subject_hash=subject_hash(subject))
                    )
                ).all()
            )

    for number in range(service.COMMANDS_PER_HOUR + 3):
        leave(number)
    assert requests() == service.COMMANDS_PER_HOUR

    for number in range(service.COMMANDS_PER_HOUR, service.COMMANDS_PER_HOUR + 3):
        _backdate(f"wamid.sair.{number}")
    asyncio.run(service.retry_stuck())
    assert requests() == service.COMMANDS_PER_HOUR + 1
    with Session(get_engine()) as session:
        left = session.scalars(
            select(ChannelConversation).where(ChannelConversation.user_id == subject)
        ).all()
    assert left == []


def test_pedido_de_atendente_acima_do_limite_fica_para_a_retomada(
    client: TestClient, fake: FakeProviders
) -> None:
    import asyncio

    from fastapi import HTTPException

    from app.channels import providers, service

    class CommandLimitReached:
        """Limitador que só recusa a conta dos pedidos."""

        def check(self, key: str, limit: int, window: int = 60) -> None:
            if key.startswith("channel-command:"):
                raise HTTPException(status_code=429)

    channel = _channel(client, "whatsapp", _agent(client, "atendente repetido"), WA)
    sender = "5511900010056"
    inbound = providers.Inbound(
        sender=sender,
        text="atendente",
        external_id="wamid.atendente.limite",
        conversation_key=sender,
        reply_to={"to": sender},
    )
    fake.sent.clear()
    asyncio.run(service.handle(uuid.UUID(channel), [inbound], limiter=CommandLimitReached()))
    waiting = _backdate("wamid.atendente.limite")
    assert (_message_status(waiting), fake.sent) == ("received", [])
    asyncio.run(service.retry_stuck())
    assert _message_status(waiting) == "attendant"


def _turn_off(channel: str) -> None:
    from app.db import get_engine
    from app.models.channel import Channel

    with Session(get_engine()) as session:
        session.get_one(Channel, UUID(channel)).enabled = False
        session.commit()


def _whatsapp_inbound(sender: str, text: str, external_id: str) -> Any:
    from app.channels import providers

    return providers.Inbound(
        sender=sender,
        text=text,
        external_id=external_id,
        conversation_key=sender,
        reply_to={"to": sender},
    )


def test_canal_desligado_durante_a_espera_nao_chama_o_agente(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mensagem aceita pode esperar vaga por minutos: o canal vale de novo na hora de rodar."""
    import asyncio
    from collections.abc import AsyncIterator
    from contextlib import asynccontextmanager

    from app.channels import service
    from app.models.channel import ChannelMessage

    agent = _agent(client, "desligado na espera")
    channel = _channel(client, "whatsapp", agent, WA)
    sender = "5511900010061"
    fake.sent.clear()

    @asynccontextmanager
    async def turned_off_while_waiting(_channel_id: UUID) -> AsyncIterator[None]:
        await asyncio.to_thread(_turn_off, channel)
        yield

    monkeypatch.setattr(service, "slot", turned_off_while_waiting)
    inbound = [_whatsapp_inbound(sender, text, f"wamid.off.{text}") for text in ("oi", "alguém?")]
    asyncio.run(service.handle(UUID(channel), inbound))
    assert (_runs(agent), fake.sent) == ([], [])
    from app.db import get_engine

    with Session(get_engine()) as session:
        messages = session.scalars(
            select(ChannelMessage).where(ChannelMessage.channel_id == UUID(channel))
        ).all()
        assert [(message.status, message.error) for message in messages] == [
            ("cancelled", service.CHANNEL_OFF)
        ] * 2


def test_saida_pendente_e_cumprida_com_o_canal_desligado(
    client: TestClient, fake: FakeProviders
) -> None:
    """Desligar o canal não cancela a exclusão que a pessoa já tinha pedido."""
    import asyncio

    from app.channels import service
    from app.db import get_engine
    from app.models.channel import ChannelConversation
    from tests.test_canais_fila import NothingAllowed

    channel = _channel(client, "whatsapp", _agent(client, "saída com canal desligado"), WA)
    sender = "5511900010062"
    inbound = _whatsapp_inbound(sender, "SAIR", "wamid.sair.desligado")

    class CommandLimitReached(NothingAllowed):
        """Limitador que só recusa a conta dos pedidos: a saída fica para a retomada."""

        def check(self, key: str, *args: Any, **kwargs: Any) -> None:
            from fastapi import HTTPException

            if key.startswith("channel-command:"):
                raise HTTPException(status_code=429)

    asyncio.run(service.handle(UUID(channel), [inbound], limiter=CommandLimitReached()))
    _backdate("wamid.sair.desligado")
    _turn_off(channel)
    asyncio.run(service.retry_stuck())
    with Session(get_engine()) as session:
        left = session.scalars(
            select(ChannelConversation).where(ChannelConversation.user_id == f"whatsapp:{sender}")
        ).all()
    assert left == []


def test_resposta_no_slack_nao_menciona_nem_disfarca_link(fake: FakeProviders) -> None:
    """O texto do modelo sai como texto: quem manda o que ele repete não ganha a voz do bot."""
    from app.channels import providers

    providers.slack_send(
        SLACK, {"channel": "C1"}, "<!channel> **R&D** <https://mal.example|banco.com.br> <@U1>"
    )
    assert fake.sent[-1][1]["text"] == (
        "&lt;!channel&gt; *R&amp;D* &lt;https://mal.example|banco.com.br&gt; &lt;@U1&gt;"
    )


@pytest.mark.parametrize("before", range(5))
def test_corte_da_resposta_do_slack_nao_quebra_o_escape(fake: FakeProviders, before: int) -> None:
    import html

    from app.channels import providers

    text = "a" * before + "<" * providers.SLACK_MAX_TEXT
    providers.slack_send(SLACK, {"channel": "C1"}, text)
    sent = fake.sent[-1][1]["text"]
    assert len(sent) <= providers.SLACK_MAX_TEXT
    assert set(html.unescape(sent).lstrip("a")) == {"<"}


def test_mensagem_do_slack_chega_ao_agente_sem_o_escape() -> None:
    """O Slack manda `<` como `&lt;`: sem desfazer, a resposta mostraria o código."""
    from app.channels import providers

    event = {
        "type": "message",
        "channel_type": "im",
        "user": "U1",
        "channel": "D1",
        "ts": "1.1",
        "text": "<@U0BOT> P&amp;D: 1 &lt; 2 &amp;lt; 3",
    }
    [inbound] = providers.slack_messages({"type": "event_callback", "event": event})
    assert inbound.text == "P&D: 1 < 2 &lt; 3"
