"""Tokens de integração: acesso só aos recursos liberados e revogação imediata (ADR-0009)."""

import os
from collections.abc import Generator

import pytest
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings


def _keys() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()
    pub = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return priv, pub


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    priv, pub = _keys()
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        env = {
            "DATABASE_URL": url,
            "JWT_PRIVATE_KEY": priv,
            "JWT_PUBLIC_KEY": pub,
            "DEMO_REPLAY": "true",
            "PUBLIC_BASE_URL": "https://api.exemplo.com",
        }
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        from app.main import create_app

        with TestClient(
            create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=False)
        ) as c:
            yield c
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _owner() -> dict[str, str]:
    from app.auth import issue_token

    return _bearer(issue_token("owner", ["agent_os:admin"]))


def _publish(client: TestClient, name: str) -> str:
    h = _owner()
    agent_id = client.post(
        "/api/v1/configs", json={"name": name, "description": f"Use para {name}"}, headers=h
    ).json()["id"]
    client.put(
        f"/api/v1/configs/{agent_id}/draft",
        json={"name": name, "description": f"Use para {name}", "payload": {"model_id": "gpt-4o"}},
        headers=h,
    ).raise_for_status()
    client.post(f"/api/v1/configs/{agent_id}/publish", headers=h).raise_for_status()
    return str(agent_id)


def test_token_ve_e_executa_so_o_liberado_e_revogacao_vale_na_hora(client: TestClient) -> None:
    liberado = _publish(client, "liberado")
    outro = _publish(client, "outro")

    resp = client.post(
        "/api/v1/integrations",
        json={"name": "crm externo", "agent_ids": [liberado], "expires_in_days": 7},
        headers=_owner(),
    )
    assert resp.status_code == 201, resp.text
    issued = resp.json()
    assert issued["mcp_url"] == "https://api.exemplo.com/mcp"
    h = _bearer(issued["token"])

    visiveis = [a["id"] for a in client.get("/agents", headers=h).json()]
    assert visiveis == [liberado]
    run = client.post(
        f"/agents/{liberado}/runs", data={"message": "oi", "stream": "false"}, headers=h
    )
    assert run.status_code == 200, run.text
    negado = client.post(
        f"/agents/{outro}/runs", data={"message": "oi", "stream": "false"}, headers=h
    )
    assert negado.status_code == 403
    # token de integração não mexe em config
    assert client.get("/api/v1/configs", headers=h).status_code == 403

    listed = client.get("/api/v1/integrations", headers=_owner()).json()
    assert "token" not in listed[0]

    client.delete(f"/api/v1/integrations/{issued['id']}", headers=_owner()).raise_for_status()
    assert client.get("/agents", headers=h).status_code == 401


def test_so_owner_emite_token(client: TestClient) -> None:
    from app.auth import issue_token
    from app.models.user import UserRole
    from app.schemas.user import ROLE_SCOPES

    agente = _publish(client, "para-editor")
    for role in (UserRole.editor, UserRole.viewer):
        h = _bearer(issue_token(role.value, ROLE_SCOPES[role]))
        resp = client.post(
            "/api/v1/integrations", json={"name": "x", "agent_ids": [agente]}, headers=h
        )
        assert resp.status_code == 403


def test_recusa_recurso_invalido(client: TestClient) -> None:
    import uuid

    h = _owner()
    nao_publicado = client.post(
        "/api/v1/configs", json={"name": "rascunho", "description": "x"}, headers=h
    ).json()["id"]
    for body in (
        {"name": "x"},
        {"name": "x", "agent_ids": [str(uuid.uuid4())]},
        {"name": "x", "agent_ids": [nao_publicado]},
        {"name": "x", "team_ids": [_publish(client, "agente-nao-e-time")]},
    ):
        assert client.post("/api/v1/integrations", json=body, headers=h).status_code == 400
    assert (
        client.post(
            "/api/v1/integrations",
            json={"name": "x", "agent_ids": [nao_publicado], "expires_in_days": 365},
            headers=h,
        ).status_code
        == 422
    )


def test_revogacao_bloqueia_na_queda_e_reavalia_quando_o_banco_volta(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import integrations

    chamadas = 0
    agora = 0.0
    banco_disponivel = False

    def load_revoked() -> set[str]:
        nonlocal chamadas
        chamadas += 1
        if not banco_disponivel:
            raise RuntimeError("banco fictício indisponível")
        return {"sessao-revogada"}

    monkeypatch.setattr(integrations, "_load_revoked", load_revoked)
    monkeypatch.setattr(integrations, "_load_cutoffs", dict)
    monkeypatch.setattr(integrations, "_load_users", set)
    monkeypatch.setattr(integrations, "_load_integration_access", integrations.IntegrationAccess)
    monkeypatch.setattr(integrations, "monotonic", lambda: agora)
    monkeypatch.setattr(integrations, "decode_token", lambda token: {"jti": token, "sub": "owner"})

    app = FastAPI()
    revoked = integrations.RevokedTokens(ttl_seconds=30)
    app.add_middleware(integrations.RevocationMiddleware, revoked=revoked)

    @app.get("/protegido")
    def protegido() -> dict[str, bool]:
        return {"ok": True}

    test_client = TestClient(app)
    revogada = {"Authorization": "Bearer sessao-revogada"}
    ativa = {"Authorization": "Bearer sessao-ativa"}

    assert test_client.get("/protegido", headers=revogada).status_code == 503
    assert test_client.get("/protegido", headers=ativa).status_code == 503
    assert chamadas == 1

    agora = 31.0
    banco_disponivel = True
    assert test_client.get("/protegido", headers=revogada).status_code == 401
    assert test_client.get("/protegido", headers=ativa).status_code == 200

    agora = 62.0
    banco_disponivel = False
    assert test_client.get("/protegido", headers=revogada).status_code == 401
    assert test_client.get("/protegido", headers=ativa).status_code == 503
    assert chamadas == 3


def test_token_com_suite_roda_e_le_so_a_liberada(client: TestClient) -> None:
    liberado = _publish(client, "suite liberada")
    outro = _publish(client, "suite de outro")
    for agent_id in (liberado, outro):
        client.post(
            f"/api/v1/configs/{agent_id}/eval-cases",
            json={
                "name": "responde",
                "input": "oi",
                "checks": [{"type": "text", "kind": "not_empty"}],
            },
            headers=_owner(),
        ).raise_for_status()

    resp = client.post(
        "/api/v1/integrations",
        json={"name": "ci do crm", "eval_ids": [liberado]},
        headers=_owner(),
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["eval_ids"] == [liberado]
    h = _bearer(resp.json()["token"])

    started = client.post(
        f"/api/v1/configs/{liberado}/eval-runs", json={"target": "current"}, headers=h
    )
    assert started.status_code == 202, started.text
    run = started.json()
    assert run["trigger"] == "integration"
    assert run["started_by"] == f"integration:{resp.json()['id']}"
    detail = client.get(f"/api/v1/configs/{liberado}/eval-runs/{run['id']}", headers=h).json()
    assert detail["verdict"] == "passed", detail

    # outro agente, edição de casos, gate e config: fora do token
    base = f"/api/v1/configs/{outro}"
    assert client.post(f"{base}/eval-runs", json={}, headers=h).status_code == 403
    assert client.get(f"{base}/eval-runs", headers=h).status_code == 403
    mine = f"/api/v1/configs/{liberado}"
    assert client.get(f"{mine}/eval-cases", headers=h).status_code == 403
    assert client.get(f"{mine}/eval-settings", headers=h).status_code == 403
    assert client.get(f"/agents/{liberado}", headers=h).status_code == 403


def test_suite_de_workflow_ou_inexistente_nao_entra_no_token(client: TestClient) -> None:
    import uuid

    resp = client.post(
        "/api/v1/integrations",
        json={"name": "x", "eval_ids": [str(uuid.uuid4())]},
        headers=_owner(),
    )
    assert resp.status_code == 400


def test_sugestao_de_caso_so_para_quem_teve_a_conversa_ou_admin(client: TestClient) -> None:
    from app.auth import issue_token
    from app.models.user import UserRole
    from app.schemas.user import ROLE_SCOPES

    agent_id = _publish(client, "conversa de alguem")
    editor = ROLE_SCOPES[UserRole.editor]
    alice = _bearer(issue_token("editor-alice", editor))
    bob = _bearer(issue_token("editor-bob", editor))
    viewer = _bearer(issue_token("viewer", ROLE_SCOPES[UserRole.viewer]))
    resp = client.post(
        f"/agents/{agent_id}/runs", data={"message": "oi", "stream": "false"}, headers=alice
    )
    assert resp.status_code == 200, resp.text
    url = f"/api/v1/configs/{agent_id}/eval-cases/suggestion"
    params = {"run_id": resp.json()["run_id"]}

    assert client.get(url, params=params, headers=alice).status_code == 200
    assert client.get(url, params=params, headers=_owner()).status_code == 200
    assert client.get(url, params=params, headers=bob).status_code == 403
    # viewer não escreve caso, então nem pede sugestão
    assert client.get(url, params=params, headers=viewer).status_code == 403


def test_sessao_de_integracao_isola_titulares_do_mesmo_token(client: TestClient) -> None:
    import json

    from agno.session import AgentSession

    from app.db import get_db

    agent_id = _publish(client, "sessões por titular")
    issued = client.post(
        "/api/v1/integrations",
        json={"name": "integração fictícia", "agent_ids": [agent_id]},
        headers=_owner(),
    )
    issued.raise_for_status()
    headers = _bearer(issued.json()["token"])
    path = f"/agents/{agent_id}/runs"

    initial = client.post(
        path,
        headers=headers,
        data={
            "message": "mensagem fictícia da Ana",
            "stream": "false",
            "factory_input": json.dumps({"end_user": "ana-ficticia"}),
        },
    )
    assert initial.is_success, initial.text
    session_id = initial.json()["session_id"]
    run_id = initial.json()["run_id"]

    for end_user in ("bruno-ficticio", None):
        other = client.post(
            path,
            headers=headers,
            data={
                "message": "mensagem de outra identidade",
                "stream": "false",
                "session_id": session_id,
                "factory_input": json.dumps({"end_user": end_user}),
            },
        )
        assert other.status_code == 403
        session_headers = headers
        if end_user is not None:
            session_headers = {**headers, "X-Automata-End-User": end_user}
        refused_cancel = client.post(
            f"{path}/{run_id}/cancel", params={"session_id": session_id}, headers=session_headers
        )
        assert refused_cancel.status_code == 404
        refused_history = client.get(
            f"{path}/{run_id}", params={"session_id": session_id}, headers=session_headers
        )
        assert refused_history.status_code == 404

    permitted_history = client.get(
        f"{path}/{run_id}",
        params={"session_id": session_id},
        headers={**headers, "X-Automata-End-User": "ana-ficticia"},
    )
    assert permitted_history.is_success, permitted_history.text
    assert permitted_history.json()["run_id"] == run_id

    followup = client.post(
        path,
        headers=headers,
        data={
            "message": "segunda mensagem fictícia da Ana",
            "stream": "false",
            "session_id": session_id,
            "factory_input": json.dumps({"end_user": "ana-ficticia"}),
        },
    )
    assert followup.is_success, followup.text
    assert followup.json()["session_id"] == session_id

    separate = client.post(
        path,
        headers=headers,
        data={
            "message": "mensagem fictícia do Bruno",
            "stream": "false",
            "factory_input": json.dumps({"end_user": "bruno-ficticio"}),
        },
    )
    assert separate.is_success, separate.text
    other_id = separate.json()["session_id"]
    assert other_id != session_id

    db = get_db()
    first_history = db.get_session(session_id)
    second_history = db.get_session(other_id)
    assert isinstance(first_history, AgentSession)
    assert isinstance(second_history, AgentSession)
    assert {run.run_id for run in first_history.runs or []} == {run_id, followup.json()["run_id"]}
    assert {run.run_id for run in second_history.runs or []} == {separate.json()["run_id"]}

    queued_ids = []
    for end_user, own_session in (("ana-ficticia", session_id), ("bruno-ficticio", other_id)):
        accepted = client.post(
            path,
            headers={**headers, "Idempotency-Key": "chave-ficticia-compartilhada"},
            data={
                "message": "mensagem fictícia em fila",
                "stream": "false",
                "background": "true",
                "session_id": own_session,
                "factory_input": json.dumps({"end_user": end_user}),
            },
        )
        assert accepted.status_code == 202, accepted.text
        assert accepted.json()["session_id"] == own_session
        queued_ids.append(accepted.json()["run_id"])
    assert len(set(queued_ids)) == 2
