"""Grava e reabre sessões compactadas reais com um modelo simulado."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path
from typing import Any

from agno.agent import Agent
from agno.compaction.compaction import Compaction
from agno.db.postgres import PostgresDb
from sqlalchemy import MetaData, Table, inspect, select

from app.db import get_db
from app.migrate import main as migrate
from tests.fake_models import SummarizingModel

CONVERSATIONS = (
    ("sessao-ana", "titular-ana", "RESUMO: pedido fictício 101."),
    ("sessao-bruno", "titular-bruno", "RESUMO: pedido fictício 202."),
)
TURNS = 6


def make_agent(db: PostgresDb, summary: str) -> Agent:
    return Agent(
        id="agente-ficticio",
        db=db,
        model=SummarizingModel(id="claude-haiku-4-5", summary=summary),
        compaction=Compaction(compact_at_tokens=4_000, uncompacted_runs=1),
        add_history_to_context=True,
        num_history_runs=5,
        telemetry=False,
    )


def compaction_columns(db: PostgresDb) -> set[str]:
    return {
        column["name"]
        for column in inspect(db.db_engine).get_columns(db.compactions_table_name, schema="ai")
    }


def snapshot(db: PostgresDb, *, ignore_compaction_owner: bool = False) -> str:
    """Lê os registros completos, normalizando a coluna nova apenas no upgrade."""
    records: dict[str, list[dict[str, Any]]] = {}
    with db.db_engine.connect() as conn:
        for name, key in (
            (db.session_table_name, "session_id"),
            (db.runs_table_name, "run_id"),
            (db.compactions_table_name, "compaction_id"),
        ):
            table = Table(name, MetaData(), schema="ai", autoload_with=conn)
            rows = [
                dict(row) for row in conn.execute(select(table).order_by(table.c[key])).mappings()
            ]
            if ignore_compaction_owner and name == db.compactions_table_name:
                for row in rows:
                    row.pop("owner_id", None)
            records[name] = rows
    return json.dumps(records, default=str, sort_keys=True)


def seed_conversations(db: PostgresDb) -> None:
    for session_id, user_id, summary in CONVERSATIONS:
        agent = make_agent(db, summary)
        for turn in range(TURNS):
            result = agent.run(f"Mensagem fictícia {turn}", session_id=session_id, user_id=user_id)
        assert str(result.content).startswith("viu-resumo"), session_id
        records = db.get_compactions_for_session(session_id)
        assert records and all(record["summary"] == summary for record in records)
        assert all(record["first_kept_message_id"] for record in records)
    records = json.loads(snapshot(db))
    assert len(records[db.session_table_name]) == len(CONVERSATIONS)
    assert len(records[db.runs_table_name]) == TURNS * len(CONVERSATIONS)


def resume_conversations(db: PostgresDb, before: str) -> None:
    assert snapshot(db) == before
    for session_id, user_id, summary in CONVERSATIONS:
        stored = db.get_session(session_id=session_id, user_id=user_id)
        assert stored is not None and stored.session_id == session_id and stored.user_id == user_id
        records = db.get_compactions_for_session(session_id)
        assert records and all(record["summary"] == summary for record in records)

        result = make_agent(db, summary).run(
            "Continuação fictícia na versão anterior", session_id=session_id, user_id=user_id
        )
        assert str(result.content).startswith("viu-resumo"), session_id
        updated = db.get_compactions_for_session(session_id)
        assert all(record in updated for record in records)

    runs = json.loads(snapshot(db))[db.runs_table_name]
    previous_runs = json.loads(before)[db.runs_table_name]
    runs_by_id = {run["run_id"]: run for run in runs}
    assert len(runs) == len(previous_runs) + len(CONVERSATIONS)
    assert all(runs_by_id[run["run_id"]] == run for run in previous_runs)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("seed", "resume"))
    parser.add_argument("snapshot_path", type=Path)
    args = parser.parse_args()

    assert version("agno") == "3.2.1"
    migrate()
    db = get_db()
    try:
        if args.action == "seed":
            seed_conversations(db)
            assert "owner_id" not in compaction_columns(db)
            args.snapshot_path.write_text(snapshot(db), encoding="utf-8")
        else:
            resume_conversations(db, args.snapshot_path.read_text(encoding="utf-8"))
    finally:
        db.db_engine.dispose()


if __name__ == "__main__":
    main()
