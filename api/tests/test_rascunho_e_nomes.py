"""Salvar rascunho sem apagar o de outra pessoa e limite de nome nos cadastros."""

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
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


def _save(client: TestClient, config_path: str, persona: str, **base: Any) -> Any:
    return client.put(
        f"{config_path}/draft",
        json={
            "name": "Agente",
            "description": "Teste",
            "payload": {"model_id": "claude-haiku-4-5", "instructions": {"persona": persona}},
            **base,
        },
    )


def test_quem_abriu_antes_nao_sobrescreve_o_rascunho_salvo_depois(
    client: TestClient, config_path: str
) -> None:
    opened = _save(client, config_path, "inicial").raise_for_status().json()["id"]

    first = _save(client, config_path, "da Ana", base_version_id=opened)
    assert first.status_code == 201, first.text
    late = _save(client, config_path, "do Bruno", base_version_id=opened)

    assert late.status_code == 409
    assert "salvo por outra pessoa" in late.json()["detail"]
    detail = client.get(config_path).json()
    assert detail["payload"]["instructions"]["persona"] == "da Ana"
    # quem salvou continua, com a versão que a API devolveu
    again = _save(client, config_path, "da Ana, revisado", base_version_id=first.json()["id"])
    assert again.status_code == 201


def test_primeiro_rascunho_criado_por_outra_pessoa_tambem_e_conflito(
    client: TestClient, config_path: str
) -> None:
    assert _save(client, config_path, "da Ana", base_version_id=None).status_code == 201
    assert _save(client, config_path, "do Bruno", base_version_id=None).status_code == 409


def test_cliente_que_nao_informa_a_versao_salva_como_antes(
    client: TestClient, config_path: str
) -> None:
    assert _save(client, config_path, "um").status_code == 201
    assert _save(client, config_path, "dois").status_code == 201


def test_publicar_ou_voltar_versao_nao_vira_conflito(client: TestClient, config_path: str) -> None:
    """Publicar copia o rascunho e voltar move o ponteiro: ninguém editou nada no meio."""
    _save(client, config_path, "primeira")
    published = client.post(f"{config_path}/publish").raise_for_status().json()["id"]
    opened = _save(client, config_path, "segunda").raise_for_status().json()["id"]
    client.post(f"{config_path}/publish").raise_for_status()
    after_publish = _save(client, config_path, "segunda, revisada", base_version_id=opened)
    assert after_publish.status_code == 201, after_publish.text

    client.post(f"{config_path}/publish").raise_for_status()
    client.post(f"{config_path}/rollback", json={"version_id": published}).raise_for_status()
    # editor aberto depois do rollback: mostra a vigente, que não é a versão mais nova
    after_rollback = _save(client, config_path, "terceira", base_version_id=published)
    assert after_rollback.status_code == 201, after_rollback.text


def test_versao_de_outro_config_e_recusada(client: TestClient, config_path: str) -> None:
    other = client.post("/api/v1/configs", json={"name": "Outro", "description": "Teste"}).json()
    foreign = _save(client, f"/api/v1/configs/{other['id']}", "outro").json()["id"]
    assert _save(client, config_path, "x", base_version_id=foreign).status_code == 400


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


def test_salvamentos_simultaneos_deixam_passar_so_um(client: TestClient, config_path: str) -> None:
    opened = _save(client, config_path, "inicial").raise_for_status().json()["id"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(
            pool.map(
                lambda number: (
                    _save(
                        client, config_path, f"pessoa {number}", base_version_id=opened
                    ).status_code
                ),
                range(4),
            )
        )
    assert sorted(statuses) == [201, 409, 409, 409]
