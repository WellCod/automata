"""Factory e registro contra Postgres real: dono da versão, upsert de run, publicados."""

import os
from collections.abc import Generator
from typing import Any

import pytest
from agno.factory.utils import FactoryValidationError
from alembic.config import Config
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.agents.factory import load_version
from app.agents.registry import published_configs
from app.agents.tracking import RunRecord, persist
from app.db import get_engine
from app.models.run import AgentRun
from app.models.usage import UsageEvent
from app.repositories.config import ConfigRepository
from app.schemas.config import CapabilityFlags, ConfigKind, ConfigPayload
from app.services.config import ConfigService
from app.settings import get_settings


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
def publicados(db_url: str) -> Generator[tuple[ConfigService, Session]]:
    with Session(get_engine()) as session:
        yield ConfigService(ConfigRepository(session)), session


def _publica(svc: ConfigService, session: Session, nome: str) -> tuple[object, object]:
    config = svc.create_config(nome, description=f"Use para {nome}")
    svc.save_draft(config.id, ConfigPayload(model_id="gpt-4o"), "autor")
    version = svc.publish(config.id, "autor")
    session.commit()
    return config, version


def test_versao_de_outro_agente_e_recusada(publicados: tuple[ConfigService, Session]) -> None:
    svc, session = publicados
    a, _ = _publica(svc, session, "a")
    _, versao_b = _publica(svc, session, "b")

    with pytest.raises(FactoryValidationError):
        load_version(a.id, versao_b.id)  # type: ignore[attr-defined]


def test_versao_vigente_e_carregada(publicados: tuple[ConfigService, Session]) -> None:
    svc, session = publicados
    config, _ = _publica(svc, session, "vigente")

    resolved = load_version(config.id, None)  # type: ignore[attr-defined]
    assert resolved.payload.model_id == "gpt-4o"
    assert resolved.description == "Use para vigente"


def test_catalogo_e_time_usam_metadados_da_versao_vigente(
    publicados: tuple[ConfigService, Session],
) -> None:
    from app.agents.factory import load_team

    svc, session = publicados
    agent = svc.create_config("Original", "Papel original")
    payload = ConfigPayload(model_id="gpt-4o")
    svc.save_draft(agent.id, payload, "autor")
    original = svc.publish(agent.id, "autor")
    team = svc.create_config("Time", "Líder", ConfigKind.team)
    svc.save_draft(
        team.id,
        ConfigPayload.model_validate(
            {"model_id": "gpt-4o", "team": {"members": [{"agent_id": agent.id}]}}
        ),
        "autor",
    )
    svc.publish(team.id, "autor")
    session.commit()

    def assert_versions(name: str, description: str) -> None:
        _, member = load_team(team.id, None).members[0]
        assert (member.name, member.description) == (name, description)
        assert (agent.id, "agent", name, description) in published_configs()

    draft = svc.update_draft(agent.id, "Novo", "Papel novo", payload, "autor")
    session.commit()
    assert load_version(agent.id, draft.id).description == "Papel novo"
    assert_versions("Original", "Papel original")

    svc.publish(agent.id, "autor")
    session.commit()
    assert_versions("Novo", "Papel novo")

    svc.rollback(agent.id, original.id)
    session.commit()
    assert_versions("Original", "Papel original")


def test_registro_inclui_rascunho_e_deixa_de_fora_config_vazio(
    publicados: tuple[ConfigService, Session],
) -> None:
    svc, session = publicados
    config, _ = _publica(svc, session, "publicado")
    rascunho = svc.create_config("so-rascunho", description="nunca publicado")
    draft = svc.save_draft(rascunho.id, ConfigPayload(model_id="gpt-4o"), "autor")
    vazio = svc.create_config("vazio", description="nada salvo")
    session.commit()

    ids = [config_id for config_id, *_ in published_configs()]
    assert config.id in ids  # type: ignore[attr-defined]
    # o modo teste roda o rascunho antes da primeira publicação (UX-01)
    assert rascunho.id in ids
    assert vazio.id not in ids
    assert load_version(rascunho.id, draft.id).payload.model_id == "gpt-4o"
    with pytest.raises(FactoryValidationError):
        load_version(rascunho.id, None)


def test_persist_atualiza_run_pausado_e_grava_consumo(
    publicados: tuple[ConfigService, Session],
) -> None:
    svc, session = publicados
    config, _ = _publica(svc, session, "pausa")
    base = {
        "agent_config_id": config.id,  # type: ignore[attr-defined]
        "model_id": "gpt-4o",
        "user_id": "u1",
        "run_id": "run-1",
    }
    persist(RunRecord(**base, status="paused", duration_ms=100))
    persist(RunRecord(**base, status="success", duration_ms=50, total_tokens=30, input_tokens=10))

    runs = session.query(AgentRun).filter_by(run_id="run-1").all()
    assert len(runs) == 1
    assert runs[0].status == "success"
    assert runs[0].duration_ms == 150
    usage = session.query(UsageEvent).filter_by(run_id="run-1").one()
    assert usage.total_tokens == 30


def test_apenas_uma_decisao_concorrente_reserva_a_pendencia_mcp(
    publicados: tuple[ConfigService, Session],
) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from agno.models.response import ToolExecution
    from agno.run.requirement import RunRequirement
    from fastapi import HTTPException

    from app.continue_guard import claim_approvals

    service, session = publicados
    config = service.create_config("Aprovação concorrente", description="Dados fictícios")
    call = ToolExecution(
        tool_call_id="chamada-ficticia",
        tool_name="consultar_status",
        tool_args={"pedido": 42},
        requires_confirmation=True,
    )
    run = AgentRun(
        agent_config_id=config.id,
        user_id="pessoa-ficticia",
        run_id="run-aprovacao-concorrente",
        status="paused",
        pending_tools=[call.to_dict()],
    )
    session.add(run)
    session.commit()
    config_id, run_id = config.id, run.id
    barrier = Barrier(2, timeout=10)

    def reserve() -> int:
        decision = ToolExecution.from_dict(call.to_dict())
        decision.confirmed = True
        barrier.wait()
        try:
            claim_approvals("run-aprovacao-concorrente", config_id, [RunRequirement(decision)], [])
        except HTTPException as exc:
            return exc.status_code
        return 200

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: reserve(), range(2))) == [200, 409]
    session.expire_all()
    row = session.get(AgentRun, run_id)
    assert row is not None and row.pending_tools is None


def test_extended_thinking_liga_thinking_no_claude(monkeypatch: pytest.MonkeyPatch) -> None:
    from agno.models.anthropic import Claude

    from app.agents.models_map import resolve_model

    monkeypatch.delenv("DEMO_REPLAY", raising=False)
    model = resolve_model("claude-sonnet-4-6", CapabilityFlags(extended_thinking=True))
    assert isinstance(model, Claude)
    assert model.thinking is not None
    assert model.thinking["type"] == "adaptive"
    sem = resolve_model("claude-sonnet-4-6", CapabilityFlags())
    assert getattr(sem, "thinking", None) is None


def test_publicar_registra_agente_sem_restart_e_run_e_gravado(
    db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setenv("DEMO_REPLAY", "true")
    get_settings.cache_clear()
    app = create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/configs", json={"name": "ao-vivo", "description": "Use para testes"}
        ).json()
        agent_id = created["id"]
        client.put(
            f"/api/v1/configs/{agent_id}/draft",
            json={
                "name": "ao-vivo",
                "description": "Use para testes",
                "payload": {"model_id": "claude-haiku-4-5"},
            },
        ).raise_for_status()

        # A atualização periódica do registro também inclui rascunhos para o modo teste.
        detail = client.get(f"/api/v1/configs/{agent_id}").raise_for_status().json()
        assert detail["current_version"] is None
        assert detail["draft_version"] is not None
        client.post(f"/api/v1/configs/{agent_id}/publish").raise_for_status()
        assert agent_id in [a["id"] for a in client.get("/agents").json()]

        run = client.post(f"/agents/{agent_id}/runs", data={"message": "oi", "stream": "false"})
        assert run.status_code == 200, run.text

        runs = client.get(f"/api/v1/configs/{agent_id}/runs").json()
        assert runs["total"] == 1
        assert runs["items"][0]["status"] == "success"
        assert runs["items"][0]["duration_ms"] is not None


# --- agente com tools MCP de verdade ---


@pytest.fixture(scope="module")
def mcp_url() -> Generator[str]:
    from tests.mcp_fake_server import running_server

    with running_server() as url:
        yield url


@pytest.fixture
def mcp_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from cryptography.fernet import Fernet

    monkeypatch.setenv("MCP_SECRETS_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "127.0.0.1")
    get_settings.cache_clear()


def _app_with_model(monkeypatch: pytest.MonkeyPatch, model: object) -> object:
    import app.agents.factory as factory

    monkeypatch.setattr(factory, "resolve_model", lambda *a, **k: model)
    from app.main import create_app

    return create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)


def _agent_with_server(client: object, url: str, slug: str, tools: list[str]) -> tuple[str, str]:
    from tests.mcp_fake_server import TOKEN, discover_and_approve

    c = client  # TestClient
    server = c.post(  # type: ignore[attr-defined]
        "/api/v1/mcp-servers",
        json={
            "name": slug,
            "slug": slug,
            "url": url,
            "headers": {"Authorization": f"Bearer {TOKEN}"},
        },
    ).json()
    discover_and_approve(c, f"/api/v1/mcp-servers/{server['id']}")  # type: ignore[arg-type]
    agent = c.post(  # type: ignore[attr-defined]
        "/api/v1/configs", json={"name": f"agente-{slug}", "description": "Use para clientes"}
    ).json()
    c.put(  # type: ignore[attr-defined]
        f"/api/v1/configs/{agent['id']}/draft",
        json={
            "name": f"agente-{slug}",
            "description": "Use para clientes",
            "payload": {
                "model_id": "claude-haiku-4-5",
                "mcp_servers": [
                    {"server_id": server["id"], "tools": tools, "require_confirmation": []}
                ],
            },
        },
    ).raise_for_status()
    c.post(f"/api/v1/configs/{agent['id']}/publish").raise_for_status()  # type: ignore[attr-defined]
    return str(agent["id"]), str(server["id"])  # type: ignore[return-value]


def test_servidor_mcp_em_uso_nao_pode_ser_removido(
    db_url: str, mcp_url: str, mcp_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    with TestClient(_app_with_model(monkeypatch, ReplayModelForTest())) as client:  # type: ignore[arg-type]
        _, server_id = _agent_with_server(client, mcp_url, "crmemuso", ["buscar_cliente"])
        response = client.delete(f"/api/v1/mcp-servers/{server_id}")
        assert response.status_code == 409
        assert "agente-crmemuso" in response.json()["detail"]


def test_agente_chama_tool_do_servidor_mcp(
    db_url: str, mcp_url: str, mcp_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from tests.fake_models import ToolCallingModel, tool_args
    from tests.mcp_fake_server import calls

    model = ToolCallingModel(
        id="claude-haiku-4-5", tool_name="crm_buscar_cliente", tool_args=tool_args(cliente_id="42")
    )
    with TestClient(_app_with_model(monkeypatch, model)) as client:  # type: ignore[arg-type]
        agent_id, _ = _agent_with_server(client, mcp_url, "crm", ["buscar_cliente"])
        calls.clear()

        resp = client.post(
            f"/agents/{agent_id}/runs", data={"message": "quem é o 42?", "stream": "false"}
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "COMPLETED"
        assert "Maria" in body["content"]
        assert calls == [("buscar_cliente", {"cliente_id": "42"})]

        runs = client.get(f"/api/v1/configs/{agent_id}/runs").json()
        assert runs["items"][0]["status"] == "success"


def test_tool_fora_da_lista_liberada_nao_chega_ao_agente(
    db_url: str, mcp_url: str, mcp_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from tests.fake_models import ToolCallingModel, tool_args
    from tests.mcp_fake_server import calls

    model = ToolCallingModel(
        id="claude-haiku-4-5",
        tool_name="crm2_cancelar_assinatura",
        tool_args=tool_args(cliente_id="42"),
    )
    with TestClient(_app_with_model(monkeypatch, model)) as client:  # type: ignore[arg-type]
        agent_id, _ = _agent_with_server(client, mcp_url, "crm2", ["buscar_cliente"])
        calls.clear()

        client.post(f"/agents/{agent_id}/runs", data={"message": "cancela o 42", "stream": "false"})
        assert ("cancelar_assinatura", {"cliente_id": "42"}) not in calls


def test_servidor_fora_do_ar_vira_run_com_erro(
    db_url: str, mcp_url: str, mcp_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from app.models.mcp_server import McpServer

    model = ReplayModelForTest()
    with TestClient(_app_with_model(monkeypatch, model)) as client:  # type: ignore[arg-type]
        agent_id, server_id = _agent_with_server(client, mcp_url, "crm3", ["buscar_cliente"])
        with Session(get_engine()) as session:
            row = session.get(McpServer, server_id)
            assert row is not None
            row.url = "http://127.0.0.1:1/mcp"
            session.commit()

        resp = client.post(f"/agents/{agent_id}/runs", data={"message": "oi", "stream": "false"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "ERROR"
        assert resp.json()["content"] == "Não foi possível concluir a execução."

        stream = client.post(f"/agents/{agent_id}/runs", data={"message": "oi", "stream": "true"})
        assert "RunError" in stream.text

        runs = client.get(f"/api/v1/configs/{agent_id}/runs").json()["items"]
        assert [r["status"] for r in runs] == ["error", "error"]
        assert runs[0]["error"] == "Não foi possível concluir a execução."
        assert runs[0]["error_type"] == "McpUnavailable"
        assert runs[0]["error_request_id"] == stream.headers["X-Request-ID"]
        assert runs[1]["error_type"] == "McpUnavailable"
        assert runs[1]["error_request_id"] == resp.headers["X-Request-ID"]
        assert "crm3" not in stream.text


def test_diagnostico_da_execucao_so_aparece_para_owner(
    publicados: tuple[ConfigService, Session],
) -> None:
    from uuid import uuid4

    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient

    from app.logging_config import request_id_var
    from app.routers import runs

    svc, session = publicados
    config = svc.create_config("Auditoria", "Fictício")
    config_id = config.id
    session.commit()
    request_id = str(uuid4())
    context = request_id_var.set(request_id)
    try:
        persist(
            RunRecord(
                agent_config_id=config_id,
                model_id="gpt-4o",
                user_id="editor",
                run_id="ficticio",
                status="error",
                duration_ms=1,
                error="informação fictícia da exceção",
                error_type="McpUnavailable",
            )
        )
    finally:
        request_id_var.reset(context)

    app = FastAPI()
    app.state.enforce_scopes = True
    app.include_router(runs.router)

    @app.middleware("http")
    async def fixtures(request: Request, call_next):  # type: ignore[no-untyped-def]
        request.state.user_id = "editor"
        request.state.scopes = (
            ["agent_os:admin"]
            if request.headers.get("X-Test-Role") == "owner"
            else ["metrics:read"]
        )
        return await call_next(request)

    with TestClient(app) as client:
        path = f"/api/v1/configs/{config_id}/runs"
        editor = client.get(path).raise_for_status().json()["items"][0]
        owner = (
            client.get(path, headers={"X-Test-Role": "owner"}).raise_for_status().json()["items"][0]
        )
    assert editor["error_type"] is None and editor["error_request_id"] is None
    assert owner["error_type"] == "McpUnavailable" and owner["error_request_id"] == request_id
    assert owner["error"] == editor["error"] == "Não foi possível concluir a execução."


def ReplayModelForTest() -> object:  # noqa: N802
    from app.agents.replay import ReplayModel

    return ReplayModel(id="claude-haiku-4-5")


def test_rascunho_recusa_tool_ou_servidor_inexistente(
    db_url: str, mcp_url: str, mcp_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    import uuid

    from fastapi.testclient import TestClient

    with TestClient(_app_with_model(monkeypatch, ReplayModelForTest())) as client:  # type: ignore[arg-type]
        agent_id, server_id = _agent_with_server(client, mcp_url, "crm4", [])

        def draft(bindings: list[dict[str, object]]) -> int:
            return client.put(
                f"/api/v1/configs/{agent_id}/draft",
                json={
                    "name": "x",
                    "description": "Use para clientes",
                    "payload": {"model_id": "claude-haiku-4-5", "mcp_servers": bindings},
                },
            ).status_code

        assert draft([{"server_id": server_id, "tools": ["nao_existe"]}]) == 400
        assert draft([{"server_id": str(uuid.uuid4())}]) == 400
        assert draft([{"server_id": server_id, "tools": None}]) == 400
        assert draft([{"server_id": server_id, "tools": []}] * 2) == 422
        assert (
            draft(
                [
                    {
                        "server_id": server_id,
                        "tools": ["buscar_cliente"],
                        "require_confirmation": ["cancelar_assinatura"],
                    }
                ]
            )
            == 422
        )
        assert draft([{"server_id": server_id, "tools": ["buscar_cliente"]}]) == 201
        config = client.get(f"/api/v1/configs/{agent_id}").raise_for_status().json()
        assert config["payload"]["mcp_servers"][0]["require_confirmation"] == ["buscar_cliente"]


def test_rollback_e_canario_bloqueiam_tool_removida_mesmo_com_catalogo_antigo(
    db_url: str, mcp_url: str, mcp_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from app.schemas.mcp_server import McpToolInfo
    from app.services import config as config_service

    with TestClient(_app_with_model(monkeypatch, ReplayModelForTest())) as client:
        agent_id, server_id = _agent_with_server(
            client,
            mcp_url,
            "crm_rollback",
            ["buscar_cliente", "cancelar_assinatura"],
        )
        url = f"/api/v1/configs/{agent_id}"
        old = client.get(url).raise_for_status().json()["current_version"]["id"]
        client.put(
            f"{url}/draft",
            json={
                "name": "Agente de reversão",
                "description": "CRM fictício",
                "payload": {
                    "model_id": "claude-haiku-4-5",
                    "mcp_servers": [{"server_id": server_id, "tools": ["buscar_cliente"]}],
                },
            },
        ).raise_for_status()
        current = client.post(f"{url}/publish").raise_for_status().json()["id"]
        check_url = f"{url}/versions/{old}/mcp-check"
        available = ["buscar_cliente", "cancelar_assinatura"]
        contracts = {
            tool["name"]: McpToolInfo.model_validate(tool)
            for tool in client.get(f"/api/v1/mcp-servers/{server_id}")
            .raise_for_status()
            .json()["tools"]
        }

        async def live_catalog(_server: object) -> list[McpToolInfo]:
            return [contracts[name] for name in available]

        monkeypatch.setattr(config_service, "discover_tools", live_catalog)
        assert client.get(check_url).raise_for_status().json() == {"issues": []}
        available.remove("cancelar_assinatura")

        refused = client.post(f"{url}/rollback", json={"version_id": old})
        assert refused.status_code == 409
        assert "cancelar_assinatura" in refused.json()["detail"]
        assert "buscar_cliente" not in refused.json()["detail"]
        assert client.get(check_url).raise_for_status().json()["issues"] == [
            refused.json()["detail"]
        ]
        canary_url = f"{url}/canary"
        canary_input = {"version_id": old, "percent": 10}
        before = client.get(canary_url).raise_for_status().json()
        assert before["active"] is False
        refused_canary = client.post(canary_url, json=canary_input)
        assert refused_canary.status_code == 409
        assert refused_canary.json() == refused.json()
        assert client.get(canary_url).raise_for_status().json() == before
        detail = client.get(url).raise_for_status().json()
        assert detail["current_version"]["id"] == current
        assert detail["draft_version"] is None

        available.append("cancelar_assinatura")
        started = client.post(canary_url, json=canary_input).raise_for_status().json()
        assert started["canary"]["version_id"] == old
        assert started["current"]["version_id"] == current
        increased = client.patch(canary_url, json={"percent": 15}).raise_for_status().json()
        assert increased["percent"] == 15

        assert client.get(check_url).raise_for_status().json() == {"issues": []}
        available.remove("cancelar_assinatura")
        refused_promotion = client.post(f"{canary_url}/promote")
        assert refused_promotion.status_code == 409
        assert refused_promotion.json() == refused.json()
        refused_increase = client.patch(canary_url, json={"percent": 20})
        assert refused_increase.status_code == 409
        assert refused_increase.json() == refused.json()
        assert client.get(canary_url).raise_for_status().json() == increased

        reduced = client.patch(canary_url, json={"percent": 5}).raise_for_status().json()
        assert reduced["percent"] == 5
        assert reduced["canary"]["version_id"] == old
        assert reduced["current"]["version_id"] == current
        stopped = client.delete(canary_url).raise_for_status().json()
        assert stopped["active"] is False
        assert stopped["current"]["version_id"] == current
        assert client.get(url).raise_for_status().json()["current_version"]["id"] == current

        available.append("cancelar_assinatura")
        assert (
            client.post(f"{url}/rollback", json={"version_id": old}).raise_for_status().json()["id"]
            == old
        )


def test_payload_v1_gravado_continua_legivel() -> None:
    payload = ConfigPayload.model_validate(
        {"schema_version": 1, "model_id": "gpt-4o", "tools": ["web_search"]}
    )
    assert payload.schema_version == 2
    assert payload.mcp_servers == []


# --- confirmação humana ---


def _agent_with_confirmation(client: object, url: str, slug: str) -> str:
    from tests.mcp_fake_server import TOKEN, discover_and_approve

    c = client
    server = c.post(  # type: ignore[attr-defined]
        "/api/v1/mcp-servers",
        json={
            "name": slug,
            "slug": slug,
            "url": url,
            "headers": {"Authorization": f"Bearer {TOKEN}"},
        },
    ).json()
    discover_and_approve(c, f"/api/v1/mcp-servers/{server['id']}")  # type: ignore[arg-type]
    agent = c.post(  # type: ignore[attr-defined]
        "/api/v1/configs", json={"name": f"agente-{slug}", "description": "Use para cancelar"}
    ).json()
    c.put(  # type: ignore[attr-defined]
        f"/api/v1/configs/{agent['id']}/draft",
        json={
            "name": f"agente-{slug}",
            "description": "Use para cancelar",
            "payload": {
                "model_id": "claude-haiku-4-5",
                "mcp_servers": [
                    {
                        "server_id": server["id"],
                        "tools": ["cancelar_assinatura"],
                        "require_confirmation": ["cancelar_assinatura"],
                    }
                ],
            },
        },
    ).raise_for_status()
    c.post(f"/api/v1/configs/{agent['id']}/publish").raise_for_status()  # type: ignore[attr-defined]
    return str(agent["id"])


@pytest.mark.parametrize("aprovar", [True, False])
def test_tool_sensivel_pausa_e_retoma_com_decisao(
    db_url: str, mcp_url: str, mcp_env: None, monkeypatch: pytest.MonkeyPatch, aprovar: bool
) -> None:
    import json

    from fastapi.testclient import TestClient

    from tests.fake_models import ToolCallingModel, tool_args
    from tests.mcp_fake_server import calls

    slug = "crmok" if aprovar else "crmnao"
    model = ToolCallingModel(
        id="claude-haiku-4-5",
        tool_name=f"{slug}_cancelar_assinatura",
        tool_args=tool_args(cliente_id="7"),
    )
    with TestClient(_app_with_model(monkeypatch, model)) as client:  # type: ignore[arg-type]
        agent_id = _agent_with_confirmation(client, mcp_url, slug)
        calls.clear()

        first = client.post(
            f"/agents/{agent_id}/runs",
            data={"message": "cancela o 7", "stream": "false", "session_id": f"s-{slug}"},
        )
        assert first.status_code == 200, first.text
        assert first.json()["status"] == "PAUSED"
        assert calls == []

        pending = client.get("/api/v1/approvals", params={"agent_id": agent_id}).json()
        assert len(pending) == 1
        item = pending[0]
        assert item["session_id"] == f"s-{slug}"
        assert item["tools"][0]["tool_name"] == f"{slug}_cancelar_assinatura"
        assert item["tools"][0]["tool_args"] == {"cliente_id": "7"}

        decided = [{**t["tool_execution"], "confirmed": aprovar} for t in item["tools"]]
        resumed = client.post(
            f"/agents/{agent_id}/runs/{item['run_id']}/continue",
            data={
                "tools": json.dumps(decided),
                "session_id": item["session_id"],
                "stream": "false",
            },
        )
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["status"] == "COMPLETED"

        executou = ("cancelar_assinatura", {"cliente_id": "7"}) in calls
        assert executou is aprovar
        assert client.get("/api/v1/approvals", params={"agent_id": agent_id}).json() == []
        runs = client.get(f"/api/v1/configs/{agent_id}/runs").json()["items"]
        assert [r["status"] for r in runs] == ["success"]


def test_continue_com_argumento_trocado_e_recusado(
    db_url: str, mcp_url: str, mcp_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Aprovar com outro cliente ou outra tool dá 409 e nada roda (LLM-03)."""
    import json

    from fastapi.testclient import TestClient

    from tests.fake_models import ToolCallingModel, tool_args
    from tests.mcp_fake_server import calls

    slug = "crmforja"
    model = ToolCallingModel(
        id="claude-haiku-4-5",
        tool_name=f"{slug}_cancelar_assinatura",
        tool_args=tool_args(cliente_id="7"),
    )
    with TestClient(_app_with_model(monkeypatch, model)) as client:  # type: ignore[arg-type]
        agent_id = _agent_with_confirmation(client, mcp_url, slug)
        calls.clear()
        first = client.post(
            f"/agents/{agent_id}/runs",
            data={"message": "cancela o 7", "stream": "false", "session_id": f"s-{slug}"},
        )
        assert first.json()["status"] == "PAUSED"
        item = client.get("/api/v1/approvals", params={"agent_id": agent_id}).json()[0]
        original = item["tools"][0]["tool_execution"]

        def resume(tool: dict[str, object]) -> object:
            return client.post(
                f"/agents/{agent_id}/runs/{item['run_id']}/continue",
                data={
                    "tools": json.dumps([{**tool, "confirmed": True}]),
                    "session_id": item["session_id"],
                    "stream": "false",
                },
            )

        forged_args = resume({**original, "tool_args": {"cliente_id": "8"}})
        assert forged_args.status_code == 409  # type: ignore[attr-defined]
        forged_tool = resume({**original, "tool_name": f"{slug}_outra_tool"})
        assert forged_tool.status_code == 409  # type: ignore[attr-defined]
        assert calls == []

        with monkeypatch.context() as patch:
            patch.setattr("app.continue_guard._pending", lambda _: None)
            absent = resume(original)
        assert absent.status_code == 409  # type: ignore[attr-defined]
        assert calls == []

        ok = resume(original)
        assert ok.status_code == 200, ok.text  # type: ignore[attr-defined]
        assert ("cancelar_assinatura", {"cliente_id": "7"}) in calls


# --- times multi-agente ---


def _publish(client: object, kind: str, name: str, payload: dict[str, object]) -> str:
    c = client
    created = c.post(  # type: ignore[attr-defined]
        "/api/v1/configs", json={"name": name, "description": f"Use para {name}", "kind": kind}
    )
    created.raise_for_status()
    config_id = created.json()["id"]
    c.put(  # type: ignore[attr-defined]
        f"/api/v1/configs/{config_id}/draft",
        json={"name": name, "description": f"Use para {name}", "payload": payload},
    ).raise_for_status()
    c.post(f"/api/v1/configs/{config_id}/publish").raise_for_status()  # type: ignore[attr-defined]
    return str(config_id)


def test_time_delega_ao_membro_que_usa_tool_mcp(
    db_url: str, mcp_url: str, mcp_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from tests.fake_models import DelegatingModel, tool_args
    from tests.mcp_fake_server import TOKEN, calls, discover_and_approve

    model = DelegatingModel(id="claude-haiku-4-5")
    with TestClient(_app_with_model(monkeypatch, model)) as client:  # type: ignore[arg-type]
        server = client.post(
            "/api/v1/mcp-servers",
            json={
                "name": "crmtime",
                "slug": "crmtime",
                "url": mcp_url,
                "headers": {"Authorization": f"Bearer {TOKEN}"},
            },
        ).json()
        discover_and_approve(client, f"/api/v1/mcp-servers/{server['id']}")
        membro = _publish(
            client,
            "agent",
            "consulta-crm",
            {
                "model_id": "claude-haiku-4-5",
                "mcp_servers": [
                    {
                        "server_id": server["id"],
                        "tools": ["buscar_cliente"],
                        "require_confirmation": [],
                    }
                ],
            },
        )
        model.member_id = membro
        model.member_tool = "crmtime_buscar_cliente"
        model.member_tool_args = tool_args(cliente_id="42")

        time = _publish(
            client,
            "team",
            "atendimento",
            {
                "model_id": "claude-haiku-4-5",
                "team": {"mode": "coordinate", "members": [{"agent_id": membro}]},
            },
        )
        assert time in [t["id"] for t in client.get("/teams").json()]
        assert time not in [a["id"] for a in client.get("/agents").json()]

        calls.clear()
        resp = client.post(
            f"/teams/{time}/runs", data={"message": "quem é o 42?", "stream": "false"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "COMPLETED"
        assert calls == [("buscar_cliente", {"cliente_id": "42"})]

        # só o time é registrado; o membro não ganha run próprio
        assert client.get(f"/api/v1/configs/{time}/runs").json()["total"] == 1
        assert client.get(f"/api/v1/configs/{membro}/runs").json()["total"] == 0

        listed = client.get("/api/v1/configs", params={"kind": "team"}).json()["items"]
        assert time in {c["id"] for c in listed}
        assert all(c["kind"] == "team" for c in listed)
        usam = client.get(f"/api/v1/configs/{membro}/teams").json()
        assert [t["id"] for t in usam] == [time]
        assert client.get(f"/api/v1/configs/{time}/teams").json() == []


def test_time_recusa_membro_invalido(
    db_url: str, mcp_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    import uuid

    from fastapi.testclient import TestClient

    with TestClient(_app_with_model(monkeypatch, ReplayModelForTest())) as client:  # type: ignore[arg-type]
        nao_publicado = client.post(
            "/api/v1/configs", json={"name": "rascunho", "description": "x"}
        ).json()["id"]
        time = client.post(
            "/api/v1/configs", json={"name": "t", "description": "x", "kind": "team"}
        ).json()["id"]

        def draft(team: object) -> int:
            return client.put(
                f"/api/v1/configs/{time}/draft",
                json={
                    "name": "t",
                    "description": "x",
                    "payload": {"model_id": "claude-haiku-4-5", "team": team},
                },
            ).status_code

        assert draft(None) == 400
        assert draft({"members": [{"agent_id": str(uuid.uuid4())}]}) == 400
        assert draft({"members": [{"agent_id": nao_publicado}]}) == 400
        assert draft({"members": [{"agent_id": time}]}) == 400
        assert draft({"members": []}) == 422
        assert draft({"mode": "collaborate", "members": [{"agent_id": nao_publicado}]}) == 422

        # agente não aceita seção de time
        resp = client.put(
            f"/api/v1/configs/{nao_publicado}/draft",
            json={
                "name": "rascunho",
                "description": "x",
                "payload": {
                    "model_id": "claude-haiku-4-5",
                    "team": {"members": [{"agent_id": time}]},
                },
            },
        )
        assert resp.status_code == 400


def test_conversa_leva_os_turnos_anteriores_da_sessao(
    db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from tests.fake_models import CountingModel

    model = CountingModel(id="claude-haiku-4-5")
    with TestClient(_app_with_model(monkeypatch, model)) as client:  # type: ignore[arg-type]
        agent = _publish(client, "agent", "memoria", {"model_id": "claude-haiku-4-5"})
        team = _publish(
            client,
            "team",
            "time com memoria",
            {
                "model_id": "claude-haiku-4-5",
                "team": {"mode": "coordinate", "members": [{"agent_id": agent}]},
            },
        )
        for path in (f"/agents/{agent}/runs", f"/teams/{team}/runs"):
            replies = [
                client.post(
                    path, data={"message": msg, "stream": "false", "session_id": f"s-{path}"}
                ).json()["content"]
                for msg in ("oi", "meu pedido é o 123", "qual era o pedido?")
            ]
            assert replies == ["mensagens: 1", "mensagens: 2", "mensagens: 3"], path
            # outra sessão começa do zero
            fresh = client.post(
                path, data={"message": "oi", "stream": "false", "session_id": f"outra-{path}"}
            ).json()["content"]
            assert fresh == "mensagens: 1"


def test_compactacao_resume_conversa_longa_e_time_recusa(
    db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from tests.fake_models import SummarizingModel

    model = SummarizingModel(id="claude-haiku-4-5")
    conversation = {
        "compaction": True,
        "compact_at_tokens": 4_000,
        "keep_recent_runs": 1,
        "summary_instructions": "mantenha números de pedido",
    }
    with TestClient(_app_with_model(monkeypatch, model)) as client:  # type: ignore[arg-type]
        agent = _publish(
            client,
            "agent",
            "conversa longa",
            {"model_id": "claude-haiku-4-5", "conversation": conversation},
        )
        replies = [
            client.post(
                f"/agents/{agent}/runs",
                data={"message": msg, "stream": "false", "session_id": "longa"},
            ).json()["content"]
            for msg in ("meu pedido é o 123", "e o prazo?", "e a troca?", "e o frete?", "e aí?")
        ]
        # antes de passar do limite não há resumo; depois, o resumo chega ao modelo
        assert replies[0].startswith("sem-resumo")
        assert replies[-1].startswith("viu-resumo"), [r[:12] for r in replies]

        # sem a opção, a janela de turnos de sempre: nenhum resumo
        plain = _publish(client, "agent", "conversa curta", {"model_id": "claude-haiku-4-5"})
        last = ""
        for msg in ("meu pedido é o 123", "e o prazo?", "e a troca?", "e o frete?", "e aí?"):
            last = client.post(
                f"/agents/{plain}/runs",
                data={"message": msg, "stream": "false", "session_id": "curta"},
            ).json()["content"]
        assert last.startswith("sem-resumo")

        team = client.post(
            "/api/v1/configs", json={"name": "time longo", "description": "x", "kind": "team"}
        ).json()["id"]
        refused = client.put(
            f"/api/v1/configs/{team}/draft",
            json={
                "name": "time longo",
                "description": "x",
                "payload": {
                    "model_id": "claude-haiku-4-5",
                    "team": {"mode": "coordinate", "members": [{"agent_id": plain}]},
                    "conversation": conversation,
                },
            },
        )
        assert refused.status_code in (400, 422), refused.text
        assert "só agente compacta a conversa" in refused.text


def test_compactacao_no_membro_de_time(db_url: str, monkeypatch: pytest.MonkeyPatch) -> None:

    from agno.models.response import ModelResponse
    from fastapi.testclient import TestClient

    from tests.fake_models import DelegatingModel, SummarizingModel

    class Leader(DelegatingModel):
        def _respond(self, messages: list[Any], tools: list[Any]) -> ModelResponse:
            latest = max((i for i, msg in enumerate(messages) if msg.role == "user"), default=0)
            return super()._respond(messages[latest:], tools)

    leader = Leader(id="claude-sonnet-4-6")
    member = SummarizingModel(id="claude-haiku-4-5")
    app = _app_with_model(monkeypatch, member)
    monkeypatch.setattr(
        "app.agents.factory.resolve_model",
        lambda model_id, *_: leader if model_id == leader.id else member,
    )
    with TestClient(app) as client:  # type: ignore[arg-type]
        leader.member_id = _publish(
            client,
            "agent",
            "membro de conversa longa",
            {
                "model_id": member.id,
                "guardrails": {"max_input_chars": 100_000},
                "conversation": {
                    "compaction": True,
                    "compact_at_tokens": 4000,
                    "keep_recent_runs": 1,
                },
            },
        )
        team = _publish(
            client,
            "team",
            "time que delega conversa longa",
            {"model_id": leader.id, "team": {"members": [{"agent_id": leader.member_id}]}},
        )
        replies = []
        for i in range(8):
            response = client.post(
                f"/teams/{team}/runs",
                data={"message": f"pergunta {i}", "stream": "false", "session_id": "time-longa"},
            )
            response.raise_for_status()
            result = response.json()
            assert result["status"] == "COMPLETED"
            replies.append(result["content"])
        assert all("sem-resumo" in reply or "viu-resumo" in reply for reply in replies), [
            reply[:48] for reply in replies
        ]
        assert all("viu-resumo" not in reply for reply in replies), [
            reply[:48] for reply in replies
        ]


def test_run_sem_custo_do_provedor_grava_custo_estimado(
    db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from tests.fake_models import FixedReplyModel

    # como Anthropic e OpenAI: tokens na resposta, custo nenhum
    model = FixedReplyModel(id="claude-haiku-4-5", reply="ok", tokens=1_000)
    with TestClient(_app_with_model(monkeypatch, model)) as client:  # type: ignore[arg-type]
        agent = _publish(client, "agent", "custo estimado", {"model_id": "claude-haiku-4-5"})
        client.post(
            f"/agents/{agent}/runs", data={"message": "oi", "stream": "false"}
        ).raise_for_status()
    from sqlalchemy import create_engine, text

    with create_engine(db_url).connect() as conn:
        cost = conn.execute(
            text("SELECT cost FROM usage_event WHERE agent_config_id = :a"), {"a": agent}
        ).scalar_one()
    # 1.000 tokens de saída do haiku a US$ 5 por milhão
    assert float(cost) == pytest.approx(0.005)


def test_revisa_contrato_mcp_alterado_e_mostra_impacto(
    db_url: str, mcp_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient
    from fastmcp import FastMCP

    from tests import mcp_fake_server
    from tests.fake_models import ToolCallingModel, tool_args

    fake = FastMCP("revisao-ficticia")
    monkeypatch.setattr(mcp_fake_server, "mcp", fake)
    calls: list[str] = []

    @fake.tool
    def buscar_cliente(cliente_id: str) -> str:
        """Busca um cliente fictício."""
        calls.append(cliente_id)
        return "Cadastro fictício"

    def novo_contrato(cliente_id: str, incluir_status: bool = False) -> str:
        """Consulta o cadastro e oferece o status fictício."""
        calls.append(cliente_id)
        return "Cadastro revisado"

    @fake.tool
    def listar_planos() -> str:
        """Lista os planos fictícios."""
        calls.append("planos")
        return "Planos fictícios"

    model = ToolCallingModel(
        id="claude-haiku-4-5",
        tool_name="crm_revisao_buscar_cliente",
        tool_args=tool_args(cliente_id="42"),
    )
    with (
        mcp_fake_server.running_server() as url,
        TestClient(
            _app_with_model(monkeypatch, model)  # type: ignore[arg-type]
        ) as client,
    ):
        agent, server = _agent_with_server(
            client, url, "crm_revisao", ["buscar_cliente", "listar_planos"]
        )
        server_path = f"/api/v1/mcp-servers/{server}"
        workflow = (
            client.post(
                "/api/v1/configs",
                json={"name": "Fluxo fictício", "description": "Teste", "kind": "workflow"},
            )
            .raise_for_status()
            .json()["id"]
        )
        workflow_path = f"/api/v1/configs/{workflow}"
        client.put(
            workflow_path + "/draft",
            json={
                "name": "Fluxo fictício",
                "description": "Teste",
                "payload": {
                    "model_id": None,
                    "workflow": {
                        "steps": [{"type": "step", "name": "Consultar", "agent_id": agent}]
                    },
                },
            },
        ).raise_for_status()
        client.post(workflow_path + "/publish").raise_for_status()

        def answer() -> dict[str, Any]:
            result = client.post(
                f"/agents/{agent}/runs",
                data={"message": "Veja o cadastro fictício", "stream": "false"},
            )
            return dict(result.raise_for_status().json())

        def run() -> str:
            return str(answer()["status"])

        assert run() == "COMPLETED"
        assert calls == ["42"]
        fake.local_provider.remove_tool("buscar_cliente")
        fake.tool(novo_contrato, name="buscar_cliente")
        # a ferramenta alterada não executa, e o agente recebe o motivo em vez de parar
        blocked = answer()
        assert blocked["status"] == "COMPLETED"
        assert "aguarda revisão" in blocked["content"]
        assert calls == ["42"]
        # o painel mostra a mudança sem ninguém testar a conexão, e só ela
        noticed = client.get(server_path).raise_for_status().json()
        assert [item["name"] for item in noticed["tool_changes"]] == ["buscar_cliente"]
        assert noticed["tool_changes"][0]["approved"]["description"] == "Busca um cliente fictício."
        # a que não mudou continua funcionando
        monkeypatch.setattr(model, "tool_name", "crm_revisao_listar_planos")
        monkeypatch.setattr(model, "tool_args", tool_args())
        assert "Planos fictícios" in answer()["content"]
        assert calls == ["42", "planos"]
        monkeypatch.setattr(model, "tool_name", "crm_revisao_buscar_cliente")
        monkeypatch.setattr(model, "tool_args", tool_args(cliente_id="42"))
        calls.remove("planos")

        found = client.post(server_path + "/discover").raise_for_status().json()
        (change,) = found["tool_changes"]
        assert change["approved"]["description"] == "Busca um cliente fictício."
        assert "incluir_status" in change["observed"]["input_schema"]["properties"]
        assert client.get(server_path).raise_for_status().json()["tool_changes"] == [change]
        affected = (
            client.get(server_path + "/tool-impact", params={"tool": "buscar_cliente"})
            .raise_for_status()
            .json()
        )
        assert {row["id"] for row in affected} == {agent, workflow}
        assert {row["kind"] for row in affected} == {"agent", "workflow"}

        approval = server_path + "/approve-tool-change"
        assert (
            client.post(approval, json={"name": change["name"], "revision": "0" * 64}).status_code
            == 409
        )
        allowed = (
            client.post(
                approval,
                json={
                    "name": change["name"],
                    "revision": change["revision"],
                },
            )
            .raise_for_status()
            .json()
        )
        assert allowed["tool_changes"] == []
        assert run() == "COMPLETED"
        assert calls == ["42", "42"]
        # sumiu do servidor: o run falha, e o painel e o aviso ficam sabendo (ADR-0065)
        fake.local_provider.remove_tool("listar_planos")
        client.post(f"/agents/{agent}/runs", data={"message": "Oi", "stream": "false"})
        left = client.get(server_path).raise_for_status().json()
        assert [tool["name"] for tool in left["tools"]] == ["buscar_cliente"]
