"""Link de teste compartilhável (ADR-0059): criação, conversa do visitante, limites e corte."""

import asyncio
import json
import logging
import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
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
from tests import mcp_fake_server
from tests.fake_models import DelegatingModel, tool_args
from tests.mcp_fake_server import TOKEN, discover_and_approve
from tests.test_evals_auditoria import _h, _pair

HAIKU = "claude-haiku-4-5"
CANCEL, SEARCH = "crm_cancelar_assinatura", "crm_buscar_cliente"
VISITOR = "X-Share-Visitor"
PASSWORD = "senha-do-cliente"
# o que o modelo falso faz em cada teste, e o que ele recebeu
script: dict[str, Any] = {}
seen: list[dict[str, Any]] = []


@dataclass
class VisitorModel(DelegatingModel):
    """Delega ou chama a ferramenta que tiver; senão responde o texto do teste."""

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        messages = kwargs.get("messages") or []
        tools = kwargs.get("tools") or []
        seen.append(
            {
                "tools": [tool["function"]["name"] for tool in tools],
                "texts": [str(message.content or "") for message in messages],
            }
        )
        await asyncio.sleep(script["delay"])
        if script["error"]:
            raise RuntimeError(script["error"])
        response = self._respond(messages, tools)
        if response.content == "sem ferramenta para isso":
            response.content = script["reply"]
        tokens = script["tokens"]
        response.response_usage = MessageMetrics(input_tokens=tokens, total_tokens=tokens)
        return response


def _model(model_id: str, *_: Any, **__: Any) -> Any:
    return VisitorModel(
        id=model_id,
        member_id=script["member"],
        member_tool=script["tool"],
        member_tool_args=tool_args(cliente_id="42"),
    )


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    import app.agents.factory as factory
    import app.agents.models_map as models_map

    private, public = _pair()
    patched = pytest.MonkeyPatch()
    with (
        PostgresContainer("pgvector/pgvector:pg17") as pg,
        mcp_fake_server.running_server() as mcp_url,
    ):
        for name, value in {
            "DATABASE_URL": pg.get_connection_url().replace("psycopg2", "psycopg"),
            "JWT_PRIVATE_KEY": private,
            "JWT_PUBLIC_KEY": public,
            "MCP_SECRETS_KEY": Fernet.generate_key().decode(),
            "MCP_ALLOWED_HOSTS": "127.0.0.1",
            "ANTHROPIC_API_KEY": "chave-de-teste",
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
            server = test_client.post(
                "/api/v1/mcp-servers",
                json={
                    "name": "crm",
                    "slug": "crm",
                    "url": mcp_url,
                    "headers": {"Authorization": f"Bearer {TOKEN}"},
                },
            )
            script["server"] = server.raise_for_status().json()["id"]
            discover_and_approve(test_client, f"/api/v1/mcp-servers/{script['server']}")
            yield test_client
        patched.undo()
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _clean(client: TestClient) -> None:
    from app.rate_limit import MemoryRateLimiter

    mcp_fake_server.calls.clear()
    seen.clear()
    script.update(tool="", member="", reply="O prazo é de 30 dias.", tokens=10, delay=0, error="")
    # cada teste começa com a cota por minuto cheia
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


def _save(client: TestClient, config_id: str, payload: dict[str, Any]) -> str:
    """Salva o rascunho e devolve o id da versão."""
    body = {"name": "Atendimento", "description": "Use para testes", "payload": payload}
    saved = client.put(f"/api/v1/configs/{config_id}/draft", json=body).raise_for_status()
    return str(saved.json()["id"])


def _publish(client: TestClient, config_id: str) -> str:
    client.post(f"/api/v1/configs/{config_id}/publish").raise_for_status()
    with _session() as session:
        from app.models.config import AgentConfig

        config = session.get(AgentConfig, UUID(config_id))
        assert config is not None
        return str(config.current_version_id)


def _config(
    client: TestClient, payload: dict[str, Any] | None = None, kind: str = "agent"
) -> tuple[str, str]:
    """Config publicado; devolve o id dele e o da versão."""
    body = {"name": f"recurso {uuid4().hex[:8]}", "description": "Use para testes", "kind": kind}
    config_id = str(client.post("/api/v1/configs", json=body).raise_for_status().json()["id"])
    _save(client, config_id, payload or {"model_id": HAIKU})
    return config_id, _publish(client, config_id)


def _with_tools(*tools: str, confirm: tuple[str, ...] = ()) -> dict[str, Any]:
    binding = {
        "server_id": script["server"],
        "tools": list(tools),
        "require_confirmation": list(confirm),
    }
    return {"model_id": HAIKU, "mcp_servers": [binding]}


def _create(client: TestClient, config_id: str, version_id: str, **fields: Any) -> Any:
    body = {"version_id": version_id, "title": "Atendimento em teste", **fields}
    return client.post(f"/api/v1/configs/{config_id}/share-links", json=body)


def _link(client: TestClient, config_id: str, version_id: str, **fields: Any) -> tuple[str, str]:
    """Link criado: o id e o segredo do endereço."""
    created = _create(client, config_id, version_id, **fields)
    assert created.status_code == 201, created.text
    path, _, secret = created.json()["link"].partition("#")
    assert path.endswith(f"/teste/{created.json()['id']}")
    return str(created.json()["id"]), secret


# o visitante não tem conta: nenhuma chamada dele leva Authorization
ANONYMOUS = {"Authorization": ""}


def _open(client: TestClient, link_id: str, secret: str, password: str | None = None) -> Any:
    body = {"secret": secret, "password": password}
    return client.post(f"/share/{link_id}/open", json=body, headers=ANONYMOUS)


def _enter(client: TestClient, link_id: str, secret: str) -> tuple[dict[str, str], str]:
    """Visitante novo: os cabeçalhos dele e o código do titular."""
    opened = _open(client, link_id, secret)
    assert opened.status_code == 200, opened.text
    return {**ANONYMOUS, VISITOR: opened.json()["credential"]}, str(opened.json()["code"])


def _say(client: TestClient, link_id: str, visitor: dict[str, str], text: str = "Qual?") -> Any:
    return client.post(f"/share/{link_id}/messages", json={"text": text}, headers=visitor)


def _conversation(client: TestClient, link_id: str, visitor: dict[str, str]) -> Any:
    return client.get(f"/share/{link_id}/conversation", headers=visitor)


def _runs(link_id: str) -> list[Any]:
    from app.models.run import AgentRun

    with _session() as session:
        query = select(AgentRun).where(AgentRun.share_link_id == UUID(link_id))
        return list(session.scalars(query.order_by(AgentRun.created_at)))


def _code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


def _wait(condition: Any, message: str) -> None:
    deadline = time.monotonic() + 15
    while not condition():
        assert time.monotonic() < deadline, message
        time.sleep(0.05)


# --- criação e revogação -----------------------------------------------------------------


def test_so_owner_e_editor_criam_leem_e_revogam(client: TestClient) -> None:
    config_id, version_id = _config(client)
    root = f"/api/v1/configs/{config_id}/share-links"
    body = {"version_id": version_id, "title": "Teste"}
    integration = _h("integration:" + str(uuid4()), [f"agents:{config_id}:run"])
    for refused in (_role("viewer"), integration):
        assert client.post(root, json=body, headers=refused).status_code == 403
        assert client.get(root, headers=refused).status_code == 403
        assert client.delete(f"{root}/{uuid4()}", headers=refused).status_code == 403
        assert client.get(f"{root}/{uuid4()}/turns", headers=refused).status_code == 403
    assert client.post(root, json=body, headers=ANONYMOUS).status_code == 401
    for allowed in (_role("editor"), _owner()):
        created = client.post(root, json=body, headers=allowed)
        assert created.status_code == 201, created.text
        link_id = created.json()["id"]
        assert client.delete(f"{root}/{link_id}", headers=allowed).status_code == 204


def test_limites_da_criacao(client: TestClient) -> None:
    config_id, version_id = _config(client)
    for field, value in (
        ("expires_in_days", 31),
        ("expires_in_days", 0),
        ("max_messages", 0),
        ("max_cost_usd", 0),
        ("title", "  "),
        ("password", "curta"),
    ):
        refused = _create(client, config_id, version_id, **{field: value})
        assert refused.status_code == 422, field
        # o valor recusado não volta: podia ser a senha
        assert refused.json() == {"detail": f"Confira os campos: {field}"}
    _, other_version = _config(client)
    assert _create(client, config_id, other_version).status_code == 404
    link_id, _ = _link(client, config_id, version_id, expires_in_days=30)
    [listed] = client.get(f"/api/v1/configs/{config_id}/share-links").json()
    assert listed["id"] == link_id and listed["status"] == "active"
    validity = datetime.fromisoformat(listed["expires_at"]) - datetime.now(UTC)
    assert timedelta(days=29) < validity <= timedelta(days=30)


def test_segredo_e_senha_nao_ficam_em_lugar_nenhum(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    from app.models.audit import AuditEvent
    from app.models.share import ShareLink, ShareVisitor

    config_id, version_id = _config(client)
    with caplog.at_level(logging.DEBUG):
        link_id, secret = _link(client, config_id, version_id, password=PASSWORD)
        wrong = _open(client, link_id, secret, "outra-senha-qualquer")
        opened = _open(client, link_id, secret, PASSWORD)
        credential = opened.json()["credential"]
        visitor = {**ANONYMOUS, VISITOR: credential}
        _say(client, link_id, visitor).raise_for_status()
        history = _conversation(client, link_id, visitor)
        listed = client.get(f"/api/v1/configs/{config_id}/share-links")
        client.delete(f"/api/v1/configs/{config_id}/share-links/{link_id}").raise_for_status()
    token = credential.partition(".")[2]
    with _session() as session:
        link = session.get(ShareLink, UUID(link_id))
        assert link is not None
        visitors = session.scalars(select(ShareVisitor).where(ShareVisitor.link_id == link.id))
        rows = [
            [str(getattr(row, column.key)) for column in row.__table__.columns]
            for row in [link, *visitors]
        ]
        trail = [
            (event.action, json.dumps(event.detail, default=str))
            for event in session.scalars(
                select(AuditEvent).where(AuditEvent.action.contains("share"))
            )
        ]
    # criação e revogação entram na trilha; a conversa do visitante, não
    prefix = "/api/v1/configs/{config_id}/share-links"
    assert (f"POST {prefix}") in [action for action, _ in trail]
    assert f"DELETE {prefix}/{{link_id}}" in [action for action, _ in trail]
    assert not [action for action, _ in trail if " /share/" in action]
    logs = "\n".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)
    everything = [json.dumps(rows), json.dumps(trail), logs, wrong.text, history.text, listed.text]
    for hidden in (secret, PASSWORD, token):
        assert not [text for text in everything if hidden in text]
    assert opened.headers["x-robots-tag"].startswith("noindex")
    assert opened.headers["cache-control"] == "no-store"


def test_revogar_corta_na_mensagem_seguinte(client: TestClient) -> None:
    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id)
    visitor, _ = _enter(client, link_id, secret)
    _say(client, link_id, visitor).raise_for_status()
    client.delete(f"/api/v1/configs/{config_id}/share-links/{link_id}").raise_for_status()
    refused = [
        _say(client, link_id, visitor),
        _conversation(client, link_id, visitor),
        _open(client, link_id, secret),
        # link que nunca existiu responde igual
        _open(client, str(uuid4()), secret),
    ]
    assert [response.status_code for response in refused] == [404] * 4
    assert len({response.text for response in refused}) == 1
    assert len(seen) == 1


def test_revogar_durante_a_resposta_nao_entrega_e_para_o_run(client: TestClient) -> None:
    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id)
    visitor, _ = _enter(client, link_id, secret)
    script["delay"] = 3
    with ThreadPoolExecutor(max_workers=1) as pool:
        waiting = pool.submit(_say, client, link_id, visitor)
        _wait(lambda: seen, "o modelo não foi chamado")
        client.delete(f"/api/v1/configs/{config_id}/share-links/{link_id}").raise_for_status()
        refused = waiting.result(timeout=30)
    assert refused.status_code == 404
    assert script["reply"] not in refused.text
    [run] = _runs(link_id)
    assert run.status == "cancelled"


def test_link_vencido_e_recurso_arquivado_nao_respondem(client: TestClient) -> None:
    from app.models.config import AgentConfig
    from app.models.share import ShareLink

    config_id, version_id = _config(client)
    expired, expired_secret = _link(client, config_id, version_id)
    live, live_secret = _link(client, config_id, version_id)
    with _session() as session:
        past = datetime.now(UTC) - timedelta(seconds=1)
        session.execute(
            update(ShareLink).where(ShareLink.id == UUID(expired)).values(expires_at=past)
        )
        session.commit()
    assert _open(client, expired, expired_secret).status_code == 404
    visitor, _ = _enter(client, live, live_secret)
    client.post(f"/api/v1/configs/{config_id}/archive").raise_for_status()
    assert _say(client, live, visitor).status_code == 404
    assert _create(client, config_id, version_id).status_code == 409
    with _session() as session:
        config = session.get(AgentConfig, UUID(config_id))
        assert config is not None and config.archived_at is not None


# --- versão fixa -------------------------------------------------------------------------


def _instructions(text: str) -> dict[str, Any]:
    return {"model_id": HAIKU, "instructions": {"persona": text}}


def test_link_de_rascunho_e_de_publicada_ficam_na_versao(client: TestClient) -> None:
    config_id, published = _config(client, _instructions("PRIMEIRA VERSAO"))
    draft = _save(client, config_id, _instructions("RASCUNHO UM"))
    links = {
        "PRIMEIRA VERSAO": _link(client, config_id, published),
        "RASCUNHO UM": _link(client, config_id, draft),
    }
    # o rascunho é editado e publicado depois: nenhum dos dois links muda
    _save(client, config_id, _instructions("RASCUNHO DOIS"))
    _publish(client, config_id)
    for expected, (link_id, secret) in links.items():
        visitor, _ = _enter(client, link_id, secret)
        seen.clear()
        _say(client, link_id, visitor).raise_for_status()
        assert expected in " ".join(seen[0]["texts"])
        assert "RASCUNHO DOIS" not in " ".join(seen[0]["texts"])


def test_membro_do_time_fica_na_versao_de_quando_o_link_nasceu(client: TestClient) -> None:
    member, _ = _config(client, _instructions("MEMBRO ANTIGO"))
    team, version_id = _config(
        client, {"model_id": HAIKU, "team": {"members": [{"agent_id": member}]}}, "team"
    )
    link_id, secret = _link(client, team, version_id)
    _save(client, member, _instructions("MEMBRO NOVO"))
    _publish(client, member)
    visitor, _ = _enter(client, link_id, secret)
    script["member"] = member
    reply = _say(client, link_id, visitor).raise_for_status().json()
    assert reply["status"] == "answered"
    received = " ".join(text for call in seen for text in call["texts"])
    assert "MEMBRO ANTIGO" in received and "MEMBRO NOVO" not in received


def test_workflow_roda_pelo_link_com_as_etapas_marcadas(client: TestClient) -> None:
    from app.models.usage import UsageEvent

    agent, _ = _config(client)
    step = {"type": "step", "name": "responde", "agent_id": agent}
    workflow, version_id = _config(client, {"workflow": {"steps": [step]}}, "workflow")
    link_id, secret = _link(client, workflow, version_id)
    visitor, code = _enter(client, link_id, secret)
    reply = _say(client, link_id, visitor).raise_for_status().json()
    assert (reply["status"], reply["text"]) == ("answered", script["reply"])
    runs = _runs(link_id)
    assert {str(run.agent_config_id) for run in runs} == {agent, workflow}
    assert {run.user_id for run in runs} == {code}
    with _session() as session:
        query = select(func.count()).where(UsageEvent.share_link_id == UUID(link_id))
        assert session.scalar(query) == 1
    [turn] = client.get(f"/api/v1/configs/{workflow}/share-links/{link_id}/turns").json()["turns"]
    assert turn["answer"] == script["reply"] and turn["can_become_case"] is False


def test_workflow_com_revisao_e_modelo_sem_preco_sao_recusados(client: TestClient) -> None:
    agent, _ = _config(client)
    step = {"type": "step", "name": "responde", "agent_id": agent, "review": {"when": "after"}}
    workflow, version_id = _config(client, {"workflow": {"steps": [step]}}, "workflow")
    refused = _create(client, workflow, version_id)
    assert refused.status_code == 422 and "revisão humana" in refused.json()["detail"]
    preview = client.get(
        f"/api/v1/configs/{workflow}/share-links/preview", params={"version_id": version_id}
    )
    assert "revisão humana" in preview.json()["problem"]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.share.links.missing_prices", lambda models: tuple(models))
        config_id, version_id = _config(client)
        refused = _create(client, config_id, version_id)
        assert refused.status_code == 422 and HAIKU in refused.json()["detail"]


# --- ferramentas -------------------------------------------------------------------------


def test_ferramenta_que_altera_dados_exige_aceite_e_a_com_aprovacao_some(
    client: TestClient,
) -> None:
    payload = _with_tools("buscar_cliente", "cancelar_assinatura", confirm=("cancelar_assinatura",))
    config_id, version_id = _config(client, payload)
    root = f"/api/v1/configs/{config_id}/share-links"
    preview = client.get(f"{root}/preview", params={"version_id": version_id}).json()
    # o servidor não declarou a busca como leitura: ela conta como quem altera dados
    assert preview == {"writes": [SEARCH], "removed": [CANCEL], "problem": None}
    refused = _create(client, config_id, version_id)
    assert refused.status_code == 409 and SEARCH in refused.json()["detail"]
    assert client.get(root).json() == []

    link_id, secret = _link(client, config_id, version_id, accepted_tools=[SEARCH])
    visitor, _ = _enter(client, link_id, secret)
    script["tool"] = SEARCH
    reply = _say(client, link_id, visitor).raise_for_status().json()
    assert "Maria" in reply["text"]
    assert seen[0]["tools"] == [SEARCH]
    script["tool"] = CANCEL
    _say(client, link_id, visitor).raise_for_status()
    assert [name for name, _ in mcp_fake_server.calls] == ["buscar_cliente"]


def test_visitante_nao_tem_memoria(client: TestClient) -> None:
    payload = {"model_id": HAIKU, "memory": {"enabled": True}}
    config_id, version_id = _config(client, payload)
    link_id, secret = _link(client, config_id, version_id)
    visitor, code = _enter(client, link_id, secret)
    _say(client, link_id, visitor, "Meu nome é Ana e prefiro e-mail").raise_for_status()
    assert "update_user_memory" not in seen[0]["tools"]
    assert client.get(f"/api/v1/data-subjects/{code}").json()["counts"]["memories"] == 0
    # uma chamada só: nenhum modelo de memória rodou depois da resposta
    assert len(seen) == 1


# --- isolamento --------------------------------------------------------------------------


def test_visitante_nao_alcanca_outro_visitante_outro_link_nem_outra_rota(
    client: TestClient,
) -> None:
    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id)
    other_link, other_secret = _link(client, config_id, version_id)
    ana, ana_code = _enter(client, link_id, secret)
    bia, bia_code = _enter(client, link_id, secret)
    assert ana_code != bia_code and ana_code.startswith(f"share:{link_id}:")
    ana_run = _say(client, link_id, ana, "Segredo da Ana").json()["run_id"]

    # a segunda conversa não recebe nada da primeira
    seen.clear()
    _say(client, link_id, bia, "Oi").raise_for_status()
    assert "Segredo da Ana" not in " ".join(seen[0]["texts"])
    assert "Segredo da Ana" not in _conversation(client, link_id, bia).text
    # mas a própria conversa continua
    seen.clear()
    _say(client, link_id, ana, "E agora?").raise_for_status()
    assert "Segredo da Ana" in " ".join(seen[0]["texts"])

    comment = {"rating": "bad"}
    path = f"/share/{link_id}/messages/{ana_run}/feedback"
    assert client.put(path, json=comment, headers=bia).status_code == 404

    # credencial da Ana com o id da Bia, em outro link, sem nada e adulterada
    ana_id, _, ana_token = ana[VISITOR].partition(".")
    bia_id = bia[VISITOR].partition(".")[0]
    for link, credential in (
        (link_id, f"{bia_id}.{ana_token}"),
        (other_link, ana[VISITOR]),
        (link_id, ""),
        (link_id, f"{ana_id}."),
        (link_id, "nao-e-uuid.x"),
    ):
        forged = {**ANONYMOUS, VISITOR: credential}
        for response in (_say(client, link, forged), _conversation(client, link, forged)):
            assert (response.status_code, _code(response)) == (401, "open_again")
    # segredo de um link não abre o outro
    assert _open(client, link_id, other_secret).status_code == 404

    # nem a credencial nem o segredo valem como token no resto da API
    for value in (ana[VISITOR], secret):
        headers = {"Authorization": f"Bearer {value}", VISITOR: ana[VISITOR]}
        for method, route in (
            ("GET", "/api/v1/configs"),
            ("GET", f"/api/v1/configs/{config_id}/share-links"),
            ("GET", "/sessions"),
            ("POST", f"/agents/{config_id}/runs"),
        ):
            assert client.request(method, route, headers=headers).status_code == 401, route


def test_conversa_do_visitante_volta_ao_recarregar(client: TestClient) -> None:
    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id, max_messages=5)
    visitor, code = _enter(client, link_id, secret)
    run_id = _say(client, link_id, visitor, "Qual o prazo?").json()["run_id"]
    conversation = _conversation(client, link_id, visitor).raise_for_status().json()
    assert conversation["title"] == "Atendimento em teste" and conversation["code"] == code
    assert conversation["messages_left"] == 4
    assert conversation["turns"] == [
        {
            "run_id": run_id,
            "status": "answered",
            "text": script["reply"],
            "message": "Qual o prazo?",
            "feedback": None,
        }
    ]


def test_erro_interno_e_guardrail_nao_vazam(client: TestClient) -> None:
    guardrails = {"blocked_topics": ["concorrente"]}
    config_id, version_id = _config(client, {"model_id": HAIKU, "guardrails": guardrails})
    link_id, secret = _link(client, config_id, version_id)
    visitor, _ = _enter(client, link_id, secret)
    blocked = _say(client, link_id, visitor, "Fale do concorrente").raise_for_status().json()
    assert blocked["status"] == "blocked" and seen == []
    script["error"] = f"{HAIKU} recusou a chave sk-interna em api.interna"
    failed = _say(client, link_id, visitor, "Oi").raise_for_status().json()
    assert failed["status"] == "failed"
    history = _conversation(client, link_id, visitor)
    assert [turn["status"] for turn in history.json()["turns"]] == ["blocked", "failed"]
    for text in (json.dumps(blocked), json.dumps(failed), history.text):
        for internal in (HAIKU, "sk-interna", "off_topic", "RuntimeError", config_id):
            assert internal not in text


# --- limites -----------------------------------------------------------------------------


def test_limite_de_mensagens_com_pedidos_simultaneos(client: TestClient) -> None:
    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id, max_messages=2)
    visitors = [_enter(client, link_id, secret)[0] for _ in range(6)]
    script["delay"] = 0.5
    with ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(pool.map(lambda v: _say(client, link_id, v).status_code, visitors))
    assert codes.count(200) == 2
    assert len(_runs(link_id)) == len(seen) == 2
    [listed] = client.get(f"/api/v1/configs/{config_id}/share-links").json()
    assert (listed["messages_used"], listed["status"]) == (2, "exhausted")
    last = _say(client, link_id, visitors[0])
    assert (last.status_code, _code(last)) == (429, "limit_reached")


def test_uma_resposta_por_visitante_e_tres_por_link(client: TestClient) -> None:
    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id)
    visitors = [_enter(client, link_id, secret)[0] for _ in range(5)]
    script["delay"] = 1.5
    with ThreadPoolExecutor(max_workers=5) as pool:
        same_visitor = list(pool.map(lambda _: _say(client, link_id, visitors[0]), range(3)))
        assert sorted(r.status_code for r in same_visitor) == [200, 409, 409]
        everyone = list(pool.map(lambda v: _say(client, link_id, v), visitors))
    assert sorted(r.status_code for r in everyone) == [200, 200, 200, 409, 409]
    assert {_code(r) for r in everyone if r.status_code == 409} == {"busy"}
    # a recusa não gasta mensagem
    [listed] = client.get(f"/api/v1/configs/{config_id}/share-links").json()
    assert listed["messages_used"] == 4


def test_teto_de_custo_vem_do_consumo_gravado(client: TestClient) -> None:
    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id, max_cost_usd=0.5)
    visitor, _ = _enter(client, link_id, secret)
    # Haiku custa US$ 1 por milhão de tokens de entrada
    script["tokens"] = 300_000
    assert _say(client, link_id, visitor).status_code == 200
    # US$ 0,30 gastos: ainda passa, e esta leva o total a US$ 0,60
    assert _say(client, link_id, visitor).status_code == 200
    refused = _say(client, link_id, visitor)
    assert (refused.status_code, _code(refused)) == (429, "limit_reached")
    [listed] = client.get(f"/api/v1/configs/{config_id}/share-links").json()
    assert listed["spent_usd"] == pytest.approx(0.6)
    # e conta no orçamento do agente, porque é gasto de verdade
    from app.budget import month_spend

    with _session() as session:
        assert month_spend(session, UUID(config_id)) == pytest.approx(0.6)


def test_saldo_do_link_para_o_run_antes_da_ferramenta(client: TestClient) -> None:
    config_id, version_id = _config(client, _with_tools("buscar_cliente"))
    link_id, secret = _link(
        client, config_id, version_id, max_cost_usd=0.1, accepted_tools=[SEARCH]
    )
    visitor, _ = _enter(client, link_id, secret)
    script.update(tool=SEARCH, tokens=200_000)
    _say(client, link_id, visitor).raise_for_status()
    # a primeira chamada ao modelo já passou do saldo: a ferramenta e a segunda não rodam
    assert mcp_fake_server.calls == [] and len(seen) == 1


def test_teto_vale_entre_as_etapas_do_workflow(client: TestClient) -> None:
    agent, _ = _config(client)
    steps = [{"type": "step", "name": f"etapa {n}", "agent_id": agent} for n in range(3)]
    workflow, version_id = _config(client, {"workflow": {"steps": steps}}, "workflow")
    link_id, secret = _link(client, workflow, version_id, max_cost_usd=0.1)
    visitor, _ = _enter(client, link_id, secret)
    script["tokens"] = 200_000
    reply = _say(client, link_id, visitor).raise_for_status().json()
    assert len(seen) == 1
    assert reply["status"] != "answered"
    assert script["reply"] not in reply["text"]


def test_senha_do_link_com_tentativas_limitadas(client: TestClient) -> None:
    from app.routers.share_public import PASSWORD_PER_LINK

    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id, password=PASSWORD)
    missing = _open(client, link_id, secret)
    assert (missing.status_code, _code(missing)) == (401, "password_required")
    # sem o segredo, a senha certa não diz nem que o link existe
    assert _open(client, link_id, "errado", PASSWORD).status_code == 404
    codes = [
        _open(client, link_id, secret, f"tentativa-{n}").status_code
        for n in range(PASSWORD_PER_LINK + 1)
    ]
    assert codes[0] == 401 and codes[-1] == 429
    # com a cota estourada, nem a senha certa entra até a janela passar
    assert _open(client, link_id, secret, PASSWORD).status_code == 429


def test_limite_por_ip_usa_so_o_ip_confiavel(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.routers.share_public import OPEN_PER_IP

    unknown = str(uuid4())
    # cabeçalho cru de quem não é proxy confiável não muda o balde
    monkeypatch.setattr("app.proxy._peer", lambda request: "203.0.113.9")
    codes = [
        client.post(
            f"/share/{unknown}/open",
            json={"secret": "x"},
            headers={**ANONYMOUS, "X-Forwarded-For": f"198.51.100.{n}"},
        ).status_code
        for n in range(OPEN_PER_IP + 1)
    ]
    assert codes == [404] * OPEN_PER_IP + [429]


def test_corpo_grande_e_invalido_sao_recusados_sem_eco(client: TestClient) -> None:
    link_id = str(uuid4())
    huge = _open(client, link_id, "s" * 70_000)
    assert (huge.status_code, _code(huge)) == (413, "too_long")
    invalid = _open(client, link_id, "segredo-longo-" * 20)
    assert invalid.status_code == 422 and "segredo-longo" not in invalid.text


# --- fora dos números, comentário e caso -------------------------------------------------


def test_execucoes_do_link_ficam_fora_das_conversas(client: TestClient) -> None:
    from app.alerts import recent_runs

    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id)
    visitor, _ = _enter(client, link_id, secret)
    run_id = _say(client, link_id, visitor).json()["run_id"]
    client.put(
        f"/share/{link_id}/messages/{run_id}/feedback", json={"rating": "bad"}, headers=visitor
    ).raise_for_status()

    assert client.get(f"/api/v1/configs/{config_id}/runs").json()["items"] == []
    results = client.get("/api/v1/results", params={"config_id": config_id})
    assert results.status_code == 200, results.text
    total = results.json()["total"]
    assert total["conversations"] == total["runs"] == 0
    assert not total.get("cost") and script["reply"] not in results.text
    assert '"bad":1' not in results.text.replace(" ", "")
    session_id = _runs(link_id)[0].session_id
    assert client.get(f"/api/v1/sessions/{session_id}").status_code == 404
    # e a rota de avaliação das conversas não o aceita
    rate = client.post(f"/api/v1/runs/{run_id}/feedback", json={"rating": "good"})
    assert rate.status_code == 404
    with _session() as session:
        # erro ou lentidão no link não acende o alerta de quem está em produção
        alerted = {recent.config_id for recent in recent_runs(session, datetime.now(UTC), 60)}
        assert UUID(config_id) not in alerted


def test_comentario_aparece_no_agente_e_vira_caso(client: TestClient) -> None:
    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id)
    visitor, code = _enter(client, link_id, secret)
    _say(client, link_id, visitor, "Oi").raise_for_status()
    run_id = _say(client, link_id, visitor, "Qual o prazo?").json()["run_id"]
    path = f"/share/{link_id}/messages/{run_id}/feedback"
    first = {"rating": "good"}
    second = {
        "rating": "bad",
        "reason": "incorrect",
        "comment": "Errado, me escreva em ana@exemplo.com",
    }
    for body in (first, second):
        assert client.put(path, json=body, headers=visitor).status_code == 204
    root = f"/api/v1/configs/{config_id}/share-links"
    [listed] = client.get(root).json()
    assert (listed["comments"], listed["visitors"]) == (1, 1)

    editor = _role("editor")
    page = client.get(f"{root}/{link_id}/turns", params={"commented": True}, headers=editor)
    [turn] = page.raise_for_status().json()["turns"]
    assert (turn["message"], turn["answer"]) == ("Qual o prazo?", script["reply"])
    assert turn["visitor"] == code and turn["can_become_case"] is True
    assert (turn["feedback"]["rating"], turn["feedback"]["reason"]) == ("bad", "incorrect")
    assert "ana@exemplo.com" not in page.text

    # o editor não é dono da conversa, e mesmo assim o caso sai pelo caminho de sempre
    cases = f"/api/v1/configs/{config_id}/eval-cases"
    suggestion = client.get(f"{cases}/suggestion", params={"run_id": run_id}, headers=editor)
    assert suggestion.status_code == 200, suggestion.text
    found = suggestion.json()
    assert (found["input"], found["context"]) == ("Qual o prazo?", ["Oi"])
    # avaliada como ruim: a resposta não vira referência
    assert found["judge_criteria"] is None
    saved = client.post(
        cases,
        json={key: found[key] for key in ("name", "input", "context", "checks", "source_run_id")},
        headers=editor,
    )
    assert saved.status_code == 201, saved.text
    assert saved.json()["source_run_id"] == run_id


def test_paginas_de_mensagens_sem_repetir_nem_pular(client: TestClient) -> None:
    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id)
    visitor, _ = _enter(client, link_id, secret)
    for number in range(5):
        _say(client, link_id, visitor, f"mensagem {number}").raise_for_status()
    root = f"/api/v1/configs/{config_id}/share-links/{link_id}/turns"
    messages: list[str] = []
    before: str | None = None
    while True:
        params = {"limit": 2, **({"before": before} if before else {})}
        page = client.get(root, params=params).raise_for_status().json()
        messages += [turn["message"] for turn in page["turns"]]
        before = page["next_before"]
        if before is None:
            break
    assert messages == [f"mensagem {number}" for number in (4, 3, 2, 1, 0)]
    assert client.get(root, params={"before": str(uuid4())}).status_code == 404


# --- titular e retenção ------------------------------------------------------------------


def _erase(client: TestClient, code: str) -> dict[str, int]:
    from app.models.data_subject import DataSubjectRequest

    asked = client.post(f"/api/v1/data-subjects/{code}/erase", json={"confirm": code})
    assert asked.status_code == 202, asked.text
    with _session() as session:
        request = session.get(DataSubjectRequest, UUID(asked.json()["id"]))
        assert request is not None and request.status == "done", request and request.error
        return dict(request.counts or {})


def test_titular_exporta_e_apaga_a_conversa_do_link(client: TestClient) -> None:
    from app.data_subjects import build_export
    from app.models.feedback import RunFeedback

    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id, max_messages=3)
    ana, ana_code = _enter(client, link_id, secret)
    bia, bia_code = _enter(client, link_id, secret)
    run_id = _say(client, link_id, ana, "Conversa da Ana").json()["run_id"]
    client.put(
        f"/share/{link_id}/messages/{run_id}/feedback",
        json={"rating": "bad", "comment": "Comentário da Ana"},
        headers=ana,
    ).raise_for_status()
    _say(client, link_id, bia, "Conversa da Bia").raise_for_status()

    counts = client.get(f"/api/v1/data-subjects/{ana_code}").json()["counts"]
    assert (counts["share_visitors"], counts["agent_runs"], counts["run_feedback"]) == (1, 1, 1)
    exported = json.dumps(build_export(ana_code), default=str, ensure_ascii=False)
    assert "Conversa da Ana" in exported and "Comentário da Ana" in exported
    assert "Conversa da Bia" not in exported
    assert ana[VISITOR].partition(".")[2] not in exported and "token_hash" not in exported

    removed = _erase(client, ana_code)
    assert (removed["share_visitors"], removed["agent_runs"]) == (1, 1)
    after = client.get(f"/api/v1/data-subjects/{ana_code}").json()["counts"]
    assert not any(after.values())
    assert _code(_conversation(client, link_id, ana)) == "open_again"
    turns = client.get(f"/api/v1/configs/{config_id}/share-links/{link_id}/turns").text
    assert "Ana" not in turns and "Conversa da Bia" in turns and ana_code not in turns
    with _session() as session:
        [feedback] = session.scalars(select(RunFeedback).where(RunFeedback.run_id == run_id))
        assert feedback.rated_by is None and feedback.comment is None
    # apagar a conversa não devolve as mensagens gastas
    [listed] = client.get(f"/api/v1/configs/{config_id}/share-links").json()
    assert listed["messages_used"] == 2 and listed["spent_usd"] > 0
    assert client.get(f"/api/v1/data-subjects/{bia_code}").json()["counts"]["agent_runs"] == 1


def test_visitante_sem_mensagem_e_achado_para_refazer_o_pedido(client: TestClient) -> None:
    """Quem abriu o link e não escreveu só existe em `share_visitor`, que não guarda o código."""
    from app.data_subject_ids import find_subject_ids
    from app.data_subjects import subject_hash

    link_id, secret = _link(client, *_config(client))
    _, code = _enter(client, link_id, secret)
    digest = subject_hash(code)
    with _session() as session:
        assert find_subject_ids(session, [digest]) == {digest: code}


def test_exclusao_durante_a_resposta_nao_deixa_dado_para_tras(client: TestClient) -> None:
    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id)
    visitor, code = _enter(client, link_id, secret)
    script["delay"] = 3
    with ThreadPoolExecutor(max_workers=1) as pool:
        waiting = pool.submit(_say, client, link_id, visitor, "Vou pedir a exclusão")
        _wait(lambda: seen, "o modelo não foi chamado")
        _erase(client, code)
        refused = waiting.result(timeout=30)
    assert refused.status_code == 404
    assert not any(client.get(f"/api/v1/data-subjects/{code}").json()["counts"].values())
    [run] = _runs(link_id)
    assert run.user_id.startswith("apagado:")


def test_retencao_apaga_conversa_visitante_e_comentario(client: TestClient) -> None:
    from app import retention
    from app.models.share import ShareLink, ShareVisitor

    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id)
    visitor, code = _enter(client, link_id, secret)
    run_id = _say(client, link_id, visitor, "Conversa antiga").json()["run_id"]
    client.put(
        f"/share/{link_id}/messages/{run_id}/feedback",
        json={"rating": "bad", "comment": "Comentário antigo"},
        headers=visitor,
    ).raise_for_status()
    counts = retention.purge(datetime.now(UTC) + timedelta(days=40), 30)
    assert counts["share_visitors"] >= 1
    with _session() as session:
        gone = select(ShareVisitor).where(ShareVisitor.link_id == UUID(link_id))
        assert session.scalars(gone).all() == []
        # o link não tem dado de quem conversou: fica, com o que já foi gasto
        link = session.get(ShareLink, UUID(link_id))
        assert link is not None and link.messages_used == 1
    turns = client.get(f"/api/v1/configs/{config_id}/share-links/{link_id}/turns").json()["turns"]
    [turn] = turns
    assert (turn["visitor"], turn["message"], turn["answer"]) == (None, None, None)
    assert turn["feedback"] == {"rating": "bad", "reason": None, "comment": None}
    assert turn["can_become_case"] is False
    assert code not in json.dumps(turns)


@pytest.mark.parametrize("cut", ["revoked", "erased"])
def test_corte_durante_a_espera_por_vaga_nao_chama_o_modelo(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    """A mensagem aceita pode esperar vaga: o link e o titular valem de novo na hora de rodar."""
    import contextlib
    from collections.abc import AsyncIterator

    from app.share import chat

    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id)
    visitor, code = _enter(client, link_id, secret)
    built: list[Any] = []
    build = chat._target

    @contextlib.asynccontextmanager
    async def cut_while_waiting() -> AsyncIterator[None]:
        if cut == "revoked":
            path = f"/api/v1/configs/{config_id}/share-links/{link_id}"
            (await asyncio.to_thread(client.delete, path)).raise_for_status()
        else:
            await asyncio.to_thread(_erase, client, code)
        yield

    monkeypatch.setattr(chat, "_slot", cut_while_waiting)
    monkeypatch.setattr(chat, "_target", lambda turn: built.append(turn) or build(turn))
    assert _say(client, link_id, visitor).status_code == 404
    assert not built and not seen and not _runs(link_id)


def test_saldo_do_link_e_um_so_para_o_lider_e_os_membros(client: TestClient) -> None:
    """Cada um gasta menos que o saldo, mas a soma passa: a ferramenta do membro não roda."""
    member, _ = _config(client, _with_tools("buscar_cliente"))
    team, version_id = _config(
        client, {"model_id": HAIKU, "team": {"members": [{"agent_id": member}]}}, "team"
    )
    link_id, secret = _link(client, team, version_id, max_cost_usd=0.1, accepted_tools=[SEARCH])
    visitor, _ = _enter(client, link_id, secret)
    # US$ 0,06 por chamada: o líder delega, e a primeira chamada do membro chega a US$ 0,12
    script.update(member=member, tool=SEARCH, tokens=60_000)
    _say(client, link_id, visitor).raise_for_status()
    assert mcp_fake_server.calls == []


def test_vaga_do_link_nao_vence_com_a_resposta_na_fila(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import contextlib
    from collections.abc import AsyncIterator

    from app.models.share import ShareVisitor
    from app.share import chat, links

    config_id, version_id = _config(client)
    link_id, secret = _link(client, config_id, version_id)
    visitor, _ = _enter(client, link_id, secret)
    still_held: list[bool] = []
    monkeypatch.setattr(links, "RUNNING_LEASE", timedelta(seconds=1))

    def held() -> bool:
        with _session() as session:
            [row] = session.scalars(
                select(ShareVisitor).where(ShareVisitor.link_id == UUID(link_id))
            )
            return row.running_until is not None and row.running_until > datetime.now(UTC)

    @contextlib.asynccontextmanager
    async def long_queue() -> AsyncIterator[None]:
        # espera maior que o prazo da vaga
        await asyncio.sleep(2.5)
        still_held.append(await asyncio.to_thread(held))
        yield

    monkeypatch.setattr(chat, "_slot", long_queue)
    _say(client, link_id, visitor).raise_for_status()
    assert still_held == [True]
    # e a vaga volta no fim
    assert not held()


def test_link_segue_a_mesma_regra_de_dispensa_da_publicacao(client: TestClient) -> None:
    """Quem não pode publicar a versão sem confirmação também não a entrega a um visitante."""
    confirmed = _with_tools("buscar_cliente", confirm=("buscar_cliente",))
    config_id, _ = _config(client, confirmed)
    waived = _save(client, config_id, _with_tools("buscar_cliente"))
    root = f"/api/v1/configs/{config_id}/share-links"
    body = {"version_id": waived, "title": "Sem confirmação", "accepted_tools": [SEARCH]}
    editor = _role("editor")

    assert client.post(f"/api/v1/configs/{config_id}/publish", headers=editor).status_code == 403
    refused = client.post(root, json=body, headers=editor)
    assert refused.status_code == 403 and "proprietário" in refused.json()["detail"]
    # a tela já avisa antes de a pessoa preencher o resto
    preview = client.get(f"{root}/preview", params={"version_id": waived}, headers=editor).json()
    assert "proprietário" in preview["problem"]
    assert client.get(root).json() == []
    assert client.post(root, json=body).status_code == 201


def _editor_account() -> tuple[str, dict[str, str]]:
    """Conta de editor gravada no banco e o cabeçalho dela."""
    from app.models.user import User, UserRole
    from app.schemas.user import ROLE_SCOPES

    with _session() as session:
        user = User(email=f"{uuid4().hex}@exemplo.com", hashed_password=None, role=UserRole.editor)
        session.add(user)
        session.commit()
        return str(user.id), _h(str(user.id), list(ROLE_SCOPES[UserRole.editor]))


@pytest.mark.parametrize("change", [{"is_active": False}, {"role": "viewer"}])
def test_link_cai_com_a_conta_de_quem_criou(client: TestClient, change: dict[str, Any]) -> None:
    config_id, version_id = _config(client)
    user_id, headers = _editor_account()
    root = f"/api/v1/configs/{config_id}/share-links"
    body = {"version_id": version_id, "title": "Do editor"}
    created = client.post(root, json=body, headers=headers).raise_for_status().json()
    secret = created["link"].partition("#")[2]
    kept_id, kept_secret = _link(client, config_id, version_id)
    visitor, _ = _enter(client, created["id"], secret)

    client.patch(f"/api/v1/users/{user_id}", json=change).raise_for_status()
    assert _open(client, created["id"], secret).status_code == 404
    assert _say(client, created["id"], visitor).status_code == 404
    listed = {link["id"]: link["status"] for link in client.get(root).json()}
    assert listed == {created["id"]: "revoked", kept_id: "active"}
    # o link de outra pessoa continua
    _enter(client, kept_id, kept_secret)


def test_link_nao_nasce_depois_da_desativacao(client: TestClient) -> None:
    """O pedido que passou pela autorização antes do corte confere a conta de novo."""
    from app.models.user import User
    from app.share import links

    config_id, version_id = _config(client)
    user_id, headers = _editor_account()
    with _session() as session:
        # sem o corte de sessão: é a janela entre a autorização e a gravação
        session.get_one(User, UUID(user_id)).is_active = False
        session.commit()
    root = f"/api/v1/configs/{config_id}/share-links"
    refused = client.post(root, json={"version_id": version_id, "title": "Tarde"}, headers=headers)
    assert (refused.status_code, refused.json()["detail"]) == (403, links.CREATOR_REFUSED)
