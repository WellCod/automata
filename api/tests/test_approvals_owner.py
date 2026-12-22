"""Aprovações pendentes: cada usuário vê as dele, o owner vê todas (Fase 28)."""

import os
from collections.abc import Generator

import pytest
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings


def _pair() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()
    public = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return private, public


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    private, public = _pair()
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        env = {
            "DATABASE_URL": url,
            "JWT_PRIVATE_KEY": private,
            "JWT_PUBLIC_KEY": public,
            "DEMO_REPLAY": "true",
        }
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        from app.main import create_app

        app = create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=False)
        with TestClient(app) as c:
            yield c
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()


def _h(sub: str, scopes: list[str]) -> dict[str, str]:
    from app.auth import issue_token

    return {"Authorization": f"Bearer {issue_token(sub, scopes)}"}


def test_viewer_ve_so_as_proprias_pendencias(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.run import AgentRun
    from app.schemas.user import ROLE_SCOPES, UserRole

    owner = _h("owner", ["agent_os:admin"])
    config = {"name": "loja", "description": "Use para loja"}
    agent_id = client.post("/api/v1/configs", json=config, headers=owner).json()["id"]
    tool = {"tool_call_id": "c1", "tool_name": "estornar", "tool_args": {"valor": 120}}
    with Session(get_engine()) as session:
        for user in ("ana", "bruno"):
            session.add(
                AgentRun(
                    agent_config_id=agent_id,
                    user_id=user,
                    run_id=f"run-{user}",
                    session_id=f"s-{user}",
                    status="paused",
                    pending_tools=[tool],
                )
            )
        session.commit()

    viewer = ROLE_SCOPES[UserRole.viewer]
    seen = client.get("/api/v1/approvals", headers=_h("ana", viewer))
    assert seen.status_code == 200, seen.text
    assert [i["user_id"] for i in seen.json()] == ["ana"]

    editor = ROLE_SCOPES[UserRole.editor]
    assert client.get("/api/v1/approvals", headers=_h("carla", editor)).json() == []

    everyone = client.get("/api/v1/approvals", headers=owner).json()
    assert sorted(i["user_id"] for i in everyone) == ["ana", "bruno"]


def test_registro_das_revisoes_so_para_o_dono_e_o_owner(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.run import AgentRun
    from app.models.user import User
    from app.schemas.user import ROLE_SCOPES, UserRole

    owner = _h("owner", ["agent_os:admin"])
    config = {"name": "fluxo", "description": "Use para fluxo"}
    config_id = client.post("/api/v1/configs", json=config, headers=owner).json()["id"]
    entry = {
        "step_id": "s1",
        "step_name": "analise",
        "decision": "edited",
        "by": "ana",
        "at": "2026-10-30T10:00:00+00:00",
        "before": "R$ 120",
        "after": "R$ 210",
    }
    with Session(get_engine()) as session:
        carla = User(email="carla@exemplo.com", hashed_password="x", role=UserRole.editor)
        session.add(carla)
        session.flush()
        # quem decidiu fica pelo id; a leitura mostra o e-mail, e o que não é usuário passa igual
        approved = {**entry, "decision": "approved", "by": str(carla.id)}
        session.add(
            AgentRun(
                agent_config_id=config_id,
                user_id="ana",
                run_id="run-revisado",
                status="success",
                review_log=[entry, approved],
            )
        )
        session.commit()

    viewer = ROLE_SCOPES[UserRole.viewer]
    mine = client.get("/api/v1/runs/run-revisado/reviews", headers=_h("ana", viewer))
    assert mine.status_code == 200 and mine.json()[0]["after"] == "R$ 210"
    assert [e["by"] for e in mine.json()] == ["ana", "carla@exemplo.com"]
    other = client.get("/api/v1/runs/run-revisado/reviews", headers=_h("bruno", viewer))
    assert other.status_code == 403
    assert client.get("/api/v1/runs/run-revisado/reviews", headers=owner).status_code == 200


def test_registro_de_revisoes_acrescenta_sem_perder_entrada(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.run import AgentRun
    from app.repositories.run import RunRepository

    owner = _h("owner", ["agent_os:admin"])
    config = {"name": "fluxo concorrente", "description": "Use para fluxo"}
    config_id = client.post("/api/v1/configs", json=config, headers=owner).json()["id"]
    with Session(get_engine()) as session:
        session.add(
            AgentRun(agent_config_id=config_id, user_id="ana", run_id="run-dois", status="paused")
        )
        session.commit()
    # a primeira sessão já leu o run quando a segunda grava: o UPDATE com || não
    # sobrescreve com o que ela leu antes
    with Session(get_engine()) as first:
        stale = first.query(AgentRun).filter(AgentRun.run_id == "run-dois").one()
        assert stale.review_log is None
        with Session(get_engine()) as second:
            RunRepository(second).append_reviews("run-dois", [{"step_id": "b", "decision": "x"}])
            second.commit()
        RunRepository(first).append_reviews("run-dois", [{"step_id": "a", "decision": "y"}])
        first.commit()
    with Session(get_engine()) as session:
        found = RunRepository(session).reviews("run-dois")
    assert found is not None
    assert sorted(e["step_id"] for e in found[1]) == ["a", "b"]


def test_revisao_vencida_sai_de_aprovacoes_e_cancela_o_run(client: TestClient) -> None:
    """Fase 44: o Agno só confere o prazo no continue; o run vencido ficava pausado."""
    from datetime import UTC, datetime, timedelta

    from app.agents.review_timeout import expire_reviews
    from app.db import get_engine
    from app.models.run import AgentRun

    owner = _h("owner", ["agent_os:admin"])
    config = {"name": "triagem", "description": "Use para triagem"}
    config_id = client.post("/api/v1/configs", json=config, headers=owner).json()["id"]
    now = datetime.now(UTC)

    def step(hours: float | None) -> dict[str, object]:
        at = (now + timedelta(hours=hours)).isoformat() if hours is not None else None
        return {
            "step_id": "s1",
            "step_name": "consolidação",
            "when": "after",
            "message": None,
            "output": "resposta",
            "timeout_at": at,
        }

    with Session(get_engine()) as session:
        for run_id, hours in (("vencido", -1), ("no-prazo", 2), ("sem-prazo", None)):
            session.add(
                AgentRun(
                    agent_config_id=config_id,
                    user_id="ana",
                    run_id=run_id,
                    status="paused",
                    pending_steps=[step(hours)],
                )
            )
        session.commit()

    with Session(get_engine()) as session:
        assert expire_reviews(session, now) == ["vencido"]
        assert expire_reviews(session, now) == []  # a segunda rodada não repete

    pending = {i["run_id"] for i in client.get("/api/v1/approvals", headers=owner).json()}
    assert "vencido" not in pending and {"no-prazo", "sem-prazo"} <= pending
    with Session(get_engine()) as session:
        run = session.query(AgentRun).filter_by(run_id="vencido").one()
        assert (run.status, run.stop_reason, run.pending_steps) == (
            "cancelled",
            "review_timeout",
            None,
        )
        assert run.review_log is not None and run.review_log[-1]["decision"] == "timeout"


def test_aprovacao_mostra_o_email_de_quem_pediu(client: TestClient) -> None:
    """Fase 44: Aprovações mostrava o id do usuário onde deveria aparecer a pessoa."""
    from app.db import get_engine
    from app.models.run import AgentRun
    from app.models.user import User
    from app.schemas.user import UserRole

    owner = _h("owner", ["agent_os:admin"])
    config = {"name": "estorno", "description": "Use para estorno"}
    config_id = client.post("/api/v1/configs", json=config, headers=owner).json()["id"]
    tool = {"tool_call_id": "c9", "tool_name": "estornar", "tool_args": {}}
    with Session(get_engine()) as session:
        dora = User(email="dora@exemplo.com", hashed_password="x", role=UserRole.editor)
        session.add(dora)
        session.flush()
        for user_id, run_id in ((str(dora.id), "run-dora"), ("integration:abc", "run-token")):
            session.add(
                AgentRun(
                    agent_config_id=config_id,
                    user_id=user_id,
                    run_id=run_id,
                    status="paused",
                    pending_tools=[tool],
                )
            )
        session.commit()
    items = {i["run_id"]: i for i in client.get("/api/v1/approvals", headers=owner).json()}
    assert items["run-dora"]["requested_by"] == "dora@exemplo.com"
    assert items["run-token"]["requested_by"] == "integration:abc"


def test_caixa_de_entrada_respeita_dono_e_nao_expoe_erro(client: TestClient) -> None:
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    from app.authz import Scope
    from app.db import get_engine
    from app.models.run import AgentRun
    from app.schemas.user import ROLE_SCOPES, UserRole

    owner = _h("owner", ["agent_os:admin"])
    config = client.post(
        "/api/v1/configs",
        headers=owner,
        json={"name": "Operação de teste", "description": "Teste local"},
    )
    config.raise_for_status()
    config_id = config.json()["id"]
    ana, bruno, old = uuid4(), uuid4(), uuid4()
    with Session(get_engine()) as session:
        session.add_all(
            [
                AgentRun(
                    id=record,
                    agent_config_id=config_id,
                    user_id=user,
                    status="error",
                    error="mensagem interna fictícia",
                    created_at=datetime.now(UTC) - timedelta(days=age),
                )
                for record, user, age in ((ana, "ana", 0), (bruno, "bruno", 0), (old, "ana", 8))
            ]
        )
        session.commit()

    endpoint = "/api/v1/operations/failed-runs"
    viewer = _h("ana", ROLE_SCOPES[UserRole.viewer])
    mine = client.get(endpoint, headers=viewer)
    assert mine.status_code == 200
    result = mine.json()
    assert [item["id"] for item in result] == [str(ana)]
    assert set(result[0]) == {"id", "config_id", "name", "kind", "created_at"}
    assert {item["id"] for item in client.get(endpoint, headers=owner).json()} == {
        str(ana),
        str(bruno),
    }
    assert client.get(endpoint, headers=_h("ana", [Scope.METRICS_READ])).status_code == 403

    day_route = "/api/v1/metrics/day-runs"
    day_params = {"day": datetime.now(UTC).date().isoformat()}
    daily = client.get(day_route, params=day_params, headers=viewer).json()
    assert daily["total"] == 1 and [item["id"] for item in daily["items"]] == [str(ana)]
    assert set(daily["items"][0]) == {"id", "config_id", "name", "kind", "created_at"}
    assert client.get(day_route, params=day_params, headers=owner).json()["total"] == 2

    runs = f"/api/v1/configs/{config_id}/runs"
    assert client.get(runs, params={"record_id": bruno}, headers=viewer).json()["items"] == []
    matching = client.get(runs, params={"record_id": ana}, headers=viewer).json()["items"]
    assert [item["id"] for item in matching] == [str(ana)]


def test_falha_de_workflow_aparece_uma_vez_na_caixa_de_entrada(client: TestClient) -> None:
    from uuid import uuid4

    from app.db import get_engine
    from app.models.run import AgentRun

    owner = _h("owner", ["agent_os:admin"])
    ids = {}
    for name, kind in (("etapa", "agent"), ("fluxo", "workflow")):
        body = {"name": name, "description": "Teste local", "kind": kind}
        created = client.post("/api/v1/configs", headers=owner, json=body).raise_for_status()
        ids[name] = created.json()["id"]
    failed_flow, failed_step, tolerated_step = uuid4(), uuid4(), uuid4()
    with Session(get_engine()) as session:
        for record, config, run_id, status, parent in (
            (failed_flow, "fluxo", "fluxo-1", "error", None),
            (failed_step, "etapa", "etapa-1", "error", "fluxo-1"),
            # a etapa falhou e o fluxo seguiu (on_error=skip): só ela mostra a falha
            (uuid4(), "fluxo", "fluxo-2", "success", None),
            (tolerated_step, "etapa", "etapa-2", "error", "fluxo-2"),
        ):
            session.add(
                AgentRun(
                    id=record,
                    agent_config_id=ids[config],
                    user_id="ana",
                    run_id=run_id,
                    status=status,
                    parent_run_id=parent,
                )
            )
        session.commit()
    listed = client.get("/api/v1/operations/failed-runs", headers=owner).raise_for_status().json()
    mine = [item["id"] for item in listed if item["config_id"] in ids.values()]
    assert sorted(mine) == sorted([str(failed_flow), str(tolerated_step)])


def test_resumo_de_conectores_omite_configuracao_e_segredos(client: TestClient) -> None:
    from app.authz import Scope
    from app.db import get_engine
    from app.models.knowledge_base import KnowledgeBase
    from app.models.knowledge_connector import KnowledgeConnector

    with Session(get_engine()) as session:
        base = KnowledgeBase(
            name="Base de teste",
            slug="base_teste_operacao",
            embedder="openai",
            embedder_model="text-embedding-3-small",
            dimensions=1536,
            vector_table="base_teste_operacao",
            updated_by="owner",
        )
        session.add(base)
        session.flush()
        for status in ("failed", "ok"):
            session.add(
                KnowledgeConnector(
                    base_id=base.id,
                    kind="github",
                    name=f"Conector {status}",
                    settings={"repository": "exemplo/fixture"},
                    last_status=status,
                    last_message="diagnóstico fictício reservado",
                    secret_encrypted="credencial fictícia reservada",
                    created_by="owner",
                )
            )
        session.commit()

    endpoint = "/api/v1/operations/failed-syncs"
    response = client.get(endpoint, headers=_h("ana", [Scope.KNOWLEDGE_READ]))
    assert response.status_code == 200
    result = response.json()
    assert [item["name"] for item in result] == ["Conector failed"]
    assert set(result[0]) == {"id", "base_id", "base_name", "name", "last_sync_at"}
    assert client.get(endpoint, headers=_h("ana", [Scope.METRICS_READ])).status_code == 403
