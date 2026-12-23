"""Integração estável com credencial renovável (ADR-0052)."""

import json
import os
import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.test_eval_webhook import Receiver
from tests.test_integrations import _keys
from tests.test_memory import FACT, MemoryAwareModel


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
            # o receptor de avisos é http em 127.0.0.1: só passa pela allowlist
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
            factory, "resolve_model", lambda *a, **k: MemoryAwareModel(id="claude-haiku-4-5")
        )
        with TestClient(
            create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=True)
        ) as test_client:
            yield test_client
    patch.undo()
    get_settings.cache_clear()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _owner() -> dict[str, str]:
    from app.auth import issue_token

    return _bearer(issue_token("owner", ["agent_os:admin"]))


def _publish(client: TestClient, name: str) -> str:
    body = {"name": name, "description": f"Use para {name}"}
    agent_id = client.post("/api/v1/configs", json=body, headers=_owner()).json()["id"]
    client.put(
        f"/api/v1/configs/{agent_id}/draft",
        json={**body, "payload": {"model_id": "claude-haiku-4-5", "memory": {"enabled": True}}},
        headers=_owner(),
    ).raise_for_status()
    client.post(f"/api/v1/configs/{agent_id}/publish", headers=_owner()).raise_for_status()
    return str(agent_id)


def _create(client: TestClient, *agent_ids: str, days: int = 30, **extra: Any) -> dict[str, Any]:
    response = client.post(
        "/api/v1/integrations",
        json={
            "name": "loja fictícia",
            "agent_ids": list(agent_ids),
            "expires_in_days": days,
            **extra,
        },
        headers=_owner(),
    )
    assert response.status_code == 201, response.text
    issued: dict[str, Any] = response.json()
    return issued


def _renew(client: TestClient, integration_id: str, **body: int) -> Any:
    return client.post(
        f"/api/v1/integrations/{integration_id}/credentials", json=body, headers=_owner()
    )


def _run(client: TestClient, agent_id: str, token: str, **data: str) -> Any:
    return client.post(
        f"/agents/{agent_id}/runs",
        data={"message": "que tamanho eu visto?", "stream": "false", **data},
        headers=_bearer(token),
    )


def _sees(client: TestClient, token: str) -> int:
    return int(client.get("/agents", headers=_bearer(token)).status_code)


def test_memoria_sessao_e_orcamento_continuam_depois_de_renovar(client: TestClient) -> None:
    from agno.db.schemas.memory import UserMemory

    from app.agents.memory import memory_db

    agent_id = _publish(client, "continuidade")
    first = _create(client, agent_id)
    subject = f"integration:{first['id']}"
    memory_db().upsert_user_memory(
        UserMemory(memory_id=str(uuid4()), user_id=f"{subject}:ana", agent_id=agent_id, memory=FACT)
    )
    ana = {"factory_input": json.dumps({"end_user": "ana"})}
    opened = _run(client, agent_id, first["token"], **ana)
    assert opened.status_code == 200, opened.text
    assert opened.json()["content"] == "lembro do tamanho"
    session_id = opened.json()["session_id"]

    renewed = _renew(client, first["id"], overlap_days=0)
    assert renewed.status_code == 201, renewed.text
    second = renewed.json()
    assert second["id"] == first["id"]
    assert second["token"] != first["token"]

    followup = _run(client, agent_id, second["token"], session_id=session_id, **ana)
    assert followup.status_code == 200, followup.text
    assert followup.json()["session_id"] == session_id
    assert followup.json()["content"] == "lembro do tamanho"
    # o run aberto com a credencial anterior continua legível pela nova
    history = client.get(
        f"/agents/{agent_id}/runs/{opened.json()['run_id']}",
        params={"session_id": session_id},
        headers={**_bearer(second["token"]), "X-Automata-End-User": "ana"},
    )
    assert history.status_code == 200, history.text
    # renovar não cria outro orçamento nem muda o que o owner definiu
    budgets = client.get("/api/v1/caller-budgets", headers=_owner()).json()
    assert [b["label"] for b in budgets if b["subject"] == subject] == ["loja fictícia"]


def test_anterior_vale_na_sobreposicao_e_cai_no_fim(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import integrations

    first = _create(client, _publish(client, "sobreposição"))
    renewed = _renew(client, first["id"])
    assert renewed.status_code == 201, renewed.text
    second = renewed.json()
    assert [c["status"] for c in second["credentials"]] == ["active", "overlap"]
    overlap_end = datetime.fromisoformat(second["credentials"][1]["expires_at"])
    # prazo padrão de 7 dias
    assert timedelta(days=6, hours=23) < overlap_end - datetime.now(UTC) <= timedelta(days=7)
    assert _sees(client, first["token"]) == 200
    assert _sees(client, second["token"]) == 200

    # o JWT anterior ainda não venceu; quem o derruba é o fim da sobreposição
    clock = overlap_end.timestamp() + 1
    monkeypatch.setattr(integrations, "time", lambda: clock)
    assert _sees(client, first["token"]) == 401
    assert _sees(client, second["token"]) == 200
    # outra réplica, que só conhece o banco, decide igual
    client.app.state.revoked_tokens.refresh()  # type: ignore[attr-defined]
    assert _sees(client, first["token"]) == 401


def test_sobreposicao_zero_derruba_a_anterior_na_hora(client: TestClient) -> None:
    first = _create(client, _publish(client, "sem sobreposição"))
    second = _renew(client, first["id"], overlap_days=0).json()
    assert [c["status"] for c in second["credentials"]] == ["active", "revoked"]
    assert _sees(client, first["token"]) == 401
    assert _sees(client, second["token"]) == 200


def test_terceira_credencial_recusada_ate_revogar_uma(client: TestClient) -> None:
    first = _create(client, _publish(client, "terceira"))
    second = _renew(client, first["id"]).json()
    assert _renew(client, first["id"]).status_code == 409
    assert _renew(client, first["id"], overlap_days=0).status_code == 409

    oldest = second["credentials"][1]["id"]
    revoked = client.delete(
        f"/api/v1/integrations/{first['id']}/credentials/{oldest}", headers=_owner()
    )
    assert revoked.status_code == 200, revoked.text
    assert _sees(client, first["token"]) == 401
    assert _sees(client, second["token"]) == 200
    assert _renew(client, first["id"]).status_code == 201


def test_renovacoes_simultaneas_deixam_no_maximo_duas_ativas(client: TestClient) -> None:
    first = _create(client, _publish(client, "corrida"))
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: _renew(client, first["id"]), range(4)))
    assert sorted(r.status_code for r in responses) == [201, 409, 409, 409]


def test_revogar_a_integracao_derruba_todas_e_impede_renovar(client: TestClient) -> None:
    first = _create(client, _publish(client, "revogada"))
    second = _renew(client, first["id"]).json()
    response = client.delete(f"/api/v1/integrations/{first['id']}", headers=_owner())
    assert {c["status"] for c in response.json()["credentials"]} == {"revoked"}
    assert _sees(client, first["token"]) == 401
    assert _sees(client, second["token"]) == 401
    assert _renew(client, first["id"]).status_code == 409


def test_credencial_de_outra_integracao_nao_e_revogada(client: TestClient) -> None:
    agent_id = _publish(client, "alheia")
    mine, other = _create(client, agent_id), _create(client, agent_id)
    response = client.delete(
        f"/api/v1/integrations/{mine['id']}/credentials/{other['credentials'][0]['id']}",
        headers=_owner(),
    )
    assert response.status_code == 404
    assert _sees(client, other["token"]) == 200


def _mcp_run(client: TestClient, agent_id: str, token: str) -> str:
    response = client.post(
        "/mcp",
        headers={**_bearer(token), "Accept": "application/json, text/event-stream"},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "teste", "version": "1"},
            },
        },
    )
    assert response.status_code == 200, response.text
    called = client.post(
        "/mcp",
        headers={
            **_bearer(token),
            "Accept": "application/json, text/event-stream",
            "mcp-session-id": response.headers["mcp-session-id"],
        },
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "run_agent", "arguments": {"agent_id": agent_id, "message": "oi"}},
        },
    )
    assert called.status_code == 200, called.text
    return str(called.text)


def test_mudar_o_acesso_vale_para_o_token_ja_emitido(client: TestClient) -> None:
    from sqlalchemy import text

    from app.db import get_engine

    released, removed = _publish(client, "entra depois"), _publish(client, "sai depois")
    issued = _create(client, removed)
    token = issued["token"]
    assert _run(client, released, token).status_code == 403
    assert '"isError":true' in _mcp_run(client, released, token)

    changed = client.put(
        f"/api/v1/integrations/{issued['id']}",
        json={"name": "loja renomeada", "agent_ids": [released], "eval_ids": [released]},
        headers=_owner(),
    )
    assert changed.status_code == 200, changed.text
    assert _run(client, released, token).status_code == 200
    assert _run(client, removed, token).status_code == 403
    assert [a["id"] for a in client.get("/agents", headers=_bearer(token)).json()] == [released]
    # rota própria e /mcp, que leem os scopes por outros caminhos
    suite = client.get(f"/api/v1/configs/{released}/eval-runs", headers=_bearer(token))
    assert suite.status_code == 200, suite.text
    assert '"isError":true' not in _mcp_run(client, released, token)
    assert '"isError":true' in _mcp_run(client, removed, token)
    # outra réplica chega ao mesmo acesso pelo banco
    client.app.state.revoked_tokens.refresh()  # type: ignore[attr-defined]
    assert _run(client, removed, token).status_code == 403

    with get_engine().connect() as conn:
        detail = conn.scalar(
            text(
                "SELECT detail FROM audit_event WHERE action LIKE 'PUT /api/v1/integrations/%' "
                "ORDER BY created_at DESC LIMIT 1"
            )
        )
    assert detail["before"]["agent_ids"] == [removed]
    assert detail["after"]["agent_ids"] == [released]
    assert token not in json.dumps(detail)


def test_mudar_o_acesso_recusa_config_invalido_e_acesso_vazio(client: TestClient) -> None:
    agent_id = _publish(client, "acesso inválido")
    issued = _create(client, agent_id)
    url = f"/api/v1/integrations/{issued['id']}"
    for body in ({"name": "x"}, {"name": "x", "agent_ids": [str(uuid4())]}):
        assert client.put(url, json=body, headers=_owner()).status_code == 400
    # a própria integração não muda o que pode
    own = client.put(
        url, json={"name": "x", "agent_ids": [agent_id]}, headers=_bearer(issued["token"])
    )
    assert own.status_code == 403
    assert _renew_as(client, issued) == 403


def _renew_as(client: TestClient, issued: dict[str, Any]) -> int:
    response = client.post(
        f"/api/v1/integrations/{issued['id']}/credentials",
        json={},
        headers=_bearer(issued["token"]),
    )
    return int(response.status_code)


def _expire_in(integration_id: str, remaining: timedelta) -> None:
    """Move o vencimento gravado da credencial mais nova, como se o tempo tivesse passado."""
    from app.db import get_engine
    from app.models.integration import IntegrationToken

    with Session(get_engine()) as session, session.begin():
        newest = session.scalar(
            select(IntegrationToken.id)
            .where(IntegrationToken.integration_id == UUID(integration_id))
            .order_by(IntegrationToken.created_at.desc())
            .limit(1)
        )
        session.execute(
            update(IntegrationToken)
            .where(IntegrationToken.id == newest)
            .values(expires_at=datetime.now(UTC) + remaining)
        )


def _notices(integration_id: str) -> list[int]:
    from app.db import get_engine
    from app.integration_expiry import check_expiring_credentials

    with Session(get_engine()) as session:
        sent = check_expiring_credentials(session, datetime.now(UTC))
    return [days for item, days in sent if str(item) == integration_id]


def test_aviso_de_vencimento_sai_uma_vez_por_marco(client: TestClient, receiver: Receiver) -> None:
    agent_id = _publish(client, "aviso")
    issued = _create(client, agent_id, days=60)
    _expire_in(issued["id"], timedelta(days=13, hours=12))
    # sem destino que assine o evento, o marco não é gasto
    assert _notices(issued["id"]) == []
    client.post(
        "/api/v1/alert-destinations",
        json={"name": "operação", "url": receiver.url, "events": ["integration.expiring"]},
        headers=_owner(),
    ).raise_for_status()

    assert _notices(issued["id"]) == [14]
    assert _notices(issued["id"]) == []
    body = json.loads(receiver.requests[-1]["body"])
    assert body["event"] == "integration.expiring"
    assert body["integration_id"] == issued["id"]
    assert body["days_left"] == 14
    assert issued["token"] not in json.dumps(body)

    _expire_in(issued["id"], timedelta(days=6))
    assert _notices(issued["id"]) == [7]
    _expire_in(issued["id"], timedelta(hours=20))
    assert _notices(issued["id"]) == [1]
    assert _notices(issued["id"]) == []


def test_aviso_nao_sai_para_quem_renovou_nem_para_validade_curta(
    client: TestClient, receiver: Receiver
) -> None:
    agent_id = _publish(client, "aviso calado")
    renewed = _create(client, agent_id, days=60)
    _expire_in(renewed["id"], timedelta(days=5))
    second = _renew(client, renewed["id"], expires_in_days=60).json()
    assert _notices(renewed["id"]) == []
    # revogada a substituta, a anterior volta a ser a que importa
    client.delete(
        f"/api/v1/integrations/{renewed['id']}/credentials/{second['credentials'][0]['id']}",
        headers=_owner(),
    ).raise_for_status()
    assert _notices(renewed["id"]) == [7]

    # emitida com 5 dias: o marco de 7 já passou na emissão, o próximo é o de 1
    short = _create(client, agent_id, days=5)
    assert _notices(short["id"]) == []
    _expire_in(short["id"], timedelta(hours=20))
    assert _notices(short["id"]) == [1]

    revoked = _create(client, agent_id, days=60)
    _expire_in(revoked["id"], timedelta(days=3))
    client.delete(f"/api/v1/integrations/{revoked['id']}", headers=_owner()).raise_for_status()
    assert _notices(revoked["id"]) == []


def _spend_as(agent_id: str, integration_id: str, end_user: str | None, cost: float) -> None:
    from app.db import get_engine
    from app.repositories.usage import UsageRepository
    from app.spend_scope import person_key

    with Session(get_engine()) as session:
        UsageRepository(session).record_event(
            agent_config_id=UUID(agent_id),
            user_id=f"integration:{integration_id}",
            model_id="claude-haiku-4-5",
            input_tokens=1,
            output_tokens=1,
            total_tokens=2,
            cost=cost,
            person_key=person_key("integration", integration_id, end_user),
        )
        session.commit()


def test_teto_por_pessoa_vale_em_rest_mcp_e_fila(client: TestClient) -> None:
    """O teto é da pessoa em cada caminho; o /mcp não informa `end_user` e cai no balde único."""
    from app.db import get_engine
    from app.models.run import AgentRun
    from app.person_budget import PERSON_BUDGET_MESSAGE

    agent_id = _publish(client, "teto em todo caminho")
    issued = _create(client, agent_id, person_monthly_usd=1)
    assert issued["person_monthly_usd"] == 1
    token = issued["token"]
    _spend_as(agent_id, issued["id"], "ana", 1)
    ana = {"factory_input": json.dumps({"end_user": "ana"})}
    bruno = {"factory_input": json.dumps({"end_user": "bruno"})}
    assert _run(client, agent_id, token, **ana).json()["content"] == PERSON_BUDGET_MESSAGE
    assert _run(client, agent_id, token, **bruno).json()["content"] != PERSON_BUDGET_MESSAGE

    assert PERSON_BUDGET_MESSAGE not in _mcp_run(client, agent_id, token)
    _spend_as(agent_id, issued["id"], None, 1)
    assert PERSON_BUDGET_MESSAGE in _mcp_run(client, agent_id, token)

    statuses = {}
    for person, form in (("ana", ana), ("bruno", bruno)):
        queued = _run(client, agent_id, token, background="true", **form)
        assert queued.status_code == 202, queued.text
        statuses[person] = queued.json()["run_id"]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        with Session(get_engine()) as session:
            found = dict(
                session.execute(
                    select(AgentRun.run_id, AgentRun.status).where(
                        AgentRun.run_id.in_(statuses.values())
                    )
                )
                .tuples()
                .all()
            )
        if len(found) == 2:
            break
        time.sleep(0.5)
    assert found == {statuses["ana"]: "blocked", statuses["bruno"]: "success"}


def test_put_sem_o_teto_mantem_e_null_remove(client: TestClient) -> None:
    agent_id = _publish(client, "teto no cadastro")
    issued = _create(client, agent_id, person_monthly_usd=2.5)
    path = f"/api/v1/integrations/{issued['id']}"
    body = {"name": "loja fictícia", "agent_ids": [agent_id]}
    kept = client.put(path, json=body, headers=_owner()).json()
    assert kept["person_monthly_usd"] == 2.5
    removed = client.put(path, json={**body, "person_monthly_usd": None}, headers=_owner()).json()
    assert removed["person_monthly_usd"] is None
    # arredondado para centavos viraria zero e barraria todo mundo
    refused = client.put(path, json={**body, "person_monthly_usd": 0.001}, headers=_owner())
    assert refused.status_code == 422
