"""Reset completo da demo — apaga todos os dados e re-executa o seed demo."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import Session

from app.seed import seed_demo

# Tabelas de dados do Agno (schema "ai" do PostgresDb). Ficam de fora a de
# versão do schema e as de credenciais/OAuth do próprio AgentOS.
_AGNO_SCHEMA = "ai"
_AGNO_TABLES = [
    "agno_sessions",
    "agno_runs",
    "agno_jobs",
    "agno_memories",
    "agno_metrics",
    "agno_eval_runs",
    "agno_knowledge",
    "agno_culture",
    "agno_traces",
    "agno_spans",
    "agno_learnings",
    "agno_approvals",
    "agno_schedule_runs",
    "agno_schedules",
]


def truncate_all(engine: Engine) -> list[str]:
    """Trunca as tabelas da aplicação e as do Agno que existirem; devolve as truncadas."""
    with engine.begin() as conn:
        inspector = inspect(conn)
        quote = conn.dialect.identifier_preparer.quote_identifier
        public_tables = sorted(
            set(inspector.get_table_names(schema="public")) - {"alembic_version"}
        )
        agno_tables = set(inspector.get_table_names(schema=_AGNO_SCHEMA))
        tables = [f"public.{quote(name)}" for name in public_tables] + [
            f"{_AGNO_SCHEMA}.{quote(name)}"
            for name in sorted(agno_tables.intersection(_AGNO_TABLES))
        ]
        if tables:
            conn.execute(text(f"TRUNCATE TABLE {', '.join(tables)}"))
        # Vetores são criados por base e o seed recria somente os da nova demo.
        for name in sorted(name for name in agno_tables if name.startswith("kb_")):
            table = f"{_AGNO_SCHEMA}.{quote(name)}"
            conn.execute(text(f"DROP TABLE {table}"))
            tables.append(table)
    return tables


def main() -> None:
    if os.environ.get("DEMO_RESET_ALLOWED") != "true" or os.environ.get("DEMO_REPLAY") != "true":
        sys.exit("Reset disponível somente no container da demo.")

    for var in ("DATABASE_URL", "SEED_OWNER_EMAIL", "SEED_OWNER_PASSWORD"):
        if not os.environ.get(var):
            print(f"variável obrigatória ausente: {var}")
            sys.exit(1)

    engine = create_engine(os.environ["DATABASE_URL"])

    tables = truncate_all(engine)
    print(f"tabelas truncadas: {len(tables)}")

    with Session(engine) as session:
        seed_demo(session)
    print("reset concluído")


if __name__ == "__main__":
    main()
