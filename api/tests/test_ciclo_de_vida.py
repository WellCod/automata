"""Duplicar, arquivar, exportar e importar configs (ADR-0055)."""

import os
import uuid
from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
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
    from app.main import create_app

    model = FixedReplyModel(id="claude-haiku-4-5", reply="ok", tokens=100)
    monkeypatch.setattr(factory, "resolve_model", lambda *a, **k: model)
    app = create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)
    with TestClient(app) as c:
        yield c


def _create(
    client: TestClient,
    name: str,
    payload: dict[str, Any] | None = None,
    kind: str = "agent",
    publish: bool = True,
) -> str:
    config = {"name": name, "description": "descrição", "kind": kind}
    created = client.post("/api/v1/configs", json=config)
    created.raise_for_status()
    config_id = str(created.json()["id"])
    body = payload or {
        "model_id": "claude-haiku-4-5",
        "instructions": {"objective": f"objetivo de {name}"},
    }
    draft = client.put(
        f"/api/v1/configs/{config_id}/draft",
        json={"name": name, "description": "descrição", "payload": body},
    )
    assert draft.is_success, draft.text
    if publish:
        client.post(f"/api/v1/configs/{config_id}/publish").raise_for_status()
    return config_id


def _team_payload(agent_id: str) -> dict[str, Any]:
    return {"model_id": "claude-haiku-4-5", "team": {"members": [{"agent_id": agent_id}]}}


def _workflow_payload(**target: str) -> dict[str, Any]:
    return {"workflow": {"steps": [{"type": "step", "name": "Etapa", **target}]}}


def _detail(client: TestClient, config_id: str) -> dict[str, Any]:
    detail: dict[str, Any] = client.get(f"/api/v1/configs/{config_id}").json()
    return detail


def _listed(client: TestClient, name: str, archived: bool = False) -> list[str]:
    page = client.get("/api/v1/configs", params={"q": name, "archived": archived}).json()
    return [item["id"] for item in page["items"]]


def _archive(client: TestClient, config_id: str) -> Any:
    return client.post(f"/api/v1/configs/{config_id}/archive")


def _add(*rows: Any) -> None:
    from app.db import get_engine

    with Session(get_engine()) as session:
        session.add_all(rows)
        session.commit()


def _name() -> str:
    return f"cfg-{uuid.uuid4().hex[:10]}"


def test_copia_leva_o_payload_mas_nao_as_versoes(client: TestClient) -> None:
    name = _name()
    source = _create(client, name)
    copy = client.post(f"/api/v1/configs/{source}/duplicate")
    assert copy.status_code == 201, copy.text
    assert copy.json()["name"] == f"{name} (cópia)"
    detail = _detail(client, copy.json()["id"])
    assert detail["current_version"] is None
    assert detail["payload"] == _detail(client, source)["payload"]


def test_copia_prefere_o_rascunho_da_origem(client: TestClient) -> None:
    source = _create(client, _name())
    payload = {"model_id": "claude-haiku-4-5", "instructions": {"objective": "rascunho novo"}}
    client.put(
        f"/api/v1/configs/{source}/draft",
        json={"name": "x", "description": "x", "payload": payload},
    ).raise_for_status()
    copy = client.post(f"/api/v1/configs/{source}/duplicate").json()
    assert _detail(client, copy["id"])["payload"]["instructions"]["objective"] == "rascunho novo"


def test_nome_da_copia_cabe_na_coluna() -> None:
    from app.services.config_lifecycle import copy_name

    assert len(copy_name("a" * 255)) == 255
    assert copy_name("a" * 255).endswith("(cópia)")


def test_copia_respeita_o_plano(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    source = _create(client, _name())
    monkeypatch.setattr(get_settings(), "plan_max_configs", 1)
    assert client.post(f"/api/v1/configs/{source}/duplicate").status_code == 409


def test_arquivado_sai_da_lista_do_agentos_e_do_run(client: TestClient) -> None:
    name = _name()
    agent = _create(client, name)
    assert agent in {item["id"] for item in client.get("/agents").json()}

    archived = _archive(client, agent)
    assert archived.status_code == 200, archived.text
    assert archived.json()["archived_at"] is not None
    assert _listed(client, name) == []
    assert _listed(client, name, archived=True) == [agent]
    assert agent not in {item["id"] for item in client.get("/agents").json()}
    run = client.post(f"/agents/{agent}/runs", data={"message": "oi", "stream": "false"})
    assert run.status_code >= 400


def test_arquivado_nao_muda_nem_publica_ate_voltar(client: TestClient) -> None:
    agent = _create(client, _name())
    _archive(client, agent).raise_for_status()
    draft = client.put(
        f"/api/v1/configs/{agent}/draft",
        json={"name": "x", "description": "x", "payload": {"model_id": "claude-haiku-4-5"}},
    )
    assert draft.status_code == 400, draft.text
    assert "arquivado" in draft.text

    client.delete(f"/api/v1/configs/{agent}/archive").raise_for_status()
    assert agent in {item["id"] for item in client.get("/agents").json()}
    run = client.post(f"/agents/{agent}/runs", data={"message": "oi", "stream": "false"})
    assert run.status_code == 200, run.text


def test_arquivar_e_recusado_com_time_e_workflow_dependentes(client: TestClient) -> None:
    agent = _create(client, _name())
    team = _create(client, "Time que usa", _team_payload(agent), kind="team")
    workflow = _create(
        client, "Fluxo que usa", _workflow_payload(team_id=team), kind="workflow", publish=False
    )
    refused = _archive(client, agent)
    assert refused.status_code == 409
    assert "time 'Time que usa'" in refused.json()["detail"]
    # o rascunho do workflow já conta: publicá-lo depois quebraria
    assert "workflow 'Fluxo que usa'" in _archive(client, team).json()["detail"]

    for config_id in (workflow, team, agent):
        assert _archive(client, config_id).status_code == 200


def test_arquivar_e_recusado_com_canal_token_ou_aprovacao(client: TestClient) -> None:
    from app.models.channel import Channel
    from app.models.eval import EvalRun
    from app.models.integration import Integration
    from app.models.run import AgentRun

    with_channel, with_token, with_approval, with_old_token = (
        _create(client, _name()) for _ in range(4)
    )

    now = datetime.now(UTC)
    version_id = _detail(client, with_old_token)["current_version"]["id"]
    eval_run_id = uuid.uuid4()
    eval_run = EvalRun(
        id=eval_run_id,
        agent_config_id=uuid.UUID(with_old_token),
        version_id=uuid.UUID(version_id),
        status="completed",
        total=1,
        cases=[],
        started_by="teste",
    )
    _add(eval_run)
    _add(
        Channel(
            kind="slack",
            name="Suporte",
            config_id=uuid.UUID(with_channel),
            credentials_encrypted="x",
            created_by="teste",
        ),
        Integration(name="site", agent_ids=[with_token], created_by="teste"),
        Integration(
            name="revogada", agent_ids=[with_old_token], created_by="teste", revoked_at=now
        ),
        AgentRun(
            run_id=uuid.uuid4().hex,
            user_id="teste",
            agent_config_id=uuid.UUID(with_approval),
            status="paused",
            pending_tools=[{"tool_call_id": "c1", "tool_name": "cancelar"}],
        ),
        # run da suíte parado numa tool: não aparece em Aprovações, então não prende o config
        AgentRun(
            run_id=uuid.uuid4().hex,
            user_id="teste",
            agent_config_id=uuid.UUID(with_old_token),
            status="paused",
            eval_run_id=eval_run_id,
            pending_tools=[{"tool_call_id": "c2", "tool_name": "cancelar"}],
        ),
    )
    assert "canal 'Suporte'" in _archive(client, with_channel).json()["detail"]
    assert "integração 'site'" in _archive(client, with_token).json()["detail"]
    assert "aprovação pendente" in _archive(client, with_approval).json()["detail"]
    assert _archive(client, with_old_token).status_code == 200


def test_arquivado_nao_entra_em_time_canal_nem_suite(client: TestClient) -> None:
    agent = _create(client, _name())
    _archive(client, agent).raise_for_status()
    team = client.post(
        "/api/v1/configs", json={"name": _name(), "description": "x", "kind": "team"}
    ).json()["id"]
    draft = client.put(
        f"/api/v1/configs/{team}/draft",
        json={"name": "x", "description": "x", "payload": _team_payload(agent)},
    )
    assert "está arquivado" in draft.text
    token = client.post("/api/v1/integrations", json={"name": "site", "agent_ids": [agent]})
    assert token.status_code == 400
    suite = client.post(f"/api/v1/configs/{agent}/eval-runs", json={"target": "current"})
    assert suite.status_code == 409, suite.text


def test_desarquivar_respeita_o_plano(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    agent = _create(client, _name())
    _archive(client, agent).raise_for_status()
    monkeypatch.setattr(get_settings(), "plan_max_configs", 1)
    assert client.delete(f"/api/v1/configs/{agent}/archive").status_code == 409


def test_nota_da_versao_aparece_na_lista(client: TestClient) -> None:
    agent = _create(client, _name(), publish=False)
    draft = _detail(client, agent)["draft_version"]["id"]
    published = client.post(
        f"/api/v1/configs/{agent}/publish",
        json={
            "draft_version_id": draft,
            "current_version_id": None,
            "label": "  Tom mais formal  ",
        },
    )
    assert published.is_success, published.text
    versions = client.get(f"/api/v1/configs/{agent}/versions").json()
    assert "Tom mais formal" in {version["label"] for version in versions}


def _knowledge_and_mcp() -> tuple[str, str, str]:
    """Servidor MCP com duas tools aprovadas e uma base; devolve os ids e o sufixo do slug."""
    from app.models.knowledge_base import KnowledgeBase
    from app.models.mcp_server import McpServer

    suffix = uuid.uuid4().hex[:8]
    server = McpServer(
        id=uuid.uuid4(),
        name=f"Pedidos {suffix}",
        slug=f"pedidos-{suffix}",
        url="https://segredo.exemplo.com/mcp",
        tools_snapshot=[
            {"name": "consultar", "description": "", "input_schema": {}},
            {"name": "cancelar", "description": "", "input_schema": {}},
        ],
        updated_by="teste",
    )
    base = KnowledgeBase(
        id=uuid.uuid4(),
        name=f"Políticas {suffix}",
        slug=f"politicas-{suffix}",
        embedder="openai",
        embedder_model="text-embedding-3-small",
        dimensions=1536,
        vector_table=f"kb_{suffix}",
        updated_by="teste",
    )
    ids = str(server.id), str(base.id), suffix
    _add(server, base)
    return ids


def _linked_payload(server_id: str, base_id: str) -> dict[str, Any]:
    return {
        "model_id": "claude-haiku-4-5",
        "mcp_servers": [
            {
                "server_id": server_id,
                "tools": ["consultar", "cancelar"],
                "require_confirmation": ["consultar", "cancelar"],
            }
        ],
        "knowledge": [{"base_id": base_id, "max_results": 3}],
    }


def test_arquivo_exportado_nao_leva_url_nem_versao_fixada(client: TestClient) -> None:
    server_id, base_id, suffix = _knowledge_and_mcp()
    member = _create(client, _name(), _linked_payload(server_id, base_id))
    version_id = _detail(client, member)["current_version"]["id"]
    payload = _team_payload(member)
    payload["team"]["members"][0]["version_id"] = version_id
    team = _create(client, "Time Ação", payload, kind="team")

    exported = client.get(f"/api/v1/configs/{team}/export")
    assert exported.status_code == 200, exported.text
    assert "time-acao.automata.json" in exported.headers["content-disposition"]
    assert "segredo.exemplo.com" not in exported.text
    assert version_id not in exported.text
    package = exported.json()
    assert package["mcp_servers"][server_id]["slug"] == f"pedidos-{suffix}"
    assert package["knowledge_bases"][base_id]["slug"] == f"politicas-{suffix}"
    assert list(package["configs"]) == [member]


def _package(client: TestClient, config_id: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/configs/{config_id}/export")
    assert response.is_success, response.text
    package: dict[str, Any] = response.json()
    return package


def test_importar_time_cria_os_membros_como_rascunho(client: TestClient) -> None:
    member_name, team_name = _name(), _name()
    member = _create(client, member_name)
    team = _create(client, team_name, _team_payload(member), kind="team")
    package = _package(client, team)
    # como se fosse outra instância: ninguém com o nome do membro
    package["configs"][member]["name"] = f"{member_name}-novo"
    package["name"] = f"{team_name}-novo"

    preview = client.post("/api/v1/configs/import/preview", json=package).json()
    assert preview["errors"] == []
    assert [(item["name"], item["created"]) for item in preview["configs"]] == [
        (f"{member_name}-novo", True),
        (f"{team_name}-novo", True),
    ]
    assert all(item["id"] is None for item in preview["configs"])
    assert _listed(client, f"{team_name}-novo") == []

    imported = client.post("/api/v1/configs/import", json=package)
    assert imported.status_code == 201, imported.text
    new_member, new_team = (item["id"] for item in imported.json()["configs"])
    detail = _detail(client, new_team)
    assert detail["current_version"] is None
    assert detail["payload"]["team"]["members"][0]["agent_id"] == new_member
    # só rascunho: publicar o time antes do membro continua recusado
    assert client.post(f"/api/v1/configs/{new_team}/publish").status_code == 400


def test_importar_aproveita_o_publicado_de_mesmo_nome(client: TestClient) -> None:
    member = _create(client, _name())
    team = _create(client, _name(), _team_payload(member), kind="team")
    imported = client.post("/api/v1/configs/import", json=_package(client, team)).json()
    assert [(item["id"], item["created"]) for item in imported["configs"]][0] == (member, False)


def test_importar_avisa_o_que_falta_e_segue(client: TestClient) -> None:
    server_id, base_id, suffix = _knowledge_and_mcp()
    package = _package(client, _create(client, _name(), _linked_payload(server_id, base_id)))
    package["knowledge_bases"][base_id]["slug"] = "nao-existe"
    package["payload"]["mcp_servers"][0]["tools"].append("reembolsar")

    imported = client.post("/api/v1/configs/import", json=package)
    assert imported.status_code == 201, imported.text
    warnings = " ".join(imported.json()["warnings"])
    assert "base 'nao-existe' não existe aqui" in warnings
    assert "reembolsar" in warnings
    payload = _detail(client, imported.json()["configs"][0]["id"])["payload"]
    assert payload["knowledge"] == []
    assert payload["mcp_servers"][0]["tools"] == ["consultar", "cancelar"]
    assert suffix in package["mcp_servers"][server_id]["slug"]


@pytest.mark.parametrize("problem", ["ciclo", "fora do arquivo", "campo"])
def test_arquivo_ruim_nao_grava_nada(client: TestClient, problem: str) -> None:
    name = _name()
    team = _create(client, name, _team_payload(_create(client, _name())), kind="team")
    package = _package(client, team)
    package["name"] = f"{name}-ruim"
    nested = str(uuid.uuid4())
    if problem == "ciclo":
        package["payload"]["team"]["members"] = [{"agent_id": nested}]
        package["configs"] = {
            nested: {
                "kind": "team",
                "name": f"{name}-laço",
                "description": "x",
                "payload": _team_payload(nested),
            }
        }
    elif problem == "fora do arquivo":
        package["payload"]["team"]["members"] = [{"agent_id": nested}]
    else:
        package["payload"]["run"] = {"tool_call_limit": "muitas"}
    assert client.post("/api/v1/configs/import/preview", json=package).json()["errors"]
    assert client.post("/api/v1/configs/import", json=package).status_code == 400
    assert _listed(client, f"{name}-") == []


def test_vinculo_e_arquivamento_nao_passam_juntos(client: TestClient) -> None:
    """Quem cita o agente prende a linha: o arquivamento espera e então vê o vínculo."""
    from sqlalchemy.exc import OperationalError

    from app.db import get_engine
    from app.models.config import AgentConfig
    from app.repositories.config import ConfigRepository

    agent = uuid.UUID(_create(client, _name()))
    with Session(get_engine()) as linking, Session(get_engine()) as archiving:
        assert ConfigRepository(linking).get_config_to_link(agent) is not None
        with pytest.raises(OperationalError):
            archiving.scalar(
                select(AgentConfig).where(AgentConfig.id == agent).with_for_update(nowait=True)
            )


@pytest.mark.parametrize("kind", ["team", "workflow"])
def test_salvar_quem_cita_prende_o_citado(client: TestClient, kind: str) -> None:
    """O salvamento de verdade trava a linha, e não só a função que faz isso."""
    from sqlalchemy.exc import OperationalError

    from app.db import get_engine
    from app.models.config import AgentConfig
    from app.repositories.config import ConfigRepository
    from app.schemas.config import ConfigKind, ConfigPayload
    from app.services.config import ConfigService

    agent = _create(client, _name())
    body = _team_payload(agent) if kind == "team" else _workflow_payload(agent_id=agent)
    with Session(get_engine()) as linking, Session(get_engine()) as archiving:
        service = ConfigService(ConfigRepository(linking))
        config = service.create_config(_name(), "x", ConfigKind(kind))
        service.save_draft(config.id, ConfigPayload.model_validate(body), "teste")
        with pytest.raises(OperationalError):
            archiving.scalar(
                select(AgentConfig)
                .where(AgentConfig.id == uuid.UUID(agent))
                .with_for_update(nowait=True)
            )


def test_time_nao_desarquiva_com_membro_arquivado(client: TestClient) -> None:
    agent = _create(client, _name())
    team = _create(client, _name(), _team_payload(agent), kind="team")
    for config_id in (team, agent):
        _archive(client, config_id).raise_for_status()
    refused = client.delete(f"/api/v1/configs/{team}/archive")
    assert refused.status_code == 409, refused.text
    assert "está arquivado" in refused.json()["detail"]
    for config_id in (agent, team):
        assert client.delete(f"/api/v1/configs/{config_id}/archive").status_code == 200


def test_arquivado_nao_liga_canario(client: TestClient) -> None:
    agent = _create(client, _name())
    first = _detail(client, agent)["current_version"]["id"]
    client.put(
        f"/api/v1/configs/{agent}/draft",
        json={"name": "x", "description": "x", "payload": {"model_id": "claude-haiku-4-5"}},
    ).raise_for_status()
    client.post(f"/api/v1/configs/{agent}/publish").raise_for_status()
    _archive(client, agent).raise_for_status()
    started = client.post(
        f"/api/v1/configs/{agent}/canary", json={"percent": 10, "version_id": first}
    )
    assert started.status_code == 409, started.text


def test_aprovador_so_por_pessoa_vai_no_arquivo_como_owner(client: TestClient) -> None:
    """Sem as pessoas da origem a política ficaria vazia, e o arquivo não entraria."""
    from app.db import get_engine
    from app.models.config import AgentConfigVersion

    agent = _create(client, _name())
    version_id = uuid.UUID(_detail(client, agent)["current_version"]["id"])
    with Session(get_engine()) as session:
        version = session.get_one(AgentConfigVersion, version_id)
        run = {**version.payload["run"], "approvers": {"user_ids": [str(uuid.uuid4())]}}
        version.payload = {**version.payload, "run": run}
        session.commit()
    package = _package(client, agent)
    assert package["payload"]["run"]["approvers"]["roles"] == ["owner"]
    imported = client.post("/api/v1/configs/import", json=package)
    assert imported.status_code == 201, imported.text
    assert "escolha de novo as pessoas" in " ".join(imported.json()["warnings"])


def test_membros_de_mesmo_nome_nao_viram_o_mesmo(client: TestClient) -> None:
    name, team_name = _name(), _name()
    first, second = _create(client, name), _create(client, _name())
    payload = _team_payload(first)
    payload["team"]["members"].append({"agent_id": second})
    package = _package(client, _create(client, team_name, payload, kind="team"))
    # na origem os dois tinham o nome que aqui só um tem
    package["configs"][second]["name"] = name
    imported = client.post("/api/v1/configs/import", json=package)
    assert imported.status_code == 201, imported.text
    team = client.get(f"/api/v1/configs/{imported.json()['configs'][-1]['id']}")
    assert team.status_code == 200
    members = [member["agent_id"] for member in team.json()["payload"]["team"]["members"]]
    assert len(set(members)) == 2 and first in members


def test_dois_servidores_com_o_mesmo_slug_no_arquivo_sao_recusados(client: TestClient) -> None:
    server_id, base_id, _ = _knowledge_and_mcp()
    package = _package(client, _create(client, _name(), _linked_payload(server_id, base_id)))
    other = str(uuid.uuid4())
    package["mcp_servers"][other] = package["mcp_servers"][server_id]
    package["payload"]["mcp_servers"].append(
        {**package["payload"]["mcp_servers"][0], "server_id": other}
    )
    refused = client.post("/api/v1/configs/import", json=package)
    assert refused.status_code == 400, refused.text
    assert "servidor MCP repetido" in refused.json()["detail"]


def test_arquivo_sem_lista_de_confirmacao_pede_todas(client: TestClient) -> None:
    server_id, base_id, _ = _knowledge_and_mcp()
    package = _package(client, _create(client, _name(), _linked_payload(server_id, base_id)))
    del package["payload"]["mcp_servers"][0]["require_confirmation"]
    imported = client.post("/api/v1/configs/import", json=package)
    assert imported.status_code == 201, imported.text
    payload = _detail(client, imported.json()["configs"][0]["id"])["payload"]
    assert payload["mcp_servers"][0]["require_confirmation"] == ["consultar", "cancelar"]
