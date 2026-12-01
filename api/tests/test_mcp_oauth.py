"""Exercita o MCP com um emissor OAuth em loopback e dados descartáveis."""

import json
import time
from collections.abc import Iterator
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import httpx2
import jwt
import pytest
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import ValidationError
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import Settings, get_settings

_BASE = "http://127.0.0.1:8000"
_RESOURCE = f"{_BASE}/mcp"
_METADATA = "/.well-known/oauth-protected-resource/mcp"


class LocalIssuer:
    def __init__(self, url: str, key: rsa.RSAPrivateKey) -> None:
        self.url = url
        self._key = key

    def issue(
        self, *, override: dict[str, Any] | None = None, typ: str = "at+jwt", kid: str = "local"
    ) -> str:
        now = int(time.time())
        return jwt.encode(
            {
                "iss": self.url,
                "aud": _RESOURCE,
                "sub": "local-subject",
                "client_id": "local-client",
                "iat": now,
                "exp": now + 120,
                "jti": uuid4().hex,
                "scope": "mcp:access",
                **(override or {}),
            },
            self._key,
            algorithm="RS256",
            headers={"kid": kid, "typ": typ},
        )


@pytest.fixture(scope="module")
def issuer() -> Iterator[LocalIssuer]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = {
        **jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True),
        "kid": "local",
        "use": "sig",
        "alg": "RS256",
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: object) -> None:
            pass

        def _send(self, status: int, body: dict[str, Any]) -> None:
            encoded = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self) -> None:
            if self.path == "/jwks":
                self._send(HTTPStatus.OK, {"keys": [public_jwk]})
            else:
                self._send(HTTPStatus.NOT_FOUND, {})

        def do_POST(self) -> None:
            form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
            if self.path != "/token" or form != {
                "client_id": ["local-client"],
                "client_secret": ["test-only"],
                "grant_type": ["client_credentials"],
                "resource": [_RESOURCE],
                "scope": ["mcp:access"],
            }:
                self._send(HTTPStatus.BAD_REQUEST, {"error": "invalid_request"})
                return
            self._send(
                HTTPStatus.OK,
                {"access_token": local_issuer.issue(), "token_type": "Bearer", "expires_in": 120},
            )

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        local_issuer = LocalIssuer(f"http://127.0.0.1:{server.server_port}", key)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield local_issuer
        finally:
            server.shutdown()
            thread.join(timeout=3)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _publish(client: TestClient, owner: str, name: str) -> str:
    headers = _bearer(owner)
    config_id = str(
        client.post(
            "/api/v1/configs", json={"name": name, "description": "teste OAuth"}, headers=headers
        )
        .raise_for_status()
        .json()["id"]
    )
    client.put(
        f"/api/v1/configs/{config_id}/draft",
        json={"name": name, "description": "teste OAuth", "payload": {"model_id": "gpt-4o"}},
        headers=headers,
    ).raise_for_status()
    client.post(f"/api/v1/configs/{config_id}/publish", headers=headers).raise_for_status()
    return config_id


@pytest.fixture(scope="module")
def app(issuer: LocalIssuer) -> Iterator[tuple[TestClient, str, str, str]]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with PostgresContainer("pgvector/pgvector:pg17") as pg, pytest.MonkeyPatch.context() as env:
        env.setenv("DATABASE_URL", pg.get_connection_url().replace("psycopg2", "psycopg"))
        env.setenv(
            "JWT_PRIVATE_KEY",
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ).decode(),
        )
        env.setenv(
            "JWT_PUBLIC_KEY",
            key.public_key()
            .public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
            .decode(),
        )
        env.setenv("APP_ENV", "development")
        env.setenv("DEMO_REPLAY", "true")
        env.setenv("OTEL_EXPORT_ENABLED", "false")
        env.setenv("RUN_RATE_LIMIT_PER_MINUTE", "60")
        get_settings.cache_clear()
        try:
            command.upgrade(Config("alembic.ini"), "head")
            from app.auth import issue_token
            from app.main import create_app

            owner = issue_token("owner", ["agent_os:admin"])
            with TestClient(create_app(enable_mcp_server=False)) as api:
                allowed = _publish(api, owner, "Agente liberado")
                denied = _publish(api, owner, "Agente restrito")
            env.setenv("MCP_OAUTH_ISSUER", issuer.url)
            env.setenv("MCP_OAUTH_JWKS_URL", f"{issuer.url}/jwks")
            env.setenv("MCP_OAUTH_BASE_URL", _BASE)
            env.setenv(
                "MCP_OAUTH_CLIENT_SCOPES", json.dumps({"local-client": [f"agents:{allowed}:run"]})
            )
            get_settings.cache_clear()
            with TestClient(create_app()) as client:
                yield client, owner, allowed, denied
        finally:
            get_settings.cache_clear()


def test_mcp_discovery_and_credential_separation(
    app: tuple[TestClient, str, str, str], issuer: LocalIssuer
) -> None:
    client, owner, _, _ = app
    response = client.get("/mcp")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == (
        f'Bearer resource_metadata="{_BASE}{_METADATA}", scope="mcp:access"'
    )
    assert client.get(_METADATA).raise_for_status().json() == {
        "resource": _RESOURCE,
        "authorization_servers": [issuer.url],
        "scopes_supported": ["mcp:access"],
        "bearer_methods_supported": ["header"],
    }
    metadata = client.get(_METADATA, headers={"Origin": "https://client.example"})
    assert metadata.headers["Access-Control-Allow-Origin"] == "*"
    for path in ("/mcp", "/mcp/", "/mcp/server/tools/run_agent"):
        assert client.post(path, headers=_bearer(owner)).status_code == 401
    assert client.get("/api/v1/configs", headers=_bearer(owner)).status_code == 200
    assert client.get("/api/v1/configs", headers=_bearer(issuer.issue())).status_code == 401


@pytest.mark.parametrize(
    "invalid",
    [
        "issuer",
        "audience",
        "additional_audience",
        "expired",
        "too_long",
        "future",
        "float_iat",
        "unknown_client",
        "id_token",
        "unknown_key",
    ],
)
def test_mcp_rejects_unacceptable_access_tokens(
    app: tuple[TestClient, str, str, str], issuer: LocalIssuer, invalid: str
) -> None:
    client, _, _, _ = app
    now = int(time.time())
    claims: dict[str, dict[str, Any]] = {
        "issuer": {"iss": "https://other-issuer.example"},
        "audience": {"aud": "automata"},
        "additional_audience": {"aud": [_RESOURCE, "automata"]},
        "expired": {"iat": now - 100, "exp": now - 1},
        "too_long": {"exp": now + 3600},
        "future": {"iat": now + 60},
        "float_iat": {"iat": now + 0.5},
        "unknown_client": {"client_id": "unknown-client"},
    }
    token = issuer.issue(
        override=claims.get(invalid),
        typ="JWT" if invalid == "id_token" else "at+jwt",
        kid="unknown" if invalid == "unknown_key" else "local",
    )
    response = client.post("/mcp", headers=_bearer(token))
    assert response.status_code == 401
    assert 'error="invalid_token"' in response.headers["WWW-Authenticate"]
    assert token not in response.text


def test_mcp_requires_the_transport_scope(
    app: tuple[TestClient, str, str, str], issuer: LocalIssuer
) -> None:
    client, _, _, _ = app
    response = client.post(
        "/mcp", headers=_bearer(issuer.issue(override={"scope": "mcp:access-other"}))
    )
    assert response.status_code == 403
    assert 'error="insufficient_scope"' in response.headers["WWW-Authenticate"]


def _message(response: httpx2.Response) -> dict[str, Any]:
    response.raise_for_status()
    if response.headers["content-type"].startswith("text/event-stream"):
        event = next(line[6:] for line in response.text.splitlines() if line.startswith("data: "))
        result: dict[str, Any] = json.loads(event)
    else:
        result = response.json()
    return result


def test_oauth_client_can_only_run_locally_granted_agent(
    app: tuple[TestClient, str, str, str], issuer: LocalIssuer
) -> None:
    client, _, allowed, denied = app
    with httpx.Client(trust_env=False) as oauth:
        token = (
            oauth.post(
                f"{issuer.url}/token",
                data={
                    "client_id": "local-client",
                    "client_secret": "test-only",
                    "grant_type": "client_credentials",
                    "resource": _RESOURCE,
                    "scope": "mcp:access",
                },
            )
            .raise_for_status()
            .json()["access_token"]
        )

    headers = {**_bearer(token), "Accept": "application/json, text/event-stream"}
    init = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "local", "version": "1"},
            },
        },
    )
    assert _message(init)["result"]["protocolVersion"] == "2025-06-18"
    headers.update({"Mcp-Session-Id": init.headers["mcp-session-id"]})
    client.post(
        "/mcp", headers=headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"}
    ).raise_for_status()

    def run(agent_id: str, bearer: str, rpc_id: int) -> dict[str, Any]:
        result: dict[str, Any] = _message(
            client.post(
                "/mcp",
                headers={**headers, **_bearer(bearer)},
                json={
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "method": "tools/call",
                    "params": {
                        "name": "run_agent",
                        "arguments": {"agent_id": agent_id, "message": "Teste local"},
                    },
                },
            )
        )["result"]
        return result

    allowed_result = run(allowed, token, 2)
    assert not allowed_result.get("isError", False), allowed_result
    assert "COMPLETED" in json.dumps(allowed_result)

    extra_claims = issuer.issue(
        override={
            "aud": [_RESOURCE],
            "scope": "mcp:access agent_os:admin",
            "scopes": ["agent_os:admin", f"agents:{denied}:run"],
        }
    )
    denied_result = run(denied, extra_claims, 3)
    assert denied_result["isError"]
    assert "insufficient" in json.dumps(denied_result).lower()


def test_oauth_settings_fail_closed() -> None:
    required: dict[str, Any] = {
        "app_env": "production",
        "database_url": "postgresql://localhost/test",
        "jwt_private_key": "test",
        "jwt_public_key": "test",
    }
    with pytest.raises(ValidationError, match="MCP_OAUTH_JWKS_URL"):
        Settings(**required, mcp_oauth_issuer="https://issuer.example")
    provider: dict[str, Any] = {
        "mcp_oauth_issuer": "https://issuer.example",
        "mcp_oauth_jwks_url": "http://127.0.0.1:8001/jwks",
        "mcp_oauth_base_url": "https://api.example",
    }
    with pytest.raises(ValidationError, match="HTTPS"):
        Settings(**required, **provider)
    with pytest.raises(ValidationError, match="escopos de recursos específicos"):
        Settings(
            **required,
            **{**provider, "mcp_oauth_jwks_url": "https://issuer.example/jwks"},
            mcp_oauth_client_scopes={"local-client": ["agent_os:admin"]},
        )
