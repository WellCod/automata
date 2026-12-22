"""Fumaça do RAG (ADR-0012): extensão vector, pgvector e Knowledge do Agno no Postgres real."""

import hashlib
import math
import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import pytest
from agno.knowledge.embedder.base import Embedder
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.pgvector import PgVector
from sqlalchemy import Engine, create_engine, text
from testcontainers.postgres import PostgresContainer

_DIMS = 64


@dataclass
class HashEmbedder(Embedder):
    """Saco de palavras com hash: textos com palavras em comum ficam próximos."""

    dimensions: int | None = _DIMS

    def get_embedding(self, text: str) -> list[float]:
        vec = [0.0] * _DIMS
        for word in text.lower().split():
            vec[int(hashlib.sha256(word.encode()).hexdigest(), 16) % _DIMS] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def get_embedding_and_usage(self, text: str) -> tuple[list[float], dict[str, int] | None]:
        return self.get_embedding(text), None

    async def async_get_embedding(self, text: str) -> list[float]:
        return self.get_embedding(text)

    async def async_get_embedding_and_usage(
        self, text: str
    ) -> tuple[list[float], dict[str, int] | None]:
        return self.get_embedding(text), None


@pytest.fixture(scope="module")
def db_url() -> Generator[str]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        yield pg.get_connection_url().replace("psycopg2", "psycopg")


def test_extensao_vector_disponivel(db_url: str) -> None:
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        version = conn.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar_one()
    engine.dispose()
    assert version


def test_knowledge_insere_e_busca(db_url: str) -> None:
    vector_db = PgVector(table_name="kb_fumaca", db_url=db_url, embedder=HashEmbedder())
    knowledge = Knowledge(name="fumaca", vector_db=vector_db)

    knowledge.insert(
        name="ferias",
        text_content="Política de férias: cada colaborador tem trinta dias de férias por ano.",
    )
    knowledge.insert(
        name="reembolso",
        text_content="Reembolso de despesas de viagem exige nota fiscal em até cinco dias.",
    )

    docs = knowledge.search("quantos dias de férias por ano", max_results=1)

    assert len(docs) == 1
    assert "férias" in docs[0].content
    vector_db.drop()


@pytest.mark.parametrize(
    ("ext", "reader"),
    [
        (".pdf", "PDFReader"),
        (".docx", "DocxReader"),
        (".md", "MarkdownReader"),
        (".txt", "TextReader"),
        (".csv", "CSVReader"),
        (".json", "JSONReader"),
    ],
)
def test_leitores_das_extensoes_padrao_instalados(ext: str, reader: str) -> None:
    from agno.knowledge.reader.reader_factory import ReaderFactory

    assert type(ReaderFactory.get_reader_for_extension(ext)).__name__ == reader


def _filled(db_url: str, table: str) -> tuple[PgVector, PgVector]:
    """A mesma tabela pela classe do Agno e pela do app, com 400 trechos."""
    from agno.knowledge.document import Document
    from agno.vectordb.search import SearchType

    from app.knowledge.hybrid import IndexedPgVector

    engine = create_engine(db_url)
    options: dict[str, object] = {
        "table_name": table,
        "schema": "ai",
        "db_engine": engine,
        "embedder": HashEmbedder(),
        "search_type": SearchType.hybrid,
        "content_language": "portuguese",
    }
    agno_db, indexed_db = PgVector(**options), IndexedPgVector(**options)  # type: ignore[arg-type]
    indexed_db.create()
    topics = ("contrato", "entrega", "garantia", "pagamento", "suporte")
    documents = [
        Document(
            id=str(number),
            name=f"doc {number}",
            content=f"cláusula {number} sobre {topics[number % 5]} do item{number % 40}",
            meta_data={"fields": {"area": f"a{number % 4}"}},
        )
        for number in range(400)
    ]
    indexed_db.insert(content_hash="fumaca", documents=documents)
    return agno_db, indexed_db


@pytest.mark.parametrize(
    ("query", "filters"),
    [
        ("garantia do item7", None),
        ("item12", None),
        ("contrato", {"fields": {"area": "a1"}}),
        ("assunto que nenhum trecho cita", None),
        ("de para o", None),
    ],
)
def test_busca_por_candidatos_devolve_o_mesmo_que_a_leitura_inteira(
    db_url: str, query: str, filters: dict[str, object] | None
) -> None:
    agno_db, indexed_db = _filled(db_url, "kb_candidatos")
    try:
        full = agno_db.search(query, limit=5, filters=filters)
        fast = indexed_db.search(query, limit=5, filters=filters)
        scores = [round(doc.meta_data["similarity_score"], 6) for doc in full]
        assert len(full) == 5
        # empate na nota pode trocar o trecho entre as duas leituras; a nota não muda
        assert [round(doc.meta_data["similarity_score"], 6) for doc in fast] == scores
    finally:
        indexed_db.drop()


def test_busca_da_nota_so_aos_candidatos_achados_pelo_indice(
    db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A nota do Agno lia a base inteira e refazia o texto de cada trecho em toda busca."""
    from sqlalchemy import event

    from app.knowledge import hybrid

    _, indexed_db = _filled(db_url, "kb_plano")
    statements: list[tuple[str, object]] = []

    @event.listens_for(indexed_db.db_engine, "before_cursor_execute")
    def capture(_conn, _cursor, statement, parameters, _context, _many) -> None:  # type: ignore[no-untyped-def]
        statements.append((statement, parameters))

    def plan_of(marker: str) -> str:
        statement, parameters = next(item for item in statements if marker in item[0])
        with indexed_db.db_engine.connect() as conn:
            conn.exec_driver_sql("SET LOCAL enable_seqscan = off")
            rows = conn.exec_driver_sql("EXPLAIN (ANALYZE) " + statement, parameters)
            return "\n".join(row[0] for row in rows)

    try:
        assert indexed_db.search("garantia do item7", limit=5)
        assert "kb_plano_content_tsv" in plan_of("@@")
        scored = next(item for item in statements if "hybrid_score" in item[0])
        assert "IN (" in scored[0]

        # termo em trechos demais: a leitura inteira continua, para não trocar o resultado
        statements.clear()
        monkeypatch.setattr(hybrid, "MAX_TEXT_CANDIDATES", 10)
        assert indexed_db.search("contrato", limit=5)
        scored = next(item for item in statements if "hybrid_score" in item[0])
        assert "IN (" not in scored[0]
    finally:
        indexed_db.drop()


def _migrate_while_ingesting(engine: Engine) -> None:
    """Migra com uma ingestão aberta e confere que outra ainda consegue gravar."""
    from alembic.config import Config

    from alembic import command

    insert = text("INSERT INTO ai.kb_antiga (id, content) VALUES (:id, 'contrato')")
    waiting = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE query LIKE 'CREATE INDEX%' AND wait_event_type = 'Lock'"
    )
    with ThreadPoolExecutor(max_workers=1) as pool, engine.connect() as first:
        first.execute(insert, {"id": "primeira"})
        migration = pool.submit(command.upgrade, Config("alembic.ini"), "0080")
        try:
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as watcher:
                deadline = time.monotonic() + 60
                while not watcher.scalar(waiting):
                    assert time.monotonic() < deadline and not migration.done()
                    time.sleep(0.1)
                # um CREATE INDEX comum seguraria esta gravação até o fim da montagem
                watcher.execute(text("SET lock_timeout = '2s'"))
                watcher.execute(insert, {"id": "segunda"})
        finally:
            first.commit()
        migration.result(timeout=60)


def test_migracao_cria_o_indice_nas_bases_que_ja_existem(monkeypatch: pytest.MonkeyPatch) -> None:
    from alembic.config import Config

    from alembic import command
    from app.settings import get_settings

    index_names = text("SELECT indexname FROM pg_indexes WHERE tablename = 'kb_antiga'")
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        for name, value in (
            ("DATABASE_URL", url),
            ("JWT_PRIVATE_KEY", "x"),
            ("JWT_PUBLIC_KEY", "x"),
        ):
            monkeypatch.setenv(name, value)
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "0076")
        engine = create_engine(url)
        PgVector(
            table_name="kb_antiga", schema="ai", db_engine=engine, embedder=HashEmbedder()
        ).create()
        with engine.begin() as conn:
            for slug, table in (("antiga", "kb_antiga"), ("vazia", "kb_sem_tabela")):
                conn.execute(
                    text(
                        "INSERT INTO knowledge_base (id, name, slug, description, embedder,"
                        " embedder_model, dimensions, chunk_size, vector_table, updated_by)"
                        " VALUES (gen_random_uuid(), :slug, :slug, '', 'voyage', 'voyage-3', 64,"
                        " 2000, :table, 'teste')"
                    ),
                    {"slug": slug, "table": table},
                )
        _migrate_while_ingesting(engine)
        with engine.connect() as conn:
            assert "kb_antiga_content_tsv" in conn.scalars(index_names).all()
        command.downgrade(Config("alembic.ini"), "0076")
        with engine.connect() as conn:
            assert "kb_antiga_content_tsv" not in conn.scalars(index_names).all()
        engine.dispose()
