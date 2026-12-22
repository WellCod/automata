"""A 0079 separa a integração da credencial sem trocar os ids, na ida e na volta (ADR-0052)."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings

ACTIVE = "00000000-0000-0000-0000-000000000001"
REVOKED = "00000000-0000-0000-0000-000000000002"
REDUCED = "00000000-0000-0000-0000-000000000003"
AGENT_SCOPES = ["agents:a1:read", "agents:a1:run"]


def _insert_token(conn: Connection, token_id: str, *, revoked: bool = False) -> None:
    conn.execute(
        text(
            "INSERT INTO integration_token (id, name, jti, agent_ids, team_ids, eval_ids, scopes, "
            "created_by, expires_at, revoked_at, signing_kid) VALUES (:id, :name, :jti, "
            "CAST(:agents AS jsonb), '[]', '[]', CAST(:scopes AS jsonb), 'owner', :expires, "
            ":revoked, 'kid')"
        ),
        {
            "id": token_id,
            "name": f"sistema {token_id[-1]}",
            "jti": f"jti-{token_id[-1]}",
            "agents": json.dumps(["a1"]),
            "scopes": json.dumps(AGENT_SCOPES),
            "expires": datetime.now(UTC) + timedelta(days=30),
            "revoked": datetime.now(UTC) if revoked else None,
        },
    )


def _rows(conn: Connection, query: str) -> dict[str, Any]:
    return {row.jti: row for row in conn.execute(text(query))}


def test_ida_e_volta_preservam_ids_e_revogacao(monkeypatch: pytest.MonkeyPatch) -> None:
    config = Config("alembic.ini")
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        monkeypatch.setenv("DATABASE_URL", url)
        get_settings.cache_clear()
        engine = create_engine(url)
        try:
            command.upgrade(config, "0076")
            with engine.begin() as conn:
                _insert_token(conn, ACTIVE)
                _insert_token(conn, REVOKED, revoked=True)
                _insert_token(conn, REDUCED)

            command.upgrade(config, "0079")
            with engine.begin() as conn:
                integrations = conn.execute(
                    text(
                        "SELECT id::text, name, agent_ids, scopes, revoked_at FROM integration "
                        "ORDER BY id"
                    )
                ).all()
                assert [row.id for row in integrations] == [ACTIVE, REVOKED, REDUCED]
                assert integrations[0][1:4] == ("sistema 1", ["a1"], AGENT_SCOPES)
                assert [row.revoked_at is not None for row in integrations] == [False, True, False]
                credentials = _rows(
                    conn, "SELECT jti, integration_id::text, revoked_at FROM integration_token"
                )
                assert credentials["jti-1"].integration_id == ACTIVE
                assert credentials["jti-2"].revoked_at is not None
                # renovada depois da ida: a anterior em sobreposição e a nova
                conn.execute(
                    text(
                        "UPDATE integration_token SET overlap_ends_at = now() + interval '7 days' "
                        "WHERE jti = 'jti-1'"
                    )
                )
                conn.execute(
                    text(
                        "INSERT INTO integration_token (id, integration_id, jti, scopes, "
                        "created_by, expires_at) VALUES (gen_random_uuid(), :id, 'jti-nova', "
                        "CAST(:scopes AS jsonb), 'owner', now() + interval '30 days')"
                    ),
                    {"id": ACTIVE, "scopes": json.dumps(AGENT_SCOPES)},
                )
                # acesso retirado depois da emissão: o JWT antigo ainda traz o scope
                conn.execute(
                    text("UPDATE integration SET scopes = '[\"agents:a2:run\"]' WHERE id = :id"),
                    {"id": REDUCED},
                )

            command.downgrade(config, "0076")
            with engine.begin() as conn:
                tokens = _rows(
                    conn, "SELECT id::text, name, jti, agent_ids, revoked_at FROM integration_token"
                )
                assert set(tokens) == {"jti-1", "jti-2", "jti-3", "jti-nova"}
                # a credencial em uso volta a ser o token com a identidade da integração
                assert tokens["jti-nova"].id == ACTIVE
                assert tokens["jti-nova"].name == "sistema 1"
                assert tokens["jti-nova"].agent_ids == ["a1"]
                assert tokens["jti-nova"].revoked_at is None
                assert tokens["jti-2"].id == REVOKED
                assert tokens["jti-3"].id == REDUCED
                assert all(tokens[jti].revoked_at for jti in ("jti-1", "jti-2", "jti-3"))

            command.upgrade(config, "head")
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT count(*) FROM integration")) == 4
        finally:
            engine.dispose()
            get_settings.cache_clear()
