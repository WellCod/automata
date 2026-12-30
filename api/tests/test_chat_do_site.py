"""Chat do site do cliente (ADR-0060): cadastro, sessão, isolamento, limites, teto e titular."""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from agno.metrics import MessageMetrics
from agno.models.response import ModelResponse
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.fake_models import ReplayModel
from tests.test_evals_auditoria import _h, _pair

HAIKU = "claude-haiku-4-5"
SITE = "https://www.exemplo.com"
OTHER_SITE = "https://loja.exemplo.com"
VISITOR = "X-Widget-Visitor"
ANONYMOUS = {"Authorization": ""}
script: dict[str, Any] = {}


@dataclass
class SiteModel(ReplayModel):
    """Responde o texto do teste, com o custo e a demora que ele pedir."""

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        script["calls"] += 1
        await asyncio.sleep(script["delay"])
        if script["error"]:
            raise RuntimeError(script["error"])
        tokens = script["tokens"]
        usage = MessageMetrics(input_tokens=tokens, total_tokens=tokens)
        return ModelResponse(role="assistant", content=script["reply"], response_usage=usage)


def _model(model_id: str, *_: Any, **__: Any) -> Any:
    return SiteModel(id=model_id)


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    import app.agents.factory as factory
    import app.agents.models_map as models_map

    private, public = _pair()
    patched = pytest.MonkeyPatch()
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        for name, value in {
            "DATABASE_URL": pg.get_connection_url().replace("psycopg2", "psycopg"),
            "JWT_PRIVATE_KEY": private,
            "JWT_PUBLIC_KEY": public,
            "MCP_SECRETS_KEY": Fernet.generate_key().decode(),
            "ANTHROPIC_API_KEY": "chave-de-teste",
            "APP_ENV": "production",
        }.items():
            patched.setenv(name, value)
        patched.delenv("DEMO_REPLAY", raising=False)
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        patched.setattr(factory, "resolve_model", _model)
        patched.setattr(models_map, "resolve_model", _model)
        from app.main import create_app

        app = create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=False)
        with TestClient(app) as test_client:
            test_client.headers.update(_owner())
            yield test_client
        patched.undo()
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _clean(client: TestClient) -> None:
    from app.rate_limit import MemoryRateLimiter

    script.update(reply="O prazo é de 30 dias.", tokens=10, delay=0, error="", calls=0)
    client.app.state.rate_limiter = MemoryRateLimiter(limit=5, window=60)  # type: ignore[attr-defined]


def _owner() -> dict[str, str]:
    return _h("dona", ["agent_os:admin"])


def _role(role: str) -> dict[str, str]:
    from app.models.user import UserRole
    from app.schemas.user import ROLE_SCOPES

    return _h(f"{role}-1", list(ROLE_SCOPES[UserRole(role)]))


def _session() -> Session:
    from app.db import get_engine

    return Session(get_engine(), expire_on_commit=False)


def _publish(client: TestClient, config_id: str, payload: dict[str, Any]) -> None:
    body = {"name": "Atendimento", "description": "Use para testes", "payload": payload}
    client.put(f"/api/v1/configs/{config_id}/draft", json=body).raise_for_status()
    client.post(f"/api/v1/configs/{config_id}/publish").raise_for_status()


def _agent(client: TestClient, **payload: Any) -> str:
    created = client.post(
        "/api/v1/configs",
        json={"name": "Atendimento", "description": "Use para testes", "kind": "agent"},
    )
    config_id = str(created.raise_for_status().json()["id"])
    _publish(client, config_id, {"model_id": HAIKU, **payload})
    return config_id


def _workflow(client: TestClient, review: dict[str, Any] | None = None) -> str:
    created = client.post(
        "/api/v1/configs",
        json={"name": "Fluxo", "description": "Use para testes", "kind": "workflow"},
    )
    config_id = str(created.raise_for_status().json()["id"])
    step = {"type": "step", "name": "Resposta", "agent_id": _agent(client), "review": review}
    _publish(client, config_id, {"workflow": {"steps": [step]}})
    return config_id


def _settings(**changes: Any) -> dict[str, Any]:
    return {
        "origins": [SITE],
        "title": "Fale com a gente",
        "color": "#1D4ED8",
        "greeting": "Como posso ajudar?",
        "monthly_usd": 5,
        "daily_messages_per_visitor": 50,
        "daily_messages": 1000,
        **changes,
    }


def _create(client: TestClient, config_id: str | None = None, **changes: Any) -> Any:
    body = {
        "kind": "web",
        "name": "Site",
        "config_id": config_id or _agent(client),
        "welcome_message": "",
        "web_settings": _settings(),
        **changes,
    }
    return client.post("/api/v1/channels", json=body)


def _channel(client: TestClient, config_id: str | None = None, **changes: Any) -> str:
    created = _create(client, config_id, **changes)
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


def _update(client: TestClient, channel_id: str, **changes: Any) -> Any:
    [current] = [c for c in client.get("/api/v1/channels").json() if c["id"] == channel_id]
    return client.put(f"/api/v1/channels/{channel_id}", json={**current, **changes})


def _frame(client: TestClient, channel_id: str, origin: str = SITE) -> Any:
    return client.post(f"/widget/{channel_id}/frame", json={"origin": origin}, headers=ANONYMOUS)


def _enter(
    client: TestClient, channel_id: str, identity: str | None = None, previous: str = ""
) -> Any:
    ticket = _frame(client, channel_id).raise_for_status().json()["ticket"]
    headers = {**ANONYMOUS, **({VISITOR: previous} if previous else {})}
    body = {"ticket": ticket, "identity": identity}
    return client.post(f"/widget/{channel_id}/session", json=body, headers=headers)


def _visitor(
    client: TestClient, channel_id: str, identity: str | None = None
) -> tuple[dict[str, str], str]:
    """Os cabeçalhos de um visitante novo e o código do titular."""
    opened = _enter(client, channel_id, identity)
    assert opened.status_code == 200, opened.text
    return {**ANONYMOUS, VISITOR: opened.json()["credential"]}, str(opened.json()["code"])


def _say(
    client: TestClient,
    channel_id: str,
    visitor: dict[str, str],
    text: str = "Qual o prazo?",
    client_id: UUID | None = None,
) -> Any:
    body = {"text": text, "client_id": str(client_id or uuid4())}
    return client.post(f"/widget/{channel_id}/messages", json=body, headers=visitor)


def _read(client: TestClient, channel_id: str, visitor: dict[str, str]) -> Any:
    return client.get(f"/widget/{channel_id}/conversation", headers=visitor)


def _lines(client: TestClient, channel_id: str, visitor: dict[str, str]) -> list[tuple[str, str]]:
    messages = _read(client, channel_id, visitor).raise_for_status().json()["messages"]
    return [(message["author"], message["text"]) for message in messages]


def _code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


def _identity_key(client: TestClient, channel_id: str) -> str:
    created = client.post(f"/api/v1/channels/{channel_id}/identity-key")
    return str(created.raise_for_status().json()["identity_key"])


def _sign(
    key: str,
    channel_id: str,
    person: str,
    *,
    expires_in: int = 300,
    nonce: str | None = None,
) -> str:
    """O que o servidor do site faz, como em docs/chat-no-site.md."""
    expires = int(time.time()) + expires_in
    encoded = base64.urlsafe_b64encode(person.encode()).decode().rstrip("=")
    signed = f"v1.{expires}.{nonce or uuid4().hex}.{encoded}"
    message = f"automata-widget.{channel_id}.{signed}"
    signature = hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()
    return f"{signed}.{signature}"


def _conversation_of(user_id: str) -> Any:
    from app.models.channel import ChannelConversation

    with _session() as session:
        return session.scalars(
            select(ChannelConversation).where(ChannelConversation.user_id == user_id)
        ).one()


def _spend(channel_id: str) -> float:
    from app.channels.budget import month_spend

    with _session() as session:
        return month_spend(session, UUID(channel_id))


# --- cadastro ----------------------------------------------------------------------------


def test_so_owner_cria_e_configura(client: TestClient) -> None:
    channel_id = _channel(client)
    root = f"/api/v1/channels/{channel_id}"
    for refused in (_role("editor"), _role("viewer")):
        assert client.get("/api/v1/channels", headers=refused).status_code == 403
        assert client.post("/api/v1/channels", json={}, headers=refused).status_code == 403
        assert client.put(root, json={}, headers=refused).status_code == 403
        assert client.post(f"{root}/identity-key", headers=refused).status_code == 403
        assert client.delete(f"{root}/identity-key", headers=refused).status_code == 403


def test_canal_do_site_exige_origens_limites_e_teto(client: TestClient) -> None:
    config_id = _agent(client)
    missing = _create(client, config_id, web_settings=None)
    assert missing.status_code == 422 and "teto" in missing.json()["detail"]
    for field in ("origins", "monthly_usd", "daily_messages_per_visitor", "daily_messages"):
        incomplete = {key: value for key, value in _settings().items() if key != field}
        assert _create(client, config_id, web_settings=incomplete).status_code == 422, field
    for changes in (
        {"origins": []},
        {"monthly_usd": 0},
        {"daily_messages": 0},
        {"title": "  "},
        {"color": "red"},
        {"color": "#1d4ed8;background:url(x)"},
        {"position": "top"},
        {"css": "body{}"},
    ):
        refused = _create(client, config_id, web_settings=_settings(**changes))
        assert refused.status_code == 422, changes
    # as opções do site não entram num canal de provedor
    slack = _create(
        client, config_id, kind="slack", credentials={"bot_token": "x", "signing_secret": "y"}
    )
    assert slack.status_code == 422


@pytest.mark.parametrize(
    "origin",
    [
        "http://www.exemplo.com",
        "https://*.exemplo.com",
        "https://www.exemplo.com/",
        "https://www.exemplo.com/loja",
        "https://pessoa@www.exemplo.com",
        "https://www.exemplo.com:443",
        "https://www.exemplo.com https://mal.exemplo.net",
        "https://www.exemplo.com;script-src *",
        "https://exempló.com",
        "*",
        "null",
        "javascript:alert(1)",
        "",
    ],
)
def test_origem_precisa_ser_exata(client: TestClient, origin: str) -> None:
    refused = _create(client, web_settings=_settings(origins=[origin]))
    assert refused.status_code == 422


def test_origem_local_so_em_desenvolvimento(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = "http://localhost:4000"
    config_id = _agent(client)
    refused = _create(client, config_id, web_settings=_settings(origins=[SITE, local]))
    assert refused.status_code == 422 and "desenvolvimento" in refused.json()["detail"]
    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
    channel_id = _channel(client, config_id, web_settings=_settings(origins=[SITE, local]))
    assert _frame(client, channel_id, local).status_code == 200
    # o banco de desenvolvimento copiado para produção não abre a porta
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    assert _frame(client, channel_id, local).status_code == 404
    assert _frame(client, channel_id).json()["origins"] == [SITE]


def test_modelo_sem_preco_nao_atende_o_site(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.routers.channels as channels

    channel_id = _channel(client)
    monkeypatch.setattr(channels, "missing_prices", lambda ids: tuple(ids))
    refused = _create(client)
    assert refused.status_code == 422 and HAIKU in refused.json()["detail"]
    assert _update(client, channel_id, name="Outro").status_code == 422


def test_atualizar_mantem_as_opcoes_e_a_chave(client: TestClient) -> None:
    channel_id = _channel(client)
    _identity_key(client, channel_id)
    updated = _update(client, channel_id, name="Novo nome", web_settings=None)
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["web_settings"]["origins"] == [SITE]
    assert body["web_settings"]["color"] == "#1D4ED8"
    assert body["credential_fields"] == ["identity_key"]
    assert body["webhook_path"] == ""
    refused = _update(client, channel_id, credentials={"identity_key": "escolhida"})
    assert refused.status_code == 422
    assert client.post(f"/api/v1/channels/{channel_id}/test").json()["ok"] is True


def test_cor_do_texto_sempre_legivel() -> None:
    from app.schemas.widget import text_color

    def luminance(color: str) -> float:
        parts = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    steps = range(0, 256, 17)
    for red in steps:
        for green in steps:
            for blue in steps:
                color = f"#{red:02x}{green:02x}{blue:02x}"
                light, dark = sorted((luminance(color), luminance(text_color(color))), reverse=True)
                assert (light + 0.05) / (dark + 0.05) >= 4.5, color


# --- origem e sessão ---------------------------------------------------------------------


def test_so_site_da_lista_abre_a_pagina(client: TestClient) -> None:
    channel_id = _channel(client)
    opened = _frame(client, channel_id)
    assert opened.status_code == 200
    assert opened.json()["origins"] == [SITE]
    assert opened.json()["text_color"] == "#ffffff"
    slack = client.post(
        "/api/v1/channels",
        json={
            "kind": "slack",
            "name": "Slack",
            "config_id": _agent(client),
            "credentials": {"bot_token": "x", "signing_secret": "y"},
        },
    ).json()["id"]
    disabled = _channel(client, enabled=False)
    refusals = [
        _frame(client, channel_id, OTHER_SITE),
        _frame(client, channel_id, "https://www.exemplo.com.mal.net"),
        _frame(client, channel_id, "null"),
        _frame(client, disabled),
        _frame(client, slack),
        _frame(client, str(uuid4())),
    ]
    # nada diz qual dos motivos foi
    assert {(refused.status_code, refused.text) for refused in refusals} == {
        (404, refusals[0].text)
    }


def test_sessao_exige_a_prova_de_origem_do_canal(client: TestClient) -> None:
    from app.secrets import encrypt_json

    channel_id, other_id = _channel(client), _channel(client)
    ticket = _frame(client, channel_id).json()["ticket"]

    def session(target: str, given: str) -> Any:
        return client.post(f"/widget/{target}/session", json={"ticket": given}, headers=ANONYMOUS)

    expired = encrypt_json(
        {"use": "widget-frame", "channel": channel_id, "origin": SITE, "expires": "1"}
    )
    for target, given in (
        (channel_id, ""),
        (channel_id, "qualquer"),
        (other_id, ticket),
        (channel_id, expired),
        # outro texto cifrado pela mesma chave, como a credencial de um conector
        (channel_id, encrypt_json({"token": "x"})),
    ):
        refused = session(target, given)
        assert (refused.status_code, _code(refused)) == (403, "reload")
    assert session(channel_id, ticket).status_code == 200
    # site tirado da lista: a página já aberta não consegue sessão nova
    _update(client, channel_id, web_settings=_settings(origins=[OTHER_SITE])).raise_for_status()
    assert session(channel_id, ticket).status_code == 403


def test_conversa_do_anonimo_ate_a_resposta(client: TestClient) -> None:
    from app.models.run import AgentRun
    from app.models.usage import UsageEvent

    channel_id = _channel(client, welcome_message="Você fala com um assistente automático.")
    visitor, code = _visitor(client, channel_id)
    assert code.startswith(f"web:{channel_id}:v:")
    empty = _read(client, channel_id, visitor)
    assert empty.json()["messages"] == [] and empty.json()["greeting"] == "Como posso ajudar?"
    assert empty.headers["cache-control"] == "no-store"
    sent = _say(client, channel_id, visitor)
    assert (sent.status_code, sent.json()) == (202, {"ended": False})
    assert _lines(client, channel_id, visitor) == [
        ("visitor", "Qual o prazo?"),
        ("system", "Você fala com um assistente automático."),
        ("assistant", script["reply"]),
    ]
    assert _read(client, channel_id, visitor).json()["waiting"] is False
    with _session() as session:
        [run] = session.scalars(select(AgentRun).where(AgentRun.user_id == code))
        [usage] = session.scalars(select(UsageEvent).where(UsageEvent.user_id == code))
        assert run.session_id == str(_conversation_of(code).id)
        assert usage.channel_id == UUID(channel_id) and usage.person_key


def test_reenvio_da_mesma_mensagem_nao_responde_duas_vezes(client: TestClient) -> None:
    channel_id = _channel(client)
    visitor, _ = _visitor(client, channel_id)
    client_id = uuid4()
    for _ in range(3):
        assert _say(client, channel_id, visitor, client_id=client_id).status_code == 202
    assert script["calls"] == 1
    # o mesmo id em outra sessão é outra mensagem: ninguém bloqueia a de outra pessoa
    other, _ = _visitor(client, channel_id)
    assert _say(client, channel_id, other, client_id=client_id).status_code == 202
    assert script["calls"] == 2


def test_credencial_so_em_hash_e_fora_do_log(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    from app.models.audit import AuditEvent
    from app.models.widget import WidgetVisitor

    channel_id = _channel(client)
    with caplog.at_level(logging.DEBUG):
        key = _identity_key(client, channel_id)
        identity = _sign(key, channel_id, "pessoa-1")
        visitor, code = _visitor(client, channel_id, identity)
        _say(client, channel_id, visitor).raise_for_status()
        read = _read(client, channel_id, visitor)
        listed = client.get("/api/v1/channels")
    token = visitor[VISITOR].partition(".")[2]
    with _session() as session:
        [row] = session.scalars(select(WidgetVisitor).where(WidgetVisitor.user_id == code))
        stored = [str(getattr(row, column.key)) for column in row.__table__.columns]
        trail = [
            (event.action, json.dumps(event.detail, default=str))
            for event in session.scalars(select(AuditEvent))
        ]
    assert not [action for action, _ in trail if " /widget/" in action]
    assert "POST /api/v1/channels/{channel_id}/identity-key" in [action for action, _ in trail]
    logs = "\n".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)
    for hidden in (token, key, identity):
        for text in (json.dumps(stored), json.dumps(trail), logs, read.text, listed.text):
            assert hidden not in text


# --- isolamento --------------------------------------------------------------------------


def test_visitante_nao_alcanca_a_conversa_de_outro(client: TestClient) -> None:
    channel_id = _channel(client)
    first, _ = _visitor(client, channel_id)
    second, _ = _visitor(client, channel_id)
    _say(client, channel_id, first, "segredo do primeiro").raise_for_status()
    assert _lines(client, channel_id, second) == []
    answer = _read(client, channel_id, first).json()["messages"][-1]
    rate = f"/widget/{channel_id}/messages/{answer['id']}/feedback"
    refused = client.put(rate, json={"rating": "bad"}, headers=second)
    assert (refused.status_code, _code(refused)) == (404, "not_found")
    assert client.put(rate, json={"rating": "good"}, headers=first).status_code == 204
    assert _read(client, channel_id, first).json()["messages"][-1]["rating"] == "good"


def test_credencial_nao_vale_em_outro_canal_nem_trocada(client: TestClient) -> None:
    channel_id, other_id = _channel(client), _channel(client)
    first, _ = _visitor(client, channel_id)
    second, _ = _visitor(client, channel_id)
    first_id = first[VISITOR].partition(".")[0]
    second_token = second[VISITOR].partition(".")[2]
    for target, credential in (
        (other_id, first[VISITOR]),
        (channel_id, f"{first_id}.{second_token}"),
        (channel_id, f"{first_id}."),
        (channel_id, first_id),
        (channel_id, "nada"),
        (channel_id, ""),
    ):
        headers = {**ANONYMOUS, VISITOR: credential}
        for response in (_read(client, target, headers), _say(client, target, headers)):
            assert (response.status_code, _code(response)) == (401, "ended")
    assert script["calls"] == 0


def test_credencial_do_visitante_nao_abre_outra_rota(client: TestClient) -> None:
    channel_id = _channel(client)
    visitor, _ = _visitor(client, channel_id)
    bearer = {"Authorization": f"Bearer {visitor[VISITOR]}", VISITOR: visitor[VISITOR]}
    for path in (
        "/api/v1/channels",
        "/api/v1/conversations",
        "/api/v1/configs",
        "/sessions",
        "/agents",
    ):
        assert client.get(path, headers=visitor).status_code == 401, path
        assert client.get(path, headers=bearer).status_code == 401, path
    # nem o webhook dos provedores aceita o canal do site
    hook = client.post(f"/hooks/channels/{channel_id}", json={}, headers=ANONYMOUS)
    assert hook.status_code == 404


def test_sessao_vence_e_e_apagada_na_entrada_seguinte(client: TestClient) -> None:
    from app.models.widget import WidgetVisitor

    channel_id = _channel(client)
    visitor, code = _visitor(client, channel_id)
    with _session() as session:
        validity = session.scalar(
            select(WidgetVisitor.expires_at).where(WidgetVisitor.user_id == code)
        )
        assert validity is not None
        assert validity - datetime.now(UTC) <= timedelta(hours=12)
        session.execute(
            update(WidgetVisitor)
            .where(WidgetVisitor.user_id == code)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        session.commit()
    assert _read(client, channel_id, visitor).status_code == 401
    _visitor(client, channel_id)
    with _session() as session:
        assert session.scalar(select(WidgetVisitor.id).where(WidgetVisitor.user_id == code)) is None


def test_canal_desligado_corta_na_hora(client: TestClient) -> None:
    channel_id = _channel(client)
    visitor, _ = _visitor(client, channel_id)
    _update(client, channel_id, enabled=False).raise_for_status()
    for response in (_read(client, channel_id, visitor), _say(client, channel_id, visitor)):
        assert (response.status_code, _code(response)) == (404, "unavailable")


# --- pessoa identificada -----------------------------------------------------------------


def test_identificado_tem_a_mesma_conversa_em_outro_aparelho(client: TestClient) -> None:
    channel_id = _channel(client)
    key = _identity_key(client, channel_id)
    phone, code = _visitor(client, channel_id, _sign(key, channel_id, "cliente-7@exemplo.com"))
    assert code == f"web:{channel_id}:u:cliente-7@exemplo.com"
    _say(client, channel_id, phone, "Meu pedido saiu?").raise_for_status()
    laptop, same_code = _visitor(
        client, channel_id, _sign(key, channel_id, "cliente-7@exemplo.com")
    )
    assert same_code == code
    assert _lines(client, channel_id, laptop)[0] == ("visitor", "Meu pedido saiu?")
    # os dois aparelhos seguem abertos
    assert _read(client, channel_id, phone).status_code == 200


def test_exemplo_da_documentacao_e_aceito(client: TestClient) -> None:
    guide = Path(__file__).parents[2] / "docs" / "chat-no-site.md"
    example = guide.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
    namespace: dict[str, Any] = {}
    exec(example, namespace)
    channel_id = _channel(client)
    token = namespace["chat_token"](_identity_key(client, channel_id), channel_id, "cliente-7")
    assert _visitor(client, channel_id, token)[1] == f"web:{channel_id}:u:cliente-7"


def test_assinatura_adulterada_vencida_ou_de_outro_canal_e_recusada(client: TestClient) -> None:
    channel_id, other_id = _channel(client), _channel(client)
    key, other_key = _identity_key(client, channel_id), _identity_key(client, other_id)
    good = _sign(key, channel_id, "pessoa-1")
    forged_person = good.split(".")
    forged_person[3] = base64.urlsafe_b64encode(b"pessoa-2").decode().rstrip("=")
    longer = good.split(".")
    longer[1] = str(int(longer[1]) + 60)
    refused = [
        ".".join(forged_person),
        ".".join(longer),
        good[:-1] + ("0" if good[-1] != "0" else "1"),
        _sign(key, channel_id, "pessoa-1", expires_in=-1),
        # validade maior que a permitida: a assinatura vazada valeria por muito tempo
        _sign(key, channel_id, "pessoa-1", expires_in=3600),
        _sign(other_key, channel_id, "pessoa-1"),
        _sign(key, other_id, "pessoa-1"),
        _sign(key, channel_id, "pessoa-1", nonce="curto"),
        # id que imitaria o formato de um anônimo ou de outra parte do id
        _sign(key, channel_id, "a:v:b"),
        _sign(key, channel_id, "pessoa um"),
        _sign(key, channel_id, "p" * 129),
        "pessoa-1",
        "",
    ]
    for identity in refused:
        response = _enter(client, channel_id, identity)
        assert (response.status_code, _code(response)) == (403, "identity_refused"), identity
        client.app.state.rate_limiter._attempts.clear()  # type: ignore[attr-defined]
    assert _enter(client, channel_id, good).status_code == 200


def test_assinatura_vale_uma_vez_so_mesmo_em_paralelo(client: TestClient) -> None:
    channel_id = _channel(client)
    identity = _sign(_identity_key(client, channel_id), channel_id, "pessoa-1")
    with ThreadPoolExecutor(5) as pool:
        codes = list(pool.map(lambda _: _enter(client, channel_id, identity).status_code, range(5)))
    assert sorted(codes) == [200, 403, 403, 403, 403]


def test_sem_chave_ninguem_se_identifica(client: TestClient) -> None:
    channel_id = _channel(client)
    assert (
        _code(_enter(client, channel_id, _sign("", channel_id, "pessoa-1"))) == "identity_refused"
    )
    old_key = _identity_key(client, channel_id)
    visitor, _ = _visitor(client, channel_id, _sign(old_key, channel_id, "pessoa-1"))
    anonymous, _ = _visitor(client, channel_id)
    new_key = _identity_key(client, channel_id)
    # trocar a chave derruba quem entrou com a anterior, e só essas pessoas
    assert _read(client, channel_id, visitor).status_code == 401
    assert _read(client, channel_id, anonymous).status_code == 200
    assert _enter(client, channel_id, _sign(old_key, channel_id, "pessoa-1")).status_code == 403
    visitor, _ = _visitor(client, channel_id, _sign(new_key, channel_id, "pessoa-1"))
    assert client.delete(f"/api/v1/channels/{channel_id}/identity-key").status_code == 204
    assert _read(client, channel_id, visitor).status_code == 401
    assert _enter(client, channel_id, _sign(new_key, channel_id, "pessoa-1")).status_code == 403


def test_conversa_anonima_nao_passa_para_quem_entrou(client: TestClient) -> None:
    channel_id = _channel(client)
    key = _identity_key(client, channel_id)
    anonymous, anonymous_code = _visitor(client, channel_id)
    _say(client, channel_id, anonymous, "sou anônimo").raise_for_status()
    opened = _enter(
        client, channel_id, _sign(key, channel_id, "pessoa-1"), previous=anonymous[VISITOR]
    )
    assert opened.json()["messages"] == [] and opened.json()["identified"] is True
    # a sessão anterior fecha: o aparelho não fica com as duas
    assert _read(client, channel_id, anonymous).status_code == 401
    assert _conversation_of(anonymous_code).user_id == anonymous_code


def test_anonimo_nao_escolhe_o_proprio_id(client: TestClient) -> None:
    channel_id = _channel(client)
    ticket = _frame(client, channel_id).json()["ticket"]
    chosen = str(uuid4())
    opened = client.post(
        f"/widget/{channel_id}/session",
        json={"ticket": ticket, "id": chosen, "visitor": chosen, "user_id": chosen},
        headers=ANONYMOUS,
    )
    assert opened.status_code == 200
    assert chosen not in opened.text and opened.json()["identified"] is False


def test_so_o_identificado_tem_memoria(client: TestClient) -> None:
    from app.channels.service import _responder
    from app.models.config import AgentConfig

    config_id = _agent(client, memory={"enabled": True})
    with _session() as session:
        config = session.get_one(AgentConfig, UUID(config_id))
    channel_id = uuid4()
    for user_id, remembers in (
        (f"web:{channel_id}:v:{uuid4()}", False),
        (f"web:{channel_id}:u:pessoa-1", True),
        ("whatsapp:5511900000001", True),
        ("slack:U123", True),
    ):
        agent = _responder(config, str(uuid4()), user_id)
        assert bool(agent.update_memory_on_run) is remembers, user_id


def test_rotacao_de_chaves_recifra_a_chave_do_site(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.rotate_secrets import main

    channel_id = _channel(client)
    key = _identity_key(client, channel_id)
    before = get_settings().mcp_secrets_key
    assert before is not None
    after = Fernet.generate_key().decode()
    monkeypatch.setenv("MCP_SECRETS_KEY", after)
    monkeypatch.setenv("MCP_SECRETS_PREVIOUS_KEY", before)
    get_settings.cache_clear()
    main()
    monkeypatch.delenv("MCP_SECRETS_PREVIOUS_KEY")
    get_settings.cache_clear()
    assert _enter(client, channel_id, _sign(key, channel_id, "pessoa-1")).status_code == 200
    # devolve o banco à chave do módulo
    monkeypatch.setenv("MCP_SECRETS_KEY", before)
    monkeypatch.setenv("MCP_SECRETS_PREVIOUS_KEY", after)
    get_settings.cache_clear()
    main()
    monkeypatch.undo()
    get_settings.cache_clear()


# --- o que os outros canais já fazem -----------------------------------------------------


def test_atendente_responde_pela_pagina_conversas(client: TestClient) -> None:
    channel_id = _channel(client)
    visitor, code = _visitor(client, channel_id)
    _say(client, channel_id, visitor, "quero um atendente").raise_for_status()
    page = _read(client, channel_id, visitor).json()
    assert page["status"] == "human" and page["waiting"] is False
    assert script["calls"] == 0
    conversation_id = _conversation_of(code).id
    editor = _role("editor")
    root = f"/api/v1/conversations/{conversation_id}"
    client.post(f"{root}/take", headers=editor).raise_for_status()
    replied = client.post(f"{root}/reply", json={"text": "Oi, sou a Ana."}, headers=editor)
    assert replied.status_code == 200, replied.text
    assert replied.json()["visitor_reachable"] is True
    assert replied.json()["free_text_allowed"] is True
    _say(client, channel_id, visitor, "Oi, Ana").raise_for_status()
    # enquanto a pessoa atende, o agente fica quieto, e quem atende não é exposto
    assert _lines(client, channel_id, visitor)[-2:] == [
        ("attendant", "Oi, sou a Ana."),
        ("visitor", "Oi, Ana"),
    ]
    assert "editor-1" not in _read(client, channel_id, visitor).text
    client.post(f"{root}/release", headers=editor).raise_for_status()
    _say(client, channel_id, visitor, "E o prazo?").raise_for_status()
    assert _lines(client, channel_id, visitor)[-1] == ("assistant", script["reply"])


def test_painel_avisa_quando_a_pagina_do_visitante_fechou(client: TestClient) -> None:
    from app.widget.subject import request_cancellation

    channel_id = _channel(client)
    visitor, code = _visitor(client, channel_id)
    _say(client, channel_id, visitor).raise_for_status()
    detail = f"/api/v1/conversations/{_conversation_of(code).id}"
    assert client.get(detail).json()["visitor_reachable"] is True
    request_cancellation(code)
    assert client.get(detail).json()["visitor_reachable"] is False


def test_workflow_com_revisao_humana_responde_depois_da_decisao(client: TestClient) -> None:
    from app.channels.service import REVIEW_MESSAGE

    review = {"when": "after", "on_reject": "cancel", "timeout_hours": 1}
    workflow_id = _workflow(client, review)
    channel_id = _channel(client, workflow_id)
    visitor, code = _visitor(client, channel_id)
    _say(client, channel_id, visitor, "Posso trocar?").raise_for_status()
    assert _lines(client, channel_id, visitor)[-1] == ("system", REVIEW_MESSAGE)
    question = _read(client, channel_id, visitor).json()["messages"][0]
    session_id = str(_conversation_of(code).id)
    path = f"/workflows/{workflow_id}/runs/{question['id']}"
    requirements = client.get(path, params={"session_id": session_id}).json()["step_requirements"]
    requirements[-1].update(confirmed=True)
    decided = client.post(
        f"{path}/continue",
        data={
            "step_requirements": json.dumps(requirements),
            "session_id": session_id,
            "stream": "false",
        },
    )
    assert decided.status_code == 200, decided.text
    # quem decide já dispara a entrega, em segundo plano
    deadline = time.monotonic() + 10
    last = _lines(client, channel_id, visitor)[-1]
    while last[0] == "system" and time.monotonic() < deadline:
        time.sleep(0.05)
        last = _lines(client, channel_id, visitor)[-1]
    assert last == ("assistant", script["reply"])


def test_erro_do_modelo_nao_aparece_para_o_visitante(client: TestClient) -> None:
    channel_id = _channel(client)
    visitor, _ = _visitor(client, channel_id)
    script["error"] = "claude-haiku-4-5 falhou com a chave sk-interna"
    _say(client, channel_id, visitor).raise_for_status()
    page = _read(client, channel_id, visitor)
    assert HAIKU not in page.text and "sk-interna" not in page.text
    assert page.json()["messages"][-1]["author"] == "system"
    assert page.json()["waiting"] is False


def test_palavra_de_saida_apaga_tudo_e_fecha_a_sessao(client: TestClient) -> None:
    from app.models.channel import ChannelConversation, ChannelMessage
    from app.models.run import AgentRun
    from app.models.widget import WidgetVisitor

    channel_id = _channel(client)
    visitor, code = _visitor(client, channel_id)
    _say(client, channel_id, visitor, "meu cpf é segredo").raise_for_status()
    left = _say(client, channel_id, visitor, "sair")
    assert left.json() == {"ended": True}
    assert _read(client, channel_id, visitor).status_code == 401
    with _session() as session:
        for statement in (
            select(func.count()).where(ChannelConversation.user_id == code),
            select(func.count()).where(ChannelMessage.channel_id == UUID(channel_id)),
            select(func.count()).where(WidgetVisitor.user_id == code),
            select(func.count()).where(AgentRun.user_id == code),
        ):
            assert session.scalar(statement) == 0


# --- titular e retenção ------------------------------------------------------------------


def test_titular_consulta_exporta_e_apaga(client: TestClient) -> None:
    from app.data_subject_ids import find_subject_ids
    from app.data_subjects import build_export, subject_hash

    channel_id = _channel(client)
    visitor, code = _visitor(client, channel_id)
    _say(client, channel_id, visitor, "minha pergunta").raise_for_status()
    found = client.get(f"/api/v1/data-subjects/{code}").raise_for_status().json()
    assert found["counts"]["widget_visitors"] == 1
    exported = build_export(code)
    assert len(exported["widget_visitors"]) == 1
    assert "minha pergunta" in json.dumps(exported["channel_conversations"])
    assert visitor[VISITOR].partition(".")[2] not in json.dumps(exported, default=str)
    with _session() as session:
        digest = subject_hash(code)
        assert find_subject_ids(session, [digest]) == {digest: code}
    request = client.post(
        "/api/v1/data-subject-requests",
        json={"kind": "erase", "user_ids": [code], "confirm": [code]},
    )
    assert request.status_code == 202, request.text
    assert _read(client, channel_id, visitor).status_code == 401
    detail = client.get("/api/v1/data-subject-requests").json()
    [mine] = [item for item in detail if item["id"] == request.json()["id"]]
    assert mine["status"] == "done"
    receipt = client.get(f"/api/v1/data-subject-requests/{mine['id']}/receipt")
    assert "Sessões do chat do site" in receipt.text


def test_quem_abriu_o_chat_e_nao_escreveu_tambem_e_achado(client: TestClient) -> None:
    from app.data_subject_ids import find_subject_ids
    from app.data_subjects import subject_hash

    _, code = _visitor(client, _channel(client))
    with _session() as session:
        assert find_subject_ids(session, [subject_hash(code)]) == {subject_hash(code): code}


def test_formato_do_codigo_do_visitante() -> None:
    from app.data_subject_ids import InvalidSubjectIds, clean_subject_ids

    channel_id = uuid4()
    valid = [f"web:{channel_id}:v:{uuid4()}", f"web:{channel_id}:u:pessoa@exemplo.com"]
    assert clean_subject_ids(valid) == valid
    for wrong in (
        "web:x",
        f"web:{channel_id}",
        f"web:{channel_id}:v:pessoa",
        f"web:{channel_id}:u:",
        f"web:{channel_id}:z:{uuid4()}",
        f"web:{channel_id}:u:a:b",
    ):
        with pytest.raises(InvalidSubjectIds):
            clean_subject_ids([wrong])


def test_retencao_leva_a_sessao_parada(client: TestClient) -> None:
    from app.models.widget import WidgetVisitor
    from app.retention import purge

    _, code = _visitor(client, _channel(client))
    with _session() as session:
        session.execute(
            update(WidgetVisitor)
            .where(WidgetVisitor.user_id == code)
            .values(last_seen_at=datetime.now(UTC) - timedelta(days=40))
        )
        session.commit()
    assert purge(datetime.now(UTC), 30)["widget_visitors"] == 1


# --- limites e teto ----------------------------------------------------------------------


def test_limite_por_minuto_do_visitante_nao_trava_o_outro(client: TestClient) -> None:
    from app.routers.widget_public import MESSAGES_PER_VISITOR

    channel_id = _channel(client)
    noisy, _ = _visitor(client, channel_id)
    quiet, _ = _visitor(client, channel_id)
    codes = [_say(client, channel_id, noisy).status_code for _ in range(MESSAGES_PER_VISITOR + 1)]
    assert codes == [202] * MESSAGES_PER_VISITOR + [429]
    assert _say(client, channel_id, quiet).status_code == 202


def test_limites_do_dia_por_visitante_e_por_canal(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.routers.widget_public as public

    # cada visitante numa rede, para o limite dos anônimos de uma rede não entrar na conta
    address = {"ip": "203.0.113.1"}
    monkeypatch.setattr(public, "known_client_ip", lambda request: address["ip"])
    channel_id = _channel(
        client, web_settings=_settings(daily_messages_per_visitor=2, daily_messages=3)
    )
    first, _ = _visitor(client, channel_id)
    second, _ = _visitor(client, channel_id)
    assert [_say(client, channel_id, first).status_code for _ in range(2)] == [202, 202]
    refused = _say(client, channel_id, first)
    assert (refused.status_code, _code(refused)) == (429, "daily_limit")
    address["ip"] = "203.0.113.2"
    assert _say(client, channel_id, second).status_code == 202
    # o canal todo chegou ao limite: trocar de visitante não adianta
    address["ip"] = "203.0.113.3"
    third, _ = _visitor(client, channel_id)
    assert _code(_say(client, channel_id, third)) == "daily_limit"
    assert script["calls"] == 3


def test_identificado_nao_multiplica_o_limite_com_aparelhos(client: TestClient) -> None:
    channel_id = _channel(client, web_settings=_settings(daily_messages_per_visitor=1))
    key = _identity_key(client, channel_id)
    phone, _ = _visitor(client, channel_id, _sign(key, channel_id, "pessoa-1"))
    laptop, _ = _visitor(client, channel_id, _sign(key, channel_id, "pessoa-1"))
    assert _say(client, channel_id, phone).status_code == 202
    assert _code(_say(client, channel_id, laptop)) == "daily_limit"


def test_limite_por_ip_confiavel(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.routers.widget_public as public

    channel_id = _channel(client)
    address = {"ip": "203.0.113.9"}
    monkeypatch.setattr(public, "known_client_ip", lambda request: address["ip"])
    codes = [_enter(client, channel_id).status_code for _ in range(public.SESSIONS_PER_IP + 1)]
    assert codes == [200] * public.SESSIONS_PER_IP + [429]
    address["ip"] = "203.0.113.10"
    assert _enter(client, channel_id).status_code == 200


def test_anonimos_de_uma_rede_nao_gastam_o_dia_do_canal(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Trocar de sessão, ou de endereço dentro da mesma rede IPv6, não renova o limite."""
    import app.routers.widget_public as public

    channel_id = _channel(
        client, web_settings=_settings(daily_messages_per_visitor=2, daily_messages=16)
    )
    address = {"ip": ""}
    monkeypatch.setattr(public, "known_client_ip", lambda request: address["ip"])
    codes = []
    for number in range(1, 7):
        address["ip"] = f"2001:db8:0:1::{number}"
        visitor, _ = _visitor(client, channel_id)
        codes.append(_say(client, channel_id, visitor))
    # um quarto do dia do canal
    assert [sent.status_code for sent in codes] == [202] * 4 + [429] * 2
    assert _code(codes[-1]) == "daily_limit"
    # quem o site identificou não paga pelos anônimos da mesma rede
    person = _sign(_identity_key(client, channel_id), channel_id, "pessoa-1")
    identified, _ = _visitor(client, channel_id, person)
    assert _say(client, channel_id, identified).status_code == 202
    address["ip"] = "2001:db8:0:2::1"
    neighbour, _ = _visitor(client, channel_id)
    assert _say(client, channel_id, neighbour).status_code == 202


def test_teto_do_canal_vale_para_todos_os_visitantes(client: TestClient) -> None:
    from app.channels.budget import CHANNEL_LIMIT_MESSAGE

    channel_id = _channel(client, web_settings=_settings(monthly_usd=1))
    first, _ = _visitor(client, channel_id)
    second, _ = _visitor(client, channel_id)
    # um milhão de tokens de entrada do modelo do teste custa um dólar
    script["tokens"] = 1_000_000
    _say(client, channel_id, first).raise_for_status()
    assert _spend(channel_id) == pytest.approx(1)
    _say(client, channel_id, second).raise_for_status()
    assert _lines(client, channel_id, second)[-1][1] == CHANNEL_LIMIT_MESSAGE
    assert script["calls"] == 1
    # o teto é deste canal: o mesmo agente segue atendendo por outro
    _update(client, channel_id, web_settings=_settings(monthly_usd=3)).raise_for_status()
    _say(client, channel_id, second).raise_for_status()
    assert script["calls"] == 2


def test_teto_por_pessoa_tambem_vale(client: TestClient) -> None:
    from app.person_budget import PERSON_BUDGET_MESSAGE

    channel_id = _channel(client, person_monthly_usd=0.5)
    first, _ = _visitor(client, channel_id)
    second, _ = _visitor(client, channel_id)
    script["tokens"] = 1_000_000
    _say(client, channel_id, first).raise_for_status()
    _say(client, channel_id, first).raise_for_status()
    assert _lines(client, channel_id, first)[-1][1] == PERSON_BUDGET_MESSAGE
    _say(client, channel_id, second).raise_for_status()
    assert script["calls"] == 2


def test_respostas_simultaneas_dividem_o_saldo(client: TestClient) -> None:
    """A soma do que as respostas em andamento podem gastar nunca passa do saldo."""
    from app.channels.budget import RESERVED
    from app.models.channel import ChannelMessage

    channel_id = _channel(client, web_settings=_settings(monthly_usd=2))
    visitors = [_visitor(client, channel_id)[0] for _ in range(5)]
    script["delay"] = 1.5
    with ThreadPoolExecutor(5) as pool:
        codes = list(pool.map(lambda v: _say(client, channel_id, v).status_code, visitors))
    assert codes == [202] * 5
    with _session() as session:
        reserved = [
            float((message.meta or {})[RESERVED])
            for message in session.scalars(
                select(ChannelMessage).where(
                    ChannelMessage.channel_id == UUID(channel_id),
                    ChannelMessage.direction == "in",
                )
            )
        ]
    assert len(reserved) == 5 and sum(reserved) <= 2
    # cada uma viu a reserva das outras: nenhuma recebeu a mesma parte
    assert len(set(reserved)) == 5


def test_reserva_vira_o_teto_do_run(client: TestClient) -> None:
    from app.agents.run_cost import CostCap
    from app.channels.service import _responder
    from app.models.config import AgentConfig

    config_id = _agent(client)
    with _session() as session:
        config = session.get_one(AgentConfig, UUID(config_id))
    caps: list[float] = []
    original = CostCap.hooks
    patched = pytest.MonkeyPatch()
    patched.setattr(CostCap, "hooks", lambda self: caps.append(self.limit_usd) or original(self))
    _responder(config, str(uuid4()), "web:x:v:y", 0.25)
    _responder(config, str(uuid4()), "whatsapp:5511900000001")
    patched.undo()
    assert caps == [0.25]


def test_resposta_cancelada_segura_a_reserva_ate_terminar(client: TestClient) -> None:
    """O modelo segue rodando depois do pedido de cancelamento: o saldo dela não está livre."""
    from app.channels import budget, service
    from app.models.channel import ChannelMessage

    channel_id = _channel(client, web_settings=_settings(monthly_usd=8))
    message_ids = []
    for _ in range(2):
        visitor, _ = _visitor(client, channel_id)
        _say(client, channel_id, visitor).raise_for_status()
    now = datetime.now(UTC).timestamp()
    with _session() as session:
        first, second = session.scalars(
            select(ChannelMessage).where(
                ChannelMessage.channel_id == UUID(channel_id), ChannelMessage.direction == "in"
            )
        )
        first.status = service.CANCEL_REQUESTED
        first.meta = {**first.meta, budget.RESERVED: 4.0, "processing_since": now}
        second.status = service.PROCESSING
        message_ids = [first.id, second.id]
        session.commit()
    share = budget.reserve(UUID(channel_id), message_ids[1])
    assert share == pytest.approx(4 / budget.RESERVED_FRACTION, abs=0.01)

    # um processo que caiu no meio não prende o saldo para sempre
    with _session() as session:
        stuck = session.get_one(ChannelMessage, message_ids[0])
        stuck.meta = {**stuck.meta, "processing_since": now - 3600}
        session.commit()
    share = budget.reserve(UUID(channel_id), message_ids[1])
    assert share == pytest.approx(8 / budget.RESERVED_FRACTION, abs=0.01)


@pytest.mark.parametrize("change", ["rotate", "remove"])
def test_troca_da_chave_alcanca_a_sessao_que_abria_ao_mesmo_tempo(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    """Quem conferiu a assinatura com a chave antiga não escapa do corte dela."""
    from threading import Thread

    from app.widget import visitors

    channel_id = _channel(client)
    identity = _sign(_identity_key(client, channel_id), channel_id, "pessoa-1")
    path = f"/api/v1/channels/{channel_id}/identity-key"
    changed: list[int] = []

    def change_key() -> None:
        response = client.post(path) if change == "rotate" else client.delete(path)
        changed.append(response.status_code)

    worker = Thread(target=change_key)
    check_person = visitors.person_of

    def key_changes_after_the_check(*args: Any) -> str:
        person = check_person(*args)
        worker.start()
        # sem a trava, a troca termina aqui; com ela, espera a sessão ser gravada
        worker.join(1)
        return person

    monkeypatch.setattr(visitors, "person_of", key_changes_after_the_check)
    visitor, _ = _visitor(client, channel_id, identity)
    worker.join(10)
    assert len(changed) == 1 and changed[0] < 300
    assert _read(client, channel_id, visitor).status_code == 401
