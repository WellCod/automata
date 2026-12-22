"""Salvar rascunho sem apagar o de outra pessoa e limite de nome nos cadastros."""

from collections.abc import Generator
from typing import Any

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        patch = pytest.MonkeyPatch()
        patch.setenv("DATABASE_URL", pg.get_connection_url().replace("psycopg2", "psycopg"))
        patch.setenv("JWT_PRIVATE_KEY", "x")
        patch.setenv("JWT_PUBLIC_KEY", "x")
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        from app.main import create_app

        with TestClient(
            create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False),
            raise_server_exceptions=False,
        ) as test_client:
            yield test_client
        patch.undo()
        get_settings.cache_clear()


@pytest.fixture
def config_path(client: TestClient) -> str:
    created = client.post("/api/v1/configs", json={"name": "Agente", "description": "Teste"})
    return f"/api/v1/configs/{created.raise_for_status().json()['id']}"


LONG_NAME = "n" * 256
_MCP = {"slug": "crm", "url": "https://1.1.1.1/mcp"}
_BASE = {"slug": "faq", "embedder": "openai"}


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/v1/configs", {"description": "Teste"}),
        ("/api/v1/mcp-servers", _MCP),
        ("/api/v1/knowledge-bases", _BASE),
        ("/api/v1/integrations", {}),
        ("/api/v1/alert-destinations", {}),
    ],
)
def test_nome_longo_demais_e_recusado_com_o_limite(
    client: TestClient, path: str, body: dict[str, Any]
) -> None:
    response = client.post(path, json={"name": LONG_NAME, **body})
    assert response.status_code == 422, response.text
    assert "no máximo 255 caracteres" in response.text


def test_nome_longo_demais_no_rascunho(client: TestClient, config_path: str) -> None:
    response = client.put(
        f"{config_path}/draft",
        json={
            "name": LONG_NAME,
            "description": "Teste",
            "payload": {"model_id": "claude-haiku-4-5"},
        },
    )
    assert response.status_code == 422, response.text
    assert "no máximo 255 caracteres" in response.text
    accepted = client.post("/api/v1/configs", json={"name": "n" * 255, "description": "Teste"})
    assert accepted.status_code == 201
