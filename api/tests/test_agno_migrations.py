"""Migração das tabelas do Agno no entrypoint: instalação, atualização e repetição."""

import os
import subprocess
from collections.abc import Generator
from pathlib import Path

import pytest
from agno.db.postgres import PostgresDb
from agno.session.agent import AgentSession
from testcontainers.postgres import PostgresContainer

from app import agno_migrations
from app.settings import get_settings


@pytest.fixture(scope="module")
def db_url() -> Generator[str]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        previous = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = url
        os.environ.setdefault("JWT_PRIVATE_KEY", "x")
        os.environ.setdefault("JWT_PUBLIC_KEY", "x")
        get_settings.cache_clear()
        yield url
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()


def test_banco_novo_migra_e_segunda_rodada_nao_muda_nada(db_url: str) -> None:
    agno_migrations.migrate()
    db = PostgresDb(db_url=db_url)
    session = AgentSession(session_id="s1", agent_id="a1", user_id="u1", created_at=1)
    db.upsert_session(session)

    agno_migrations.migrate()

    stored = db.get_session(session_id="s1", user_id="u1")
    assert stored is not None and stored.session_id == "s1"


def test_upgrade_preserva_sessoes_e_compactacoes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    legacy_python = os.getenv("AGNO_LEGACY_PYTHON")
    if not legacy_python:
        pytest.skip("Configure AGNO_LEGACY_PYTHON com o interpretador do Agno 3.2.1")

    from app.data_subjects import build_export
    from app.db import get_db
    from app.migrate import main as migrate
    from tests.agno_migration_fixture import CONVERSATIONS, compaction_columns, make_agent, snapshot

    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        db_url = pg.get_connection_url().replace("psycopg2", "psycopg")
        monkeypatch.setenv("DATABASE_URL", db_url)
        monkeypatch.setenv("AGNO_TELEMETRY", "false")
        get_settings.cache_clear()
        before_path = tmp_path / "antes.json"
        seeded = subprocess.run(
            [legacy_python, "-m", "tests.agno_migration_fixture", str(before_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        assert seeded.returncode == 0, seeded.stderr
        db = get_db()
        assert "owner_id" not in compaction_columns(db)

        before = before_path.read_text(encoding="utf-8")
        for _ in range(2):
            migrate()
            assert "owner_id" in compaction_columns(db)
            assert snapshot(db) == before

        for session_id, user_id, summary in CONVERSATIONS:
            stored = db.get_session(session_id=session_id, user_id=user_id)
            assert (
                stored is not None and stored.session_id == session_id and stored.user_id == user_id
            )
            records = db.get_compactions_for_session(session_id)
            assert records and all(
                row["summary"] == summary and row["owner_id"] is None for row in records
            )
            exported = build_export(user_id)["agno"]
            assert {row["session_id"] for row in exported["sessions"]} == {session_id}
            assert {row["summary"] for row in exported["compactions"]} == {summary}

            followup = make_agent(db, summary).run(
                "Mais uma mensagem fictícia", session_id=session_id, user_id=user_id
            )
            assert str(followup.content).startswith("viu-resumo"), session_id
