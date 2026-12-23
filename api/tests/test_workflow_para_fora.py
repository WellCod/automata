"""Workflow liberado em token de integração (ADR-0057): emissão, REST, /mcp e titular."""

import json
import os
import re
from collections.abc import Generator
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.fake_models import FixedReplyModel
from tests.test_eval_webhook import Receiver
from tests.test_integrations import _bearer, _keys, _owner

REPLY = "Pedido conferido, sai amanhã."


@pytest.fixture(scope="module")
def receiver() -> Generator[Receiver]:
    receiver = Receiver()
    yield receiver
    receiver.server.shutdown()


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    private_key, public_key = _keys()
    patch = pytest.MonkeyPatch()
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        env = {
            "DATABASE_URL": pg.get_connection_url().replace("psycopg2", "psycopg"),
            "JWT_PRIVATE_KEY": private_key,
            "JWT_PUBLIC_KEY": public_key,
            "MCP_SECRETS_KEY": Fernet.generate_key().decode(),
            # o receptor é http em 127.0.0.1: só passa pela allowlist
            "MCP_ALLOWED_HOSTS": "127.0.0.1",
            "RUN_RATE_LIMIT_PER_MINUTE": "1000",
        }
        for name, value in env.items():
            patch.setitem(os.environ, name, value)
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        import app.agents.factory as factory
        from app.main import create_app

        patch.setattr(
            factory,
            "resolve_model",
            lambda *a, **k: FixedReplyModel(id="claude-haiku-4-5", reply=REPLY, tokens=20),
        )
        with TestClient(
            create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=True)
        ) as test_client:
            yield test_client
    patch.undo()
    get_settings.cache_clear()


def create_config(
    client: TestClient, kind: str, name: str, payload: dict[str, Any], publish: bool = True
) -> str:
    body = {"name": name, "description": f"Use para {name}"}
    created = client.post("/api/v1/configs", json={**body, "kind": kind}, headers=_owner())
    config_id = str(created.json()["id"])
    client.put(
        f"/api/v1/configs/{config_id}/draft", json={**body, "payload": payload}, headers=_owner()
    ).raise_for_status()
    if publish:
        client.post(f"/api/v1/configs/{config_id}/publish", headers=_owner()).raise_for_status()
    return config_id


def publish_agent(client: TestClient, name: str) -> str:
    return create_config(client, "agent", name, {"model_id": "claude-haiku-4-5"})


def workflow_payload(agent_id: str, review: dict[str, Any] | None = None) -> dict[str, Any]:
    step = {"type": "step", "name": "Resposta", "agent_id": agent_id, "review": review}
    return {"workflow": {"steps": [step]}}


def publish_workflow(client: TestClient, name: str, review: dict[str, Any] | None = None) -> str:
    agent = publish_agent(client, f"agente de {name}")
    return create_config(client, "workflow", name, workflow_payload(agent, review))


def issue(client: TestClient, expected: int = 201, **access: Any) -> dict[str, Any]:
    response = client.post(
        "/api/v1/integrations", json={"name": "loja fictícia", **access}, headers=_owner()
    )
    assert response.status_code == expected, response.text
    issued: dict[str, Any] = response.json()
    return issued


def run_workflow(client: TestClient, workflow: str, token: str, **data: str) -> Any:
    return client.post(
        f"/workflows/{workflow}/runs",
        data={"message": "meu pedido saiu?", "stream": "false", **data},
        headers=_bearer(token),
    )


def _runs(workflow: str) -> list[Any]:
    """Run do workflow e o das etapas dele."""
    from app.db import get_engine
    from app.models.run import AgentRun

    with Session(get_engine(), expire_on_commit=False) as session:
        parents = session.scalars(
            select(AgentRun).where(AgentRun.agent_config_id == UUID(workflow))
        ).all()
        children = session.scalars(
            select(AgentRun).where(AgentRun.parent_run_id.in_([run.run_id for run in parents]))
        ).all()
        return [*parents, *children]


def test_token_roda_so_o_workflow_liberado(client: TestClient) -> None:
    released = publish_workflow(client, "atendimento liberado")
    other = publish_workflow(client, "atendimento de outro")
    issued = issue(client, workflow_ids=[released])

    assert issued["workflow_ids"] == [released]
    assert [resource["id"] for resource in issued["resources"]] == [released]
    answered = run_workflow(client, released, issued["token"])
    assert answered.status_code == 200, answered.text
    assert answered.json()["content"] == REPLY
    assert {run.user_id for run in _runs(released)} == {f"integration:{issued['id']}"}

    assert run_workflow(client, other, issued["token"]).status_code == 403
    listed = client.get("/workflows", headers=_bearer(issued["token"])).json()
    assert [workflow["id"] for workflow in listed] == [released]
    # quem só tem o workflow não chama o agente da etapa por fora dele
    assert client.get("/agents", headers=_bearer(issued["token"])).status_code == 403


def test_tirar_o_workflow_do_acesso_vale_na_hora(client: TestClient) -> None:
    workflow = publish_workflow(client, "fluxo retirado")
    agent = publish_agent(client, "agente que fica")
    issued = issue(client, workflow_ids=[workflow], agent_ids=[agent])
    assert run_workflow(client, workflow, issued["token"]).status_code == 200

    changed = client.put(
        f"/api/v1/integrations/{issued['id']}",
        json={"name": "loja fictícia", "agent_ids": [agent]},
        headers=_owner(),
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["workflow_ids"] == []
    assert run_workflow(client, workflow, issued["token"]).status_code == 403


def test_so_workflow_publicado_e_do_tipo_certo(client: TestClient) -> None:
    agent = publish_agent(client, "agente do rascunho")
    draft = create_config(client, "workflow", "só rascunho", workflow_payload(agent), False)
    assert "não está publicado" in issue(client, 400, workflow_ids=[draft])["detail"]
    assert "não existe" in issue(client, 400, workflow_ids=[agent])["detail"]
    assert "não existe" in issue(client, 400, agent_ids=[draft])["detail"]


def test_workflow_com_ferramenta_sob_confirmacao_nao_sai(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.config import AgentConfig, AgentConfigVersion

    agent = publish_agent(client, "agente que ganhou confirmação")
    workflow = create_config(client, "workflow", "fluxo sensível", workflow_payload(agent))
    # direto no banco: a publicação do agente já recusaria, e a emissão confere de novo
    with Session(get_engine()) as session:
        config = session.get(AgentConfig, UUID(agent))
        assert config is not None
        version = session.get(AgentConfigVersion, config.current_version_id)
        assert version is not None
        binding = {"server_id": str(uuid4()), "tools": ["x"], "require_confirmation": ["x"]}
        version.payload = {**version.payload, "mcp_servers": [binding]}
        session.commit()
    assert "confirmação" in issue(client, 400, workflow_ids=[workflow])["detail"]


def test_suite_do_workflow_pelo_token(client: TestClient) -> None:
    workflow = publish_workflow(client, "fluxo com suíte")
    client.post(
        f"/api/v1/configs/{workflow}/eval-cases",
        json={
            "name": "responde",
            "input": "meu pedido saiu?",
            "checks": [{"type": "text", "kind": "contains", "value": "amanhã"}],
        },
        headers=_owner(),
    ).raise_for_status()
    issued = issue(client, eval_ids=[workflow])
    started = client.post(
        f"/api/v1/configs/{workflow}/eval-runs",
        json={"target": "current"},
        headers=_bearer(issued["token"]),
    )
    assert started.status_code == 202, started.text
    assert started.json()["trigger"] == "integration"
    # rodar a suíte não dá o workflow
    assert run_workflow(client, workflow, issued["token"]).status_code == 403


def test_workflow_liberado_nao_pode_ser_arquivado(client: TestClient) -> None:
    workflow = publish_workflow(client, "fluxo em uso")
    issue(client, workflow_ids=[workflow])
    refused = client.post(f"/api/v1/configs/{workflow}/archive", headers=_owner())
    assert refused.status_code == 409
    assert "loja fictícia" in refused.json()["detail"]


def test_sessao_do_workflow_e_de_um_usuario_final(client: TestClient) -> None:
    """O titular informado vale para o run, para as etapas e para a leitura do histórico."""
    workflow = publish_workflow(client, "fluxo por titular")
    issued = issue(client, workflow_ids=[workflow])
    token = issued["token"]
    session_id = str(uuid4())
    ana = json.dumps({"end_user": "ana"})
    first = run_workflow(client, workflow, token, session_id=session_id, factory_input=ana)
    assert first.status_code == 200, first.text

    bruno = json.dumps({"end_user": "bruno"})
    crossed = run_workflow(client, workflow, token, session_id=session_id, factory_input=bruno)
    assert crossed.status_code == 403
    path = f"/workflows/{workflow}/runs/{first.json()['run_id']}"
    params = {"session_id": session_id}
    headers = _bearer(token)
    read = client.get(path, params=params, headers={**headers, "X-Automata-End-User": "ana"})
    assert read.status_code == 200, read.text
    other = client.get(path, params=params, headers={**headers, "X-Automata-End-User": "bruno"})
    assert other.status_code == 404


def test_exportacao_e_exclusao_alcancam_as_etapas(client: TestClient) -> None:
    from app.data_subjects import build_export, erase, inventory

    workflow = publish_workflow(client, "fluxo com titular apagado")
    issued = issue(client, workflow_ids=[workflow])
    sessions = {person: str(uuid4()) for person in ("ana", "bruno")}
    for person, session_id in sessions.items():
        run_workflow(
            client,
            workflow,
            issued["token"],
            session_id=session_id,
            factory_input=json.dumps({"end_user": person}),
        ).raise_for_status()

    subject = f"integration:{issued['id']}:ana"
    exported = json.dumps(build_export(subject), default=str, ensure_ascii=False)
    assert sessions["ana"] in exported
    assert REPLY in exported
    assert sessions["bruno"] not in exported
    # o do workflow e o da etapa
    assert inventory(subject)["agent_runs"] == 2

    assert erase(subject)["agent_runs"] == 2
    left = {run.session_id: run.user_id for run in _runs(workflow)}
    assert left[sessions["bruno"]] == f"integration:{issued['id']}"
    assert left[sessions["ana"]].startswith("apagado:")
    assert sessions["ana"] not in json.dumps(build_export(subject), default=str)


def _mcp(client: TestClient, token: str, name: str, arguments: dict[str, Any]) -> str:
    headers = {**_bearer(token), "Accept": "application/json, text/event-stream"}

    def call(method: str, params: dict[str, Any]) -> Any:
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        response = client.post("/mcp", headers=headers, json=body)
        assert response.status_code == 200, response.text
        return response

    opened = call(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "teste", "version": "1"},
        },
    )
    headers["mcp-session-id"] = opened.headers["mcp-session-id"]
    response = call("tools/call", {"name": name, "arguments": arguments})
    data = re.findall(r"^data: (.+)$", response.text, re.MULTILINE)
    return json.dumps(json.loads(data[-1]) if data else response.json(), ensure_ascii=False)


def test_mcp_roda_so_o_workflow_liberado(client: TestClient) -> None:
    released = publish_workflow(client, "fluxo no mcp")
    other = publish_workflow(client, "fluxo fora do mcp")
    token = issue(client, workflow_ids=[released])["token"]
    ran = _mcp(client, token, "run_workflow", {"workflow_id": released, "message": "saiu?"})
    assert "sai amanhã" in ran
    refused = _mcp(client, token, "run_workflow", {"workflow_id": other, "message": "saiu?"})
    assert "sai amanhã" not in refused
