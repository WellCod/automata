"""Cadastro de servidores MCP: SSRF, cifra dos headers, rotas e permissões (ADR-0010)."""

import os
import socket
from collections.abc import Generator
from typing import Any

import pytest
from alembic.config import Config
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.db import get_engine
from app.mcp.egress import EgressDenied, check_url
from app.models.mcp_server import McpServer
from app.secrets import SecretsKeyMissing, decrypt_json, encrypt_json
from app.settings import get_settings

_KEY = Fernet.generate_key().decode()


_REAL_DNS = socket.getaddrinfo


def _is_db_host(host: str) -> bool:
    import ipaddress

    if host == "localhost":
        return True
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _fake_dns(ip: str) -> Any:
    # a conexão nova do banco (localhost ou IP do container) resolve de verdade
    def resolve(host: str, *args: Any, **kwargs: Any) -> list[Any]:
        if _is_db_host(str(host)):
            return _REAL_DNS(host, *args, **kwargs)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))]

    return resolve


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    monkeypatch.setenv("DATABASE_URL", os.environ.get("DATABASE_URL", "postgresql+psycopg://x"))
    monkeypatch.setenv("JWT_PRIVATE_KEY", os.environ.get("JWT_PRIVATE_KEY", "x"))
    monkeypatch.setenv("JWT_PUBLIC_KEY", os.environ.get("JWT_PUBLIC_KEY", "x"))
    monkeypatch.setenv("MCP_SECRETS_KEY", _KEY)
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "mcp.interno.local")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# --- egress ---


@pytest.mark.parametrize("ip", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "192.168.1.1"])
def test_recusa_host_que_resolve_para_rede_interna(
    env: None, monkeypatch: pytest.MonkeyPatch, ip: str
) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", _fake_dns(ip))
    with pytest.raises(EgressDenied):
        check_url("https://mcp.exemplo.com/mcp")


def test_aceita_host_publico(env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", _fake_dns("93.184.216.34"))
    check_url("https://mcp.exemplo.com/mcp")


def test_http_so_para_host_liberado(env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", _fake_dns("93.184.216.34"))
    with pytest.raises(EgressDenied):
        check_url("http://mcp.exemplo.com/mcp")
    check_url("http://mcp.interno.local:8080/mcp")


def test_esquema_invalido(env: None) -> None:
    with pytest.raises(EgressDenied):
        check_url("file:///etc/passwd")


# --- segredos ---


def test_segredo_ida_e_volta(env: None) -> None:
    token = encrypt_json({"Authorization": "Bearer abc"})
    assert "abc" not in token
    assert decrypt_json(token) == {"Authorization": "Bearer abc"}


def test_sem_chave_recusa(env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MCP_SECRETS_KEY")
    get_settings.cache_clear()
    with pytest.raises(SecretsKeyMissing):
        encrypt_json({"a": "b"})


def test_chave_errada_recusa(env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    token = encrypt_json({"a": "b"})
    monkeypatch.setenv("MCP_SECRETS_KEY", Fernet.generate_key().decode())
    get_settings.cache_clear()
    with pytest.raises(SecretsKeyMissing):
        decrypt_json(token)


# --- rotas com Postgres ---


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
def client(db_url: str, env: None) -> Generator[TestClient]:
    from app.main import create_app

    with TestClient(create_app(auto_provision_dbs=False, enable_auth=False)) as c:
        yield c


_BODY = {
    "name": "CRM",
    "slug": "crm",
    "url": "http://mcp.interno.local:8080/mcp",
    "headers": {"Authorization": "Bearer segredo-do-crm"},
}


def test_crud_nao_devolve_segredo(client: TestClient) -> None:
    created = client.post("/api/v1/mcp-servers", json=_BODY)
    assert created.status_code == 201, created.text
    data = created.json()
    assert data["header_names"] == ["Authorization"]
    assert "segredo-do-crm" not in created.text

    with Session(get_engine()) as session:
        row = session.get(McpServer, data["id"])
        assert row is not None
        assert row.headers_encrypted is not None
        assert "segredo-do-crm" not in row.headers_encrypted
        assert decrypt_json(row.headers_encrypted)["Authorization"] == "Bearer segredo-do-crm"

    # headers ausentes mantêm o segredo; {} apaga
    kept = client.put(f"/api/v1/mcp-servers/{data['id']}", json={**_BODY, "headers": None})
    assert kept.json()["header_names"] == ["Authorization"]
    cleared = client.put(f"/api/v1/mcp-servers/{data['id']}", json={**_BODY, "headers": {}})
    assert cleared.json()["header_names"] == []

    assert client.post("/api/v1/mcp-servers", json=_BODY).status_code == 409
    assert client.delete(f"/api/v1/mcp-servers/{data['id']}").status_code == 204
    assert client.get(f"/api/v1/mcp-servers/{data['id']}").status_code == 404


def test_url_mcp_nao_expoe_credenciais_nem_reusa_headers_em_outra_origem(
    client: TestClient,
) -> None:
    from app.mcp.client import build_mcp_tools

    marker = "segredo-ficticio-url-mcp"
    body = {**_BODY, "slug": "crmprivado", "name": "CRM privado"}
    invalid_url = f"http://fake:{marker}@mcp.interno.local:8080/mcp?token={marker}"
    refused = client.post("/api/v1/mcp-servers", json={**body, "url": invalid_url})
    assert refused.status_code == 422 and marker not in refused.text
    invalid_headers = client.post(
        "/api/v1/mcp-servers", json={**body, "headers": {"nome inválido": marker}}
    )
    assert invalid_headers.status_code == 422 and marker not in invalid_headers.text
    server_id = client.post("/api/v1/mcp-servers", json=body).json()["id"]
    path = f"/api/v1/mcp-servers/{server_id}"
    with Session(get_engine()) as session:
        row = session.get(McpServer, server_id)
        assert row is not None
        row.url = invalid_url
        session.commit()
        with pytest.raises(EgressDenied):
            build_mcp_tools(row)
    response = client.get(path)
    assert response.json()["url"] == body["url"] and marker not in response.text
    assert marker not in client.get("/api/v1/mcp-servers").text

    new_url = "http://mcp.interno.local:8081/mcp"
    assert client.put(path, json={**body, "url": new_url, "headers": None}).status_code == 422
    updated = client.put(path, json={**body, "url": new_url, "headers": {}})
    assert updated.status_code == 200 and updated.json()["header_names"] == []


def test_url_interna_recusada_na_escrita(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", _fake_dns("169.254.169.254"))
    body = {**_BODY, "slug": "meta", "name": "meta", "url": "https://metadata.exemplo.com/"}
    resp = client.post("/api/v1/mcp-servers", json=body)
    assert resp.status_code == 422
    assert "interno" in resp.text


def test_trocar_url_descarta_tools_descobertas(client: TestClient) -> None:
    created = client.post("/api/v1/mcp-servers", json={**_BODY, "slug": "erp", "name": "ERP"})
    server_id = created.json()["id"]
    with Session(get_engine()) as session:
        row = session.get(McpServer, server_id)
        assert row is not None
        row.tools_snapshot = [{"name": "buscar", "description": None, "input_schema": {}}]
        session.commit()

    same = client.put(
        f"/api/v1/mcp-servers/{server_id}", json={**_BODY, "slug": "erp", "name": "ERP"}
    )
    assert same.json()["tools"] is not None
    moved = client.put(
        f"/api/v1/mcp-servers/{server_id}",
        json={**_BODY, "slug": "erp", "name": "ERP", "url": "http://mcp.interno.local:9090/mcp"},
    )
    assert moved.json()["tools"] is None


def test_slug_invalido(client: TestClient) -> None:
    resp = client.post("/api/v1/mcp-servers", json={**_BODY, "slug": "Com Espaco"})
    assert resp.status_code == 422


# --- permissões ---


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


@pytest.mark.parametrize("role", ["viewer", "editor"])
def test_so_owner_cadastra_servidor(
    db_url: str, env: None, monkeypatch: pytest.MonkeyPatch, role: str
) -> None:
    priv, pub = _keys()
    monkeypatch.setenv("JWT_PRIVATE_KEY", priv)
    monkeypatch.setenv("JWT_PUBLIC_KEY", pub)
    get_settings.cache_clear()

    from app.auth import issue_token
    from app.main import create_app
    from app.models.user import UserRole
    from app.schemas.user import ROLE_SCOPES

    headers = {"Authorization": f"Bearer {issue_token(role, ROLE_SCOPES[UserRole(role)])}"}
    admin = {"Authorization": f"Bearer {issue_token('owner', ['agent_os:admin'])}"}
    body = {**_BODY, "slug": f"crm_{role}", "name": f"CRM {role}"}
    with TestClient(
        create_app(auto_provision_dbs=False, enable_auth=True, enable_mcp_server=False)
    ) as client:
        assert client.post("/api/v1/mcp-servers", json=body, headers=headers).status_code == 403
        created = client.post("/api/v1/mcp-servers", json=body, headers=admin)
        assert created.status_code == 201
        response = client.get("/api/v1/mcp-servers", headers=headers)
        assert response.status_code == 200
        assert any(server["id"] == created.json()["id"] for server in response.json())
        history = f"/api/v1/mcp-servers/{created.json()['id']}/tool-review-history"
        assert client.get(history, headers=headers).status_code == 403
        assert client.get(history, headers=admin).raise_for_status().json()["items"] == []
        approvers = history.replace("tool-review-history", "tool-review-approvers")
        assert client.get(approvers, headers=headers).status_code == 403
        assert client.get(approvers, headers=admin).raise_for_status().json() == []


def test_editor_descobre_mas_so_owner_aprova_e_dispensa_confirmacao(
    db_url: str, env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.auth import issue_token
    from app.main import create_app
    from app.models.user import UserRole
    from app.routers import mcp_servers
    from app.schemas.mcp_server import McpToolInfo
    from app.schemas.user import ROLE_SCOPES

    private, public = _keys()
    monkeypatch.setenv("JWT_PRIVATE_KEY", private)
    monkeypatch.setenv("JWT_PUBLIC_KEY", public)
    get_settings.cache_clear()
    owner = {"Authorization": f"Bearer {issue_token('owner', ['agent_os:admin'])}"}
    editor = {"Authorization": f"Bearer {issue_token('editor', ROLE_SCOPES[UserRole.editor])}"}
    name = "consultar_pedido"

    async def catalog(server: McpServer) -> list[McpToolInfo]:
        return [McpToolInfo(name=name)]

    monkeypatch.setattr(mcp_servers, "discover_tools", catalog)
    with TestClient(
        create_app(auto_provision_dbs=False, enable_auth=True, enable_mcp_server=False)
    ) as client:
        server_id = (
            client.post(
                "/api/v1/mcp-servers",
                headers=owner,
                json={**_BODY, "name": "CRM fictício", "slug": "crm_permissoes"},
            )
            .raise_for_status()
            .json()["id"]
        )
        config_id = (
            client.post(
                "/api/v1/configs",
                headers=editor,
                json={"name": "Agente fictício", "description": "Consulta pedidos"},
            )
            .raise_for_status()
            .json()["id"]
        )
        server = f"/api/v1/mcp-servers/{server_id}"
        draft = f"/api/v1/configs/{config_id}/draft"
        discovered = client.post(server + "/discover", headers=editor).raise_for_status().json()
        assert discovered["tools"] == []
        (tool,) = discovered["tool_changes"]
        approval = {"name": name, "revision": tool["revision"]}
        assert (
            client.post(server + "/approve-tool-change", headers=editor, json=approval).status_code
            == 403
        )

        binding = {"server_id": server_id, "tools": [name], "require_confirmation": [name]}
        body = {
            "name": "Agente fictício",
            "description": "Consulta pedidos",
            "payload": {"model_id": "gpt-4o", "mcp_servers": [binding]},
        }
        assert client.put(draft, headers=editor, json=body).status_code == 400
        client.post(
            server + "/approve-tool-change", headers=owner, json=approval
        ).raise_for_status()
        client.put(draft, headers=editor, json=body).raise_for_status()
        binding["require_confirmation"] = []
        assert client.put(draft, headers=editor, json=body).status_code == 403
        client.put(draft, headers=owner, json=body).raise_for_status()
        publish = f"/api/v1/configs/{config_id}/publish"
        assert client.post(publish, headers=editor).status_code == 403
        client.post(publish, headers=owner).raise_for_status()
        client.put(draft, headers=editor, json=body).raise_for_status()


# --- descoberta contra servidor MCP real ---


@pytest.fixture(scope="module")
def mcp_url() -> Generator[str]:
    from tests.mcp_fake_server import running_server

    with running_server() as url:
        yield url


@pytest.fixture
def local_env(env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "127.0.0.1")
    get_settings.cache_clear()


def test_descoberta_lista_tools_e_salva_retrato(
    client: TestClient, mcp_url: str, local_env: None
) -> None:
    from tests.mcp_fake_server import TOKEN

    body = {
        "name": "CRM real",
        "slug": "crmreal",
        "url": mcp_url,
        "headers": {"Authorization": f"Bearer {TOKEN}"},
    }
    server_id = client.post("/api/v1/mcp-servers", json=body).json()["id"]

    resp = client.post(f"/api/v1/mcp-servers/{server_id}/discover")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["tools"] == []
    assert all(tool["approved"] is None for tool in data["tool_changes"])
    for tool in data["tool_changes"]:
        response = client.post(
            f"/api/v1/mcp-servers/{server_id}/approve-tool-change",
            json={"name": tool["name"], "revision": tool["revision"]},
        ).raise_for_status()
    data = response.json()
    assert data["tool_changes"] == []
    history = client.get(f"/api/v1/mcp-servers/{server_id}/tool-review-history").json()["items"]
    assert len(history) == 2 and all(review["before"] is None for review in history)
    names = sorted(t["name"] for t in data["tools"])
    assert names == ["buscar_cliente", "cancelar_assinatura"]
    assert data["tools_discovered_at"] is not None
    buscar = next(t for t in data["tools"] if t["name"] == "buscar_cliente")
    assert "cliente_id" in buscar["input_schema"]["properties"]


def test_descoberta_sem_token_falha_com_502(
    client: TestClient, mcp_url: str, local_env: None
) -> None:
    body = {"name": "CRM sem token", "slug": "crmsemtoken", "url": mcp_url}
    server_id = client.post("/api/v1/mcp-servers", json=body).json()["id"]

    resp = client.post(f"/api/v1/mcp-servers/{server_id}/discover")
    assert resp.status_code == 502
    assert "crmsemtoken" in resp.json()["detail"]


def test_descoberta_servidor_fora_do_ar_falha_com_502(client: TestClient, local_env: None) -> None:
    body = {"name": "Fora do ar", "slug": "foradoar", "url": "http://127.0.0.1:1/mcp"}
    server_id = client.post("/api/v1/mcp-servers", json=body).json()["id"]

    resp = client.post(f"/api/v1/mcp-servers/{server_id}/discover")
    assert resp.status_code == 502
    # a API segue respondendo depois da falha
    assert client.get(f"/api/v1/mcp-servers/{server_id}").status_code == 200


def test_historico_mcp_grava_aprovacoes_sem_duplicar_ou_expor_segredo(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.models.mcp_server import McpToolReviewApproval
    from app.routers import mcp_servers
    from app.schemas.mcp_server import McpToolInfo

    secret = "marcador-de-credencial-ficticia"
    tool = McpToolInfo(
        name="consultar_status", input_schema={"properties": {"limite": {"type": "integer"}}}
    )

    async def discover(server: McpServer) -> list[McpToolInfo]:
        return [tool]

    monkeypatch.setattr(mcp_servers, "discover_tools", discover)
    server_id = (
        client.post(
            "/api/v1/mcp-servers", json={**_BODY, "name": "CRM histórico", "slug": "crm_historico"}
        )
        .raise_for_status()
        .json()["id"]
    )
    server_path = f"/api/v1/mcp-servers/{server_id}"
    history = server_path + "/tool-review-history"
    discover_path = server_path + "/discover"
    approve = server_path + "/approve-tool-change"
    (initial,) = client.post(discover_path).raise_for_status().json()["tool_changes"]
    client.post(
        approve, json={"name": tool.name, "revision": initial["revision"]}
    ).raise_for_status()

    tool = McpToolInfo(
        name=tool.name,
        input_schema={
            "properties": {"limite": {"type": "string"}, "access_token": {"default": secret}}
        },
    )
    (first_change,) = client.post(discover_path).raise_for_status().json()["tool_changes"]
    assert client.post(approve, json={"name": tool.name, "revision": "0" * 64}).status_code == 409
    assert len(client.get(history).raise_for_status().json()["items"]) == 1
    body = {"name": tool.name, "revision": first_change["revision"]}
    assert client.post(approve, json=body).raise_for_status().json()["tool_changes"] == []
    assert client.post(approve, json=body).status_code == 409

    tool = McpToolInfo(name=tool.name, input_schema={"properties": {"formato": {"type": "string"}}})
    (second_change,) = client.post(discover_path).raise_for_status().json()["tool_changes"]
    client.post(
        approve, json={"name": tool.name, "revision": second_change["revision"]}
    ).raise_for_status()

    newest_page = client.get(history, params={"limit": 1}).raise_for_status().json()
    (newest,) = newest_page["items"]
    older_page = (
        client.get(history, params={"limit": 1, "cursor": newest_page["next_cursor"]})
        .raise_for_status()
        .json()
    )
    (older,) = older_page["items"]
    assert older_page["next_cursor"] is not None
    assert newest["approved_at"] >= older["approved_at"]
    assert newest["approved_by"] == older["approved_by"] == "panel"
    assert older["before"] == first_change["approved"]
    assert older["after"] == newest["before"] == first_change["observed"]
    assert newest["after"] == second_change["observed"]
    assert secret not in str(older_page)
    with Session(get_engine()) as session:
        from uuid import UUID

        stored = session.get(McpToolReviewApproval, UUID(older["id"]))
        assert stored is not None
        assert secret not in str(stored.approved_contract)


def test_historico_mcp_filtra_aprovador_antes_de_paginar(client: TestClient) -> None:
    from datetime import UTC, datetime, timedelta
    from uuid import UUID

    from app.models.mcp_server import McpToolReviewApproval
    from app.models.user import UserRole
    from app.repositories.user import UserRepository

    def create_server(name: str, slug: str) -> str:
        return str(
            client.post("/api/v1/mcp-servers", json={**_BODY, "name": name, "slug": slug})
            .raise_for_status()
            .json()["id"]
        )

    server_id = create_server("CRM filtro", "crm_filtro")
    other = create_server("CRM isolado", "crm_isolado")
    with Session(get_engine()) as session:
        users = UserRepository(session)
        ana = users.create("filtro.ana@example.com", "hash-ficticio", UserRole.owner)
        bruno = users.create("filtro.bruno@example.com", "hash-ficticio", UserRole.owner)
        ana_id, bruno_id = str(ana.id), str(bruno.id)
        now = datetime.now(UTC)
        for index, (target, author) in enumerate(
            [(server_id, ana_id), (server_id, bruno_id), (server_id, ana_id), (other, bruno_id)]
        ):
            contract = {"name": f"ferramenta_{index}", "input_schema": {}}
            session.add(
                McpToolReviewApproval(
                    server_id=UUID(target),
                    approved_by=author,
                    approved_at=now + timedelta(seconds=index),
                    previous_contract=contract,
                    approved_contract=contract,
                )
            )
        session.commit()

    base = f"/api/v1/mcp-servers/{server_id}"
    options = client.get(base + "/tool-review-approvers").raise_for_status().json()
    assert options == [
        {"id": ana_id, "email": "filtro.ana@example.com"},
        {"id": bruno_id, "email": "filtro.bruno@example.com"},
    ]
    other_options = (
        client.get(f"/api/v1/mcp-servers/{other}/tool-review-approvers").raise_for_status().json()
    )
    assert other_options == [{"id": bruno_id, "email": "filtro.bruno@example.com"}]

    history = base + "/tool-review-history"
    ana_page = (
        client.get(history, params={"approver": ana_id, "limit": 1}).raise_for_status().json()
    )
    assert ana_page["items"][0]["after"]["name"] == "ferramenta_2"
    assert ana_page["items"][0]["approved_by"] == ana_id
    cursor = ana_page["next_cursor"]
    assert cursor is not None
    rest = (
        client.get(history, params={"approver": ana_id, "limit": 1, "cursor": cursor})
        .raise_for_status()
        .json()
    )
    assert [item["after"]["name"] for item in rest["items"]] == ["ferramenta_0"]
    assert rest["next_cursor"] is None
    bruno_page = client.get(history, params={"approver": bruno_id}).raise_for_status().json()
    assert [item["after"]["name"] for item in bruno_page["items"]] == ["ferramenta_1"]
    assert bruno_page["next_cursor"] is None
    wrong_cursor = (
        client.get(history, params={"approver": bruno_id, "cursor": cursor})
        .raise_for_status()
        .json()
    )
    assert wrong_cursor == {"items": [], "next_cursor": None}
