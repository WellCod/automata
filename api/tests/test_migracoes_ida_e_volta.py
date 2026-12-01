"""Migrations sobem e descem inteiras, e a imagem velha não migra banco novo (OPS-10).

Antes nenhum teste rodava o `downgrade` das 58 migrations, e voltar a imagem com o banco
numa revisão desconhecida deixava o container em laço de restart sem explicar o porquê.
"""

from collections.abc import Generator

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings


@pytest.fixture(scope="module")
def db(monkeypatch_module: pytest.MonkeyPatch) -> Generator[str]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        monkeypatch_module.setenv("DATABASE_URL", url)
        monkeypatch_module.setenv("JWT_PRIVATE_KEY", "x")
        monkeypatch_module.setenv("JWT_PUBLIC_KEY", "x")
        get_settings.cache_clear()
        yield url
        get_settings.cache_clear()


@pytest.fixture(scope="module")
def monkeypatch_module() -> Generator[pytest.MonkeyPatch]:
    patch = pytest.MonkeyPatch()
    yield patch
    patch.undo()


def _version() -> str | None:
    from app.db import get_engine

    with get_engine().connect() as conn:
        value = conn.scalar(text("SELECT version_num FROM alembic_version"))
    return None if value is None else str(value)


def test_downgrade_ate_a_base_e_upgrade_de_novo(db: str) -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    head = _version()
    command.downgrade(config, "base")
    assert _version() is None
    command.upgrade(config, "head")
    assert _version() == head


def test_imagem_velha_nao_migra_banco_novo(db: str) -> None:
    from app import migrate
    from app.db import get_engine

    command.upgrade(Config("alembic.ini"), "head")
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = '9999'"))
    with pytest.raises(SystemExit) as exc:
        migrate.main()
    assert exc.value.code == 1
    assert _version() == "9999"
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM alembic_version"))
    command.stamp(Config("alembic.ini"), "head")


def test_migracao_do_boot_com_lock_passa_pelo_indice_concorrente(db: str) -> None:
    """A 0052 cria índice com CONCURRENTLY: com o lock numa transação aberta, travava."""
    import threading

    from app import migrate

    command.downgrade(Config("alembic.ini"), "0051")
    done = threading.Event()
    worker = threading.Thread(target=lambda: (migrate.main(), done.set()), daemon=True)
    worker.start()
    assert done.wait(120), "migração do boot travou"
    assert _version() is not None and _version() >= "0052"


def test_migracao_otlp_preserva_lote_valido_e_bloqueia_lote_orfao(db: str) -> None:
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    from app.db import get_engine

    present, missing = "1" * 32, "2" * 32
    config = Config("alembic.ini")
    command.downgrade(config, "0063")
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS ai"))
        conn.execute(text("CREATE TABLE ai.agno_traces (trace_id varchar(32) PRIMARY KEY)"))
        conn.execute(text("INSERT INTO ai.agno_traces VALUES (:id)"), {"id": present})
        for trace_id in (present, missing):
            payload = ExportTraceServiceRequest()
            spans = payload.resource_spans.add().scope_spans.add().spans
            spans.add(trace_id=bytes.fromhex(trace_id))
            conn.execute(
                text(
                    "INSERT INTO otlp_batch (destination, batch_id, payload) "
                    "VALUES ('test', :id, :p)"
                ),
                {"id": trace_id, "p": payload.SerializeToString()},
            )
    command.upgrade(config, "head")
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT batch_id, payload, trace_ids FROM otlp_batch ORDER BY batch_id")
        ).all()
    assert rows[0].batch_id == present and rows[0].payload and rows[0].trace_ids == [present]
    assert rows[1] == (missing, None, [])


@pytest.mark.parametrize("original", ["0061", "0058"])
def test_rollback_da_0064_preserva_dados_e_otlp_desligado(
    original: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.settings import Settings
    from app.telemetry import attach_otlp

    for variable in (
        "OTEL_EXPORT_ENABLED",
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
    ):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("JWT_PRIVATE_KEY", "fixture-local")
    monkeypatch.setenv("JWT_PUBLIC_KEY", "fixture-local")
    config = Config("alembic.ini")
    snapshot = text("""
        SELECT
          (SELECT jsonb_agg(to_jsonb(item)) FROM agent_config_version AS item),
          (SELECT jsonb_agg(to_jsonb(item)) FROM user_account AS item),
          (SELECT jsonb_agg(to_jsonb(item)) FROM channel AS item)
    """)

    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        monkeypatch.setenv("DATABASE_URL", url)
        engine = create_engine(url)
        try:
            command.upgrade(config, original)
            with engine.begin() as conn:
                conn.execute(
                    text("""
                    INSERT INTO agent_config (id, name, description)
                    VALUES ('00000000-0000-0000-0000-000000000001', 'Agente de teste', 'Simulado')
                """)
                )
                conn.execute(
                    text("""
                    INSERT INTO agent_config_version
                      (id, config_id, version_number, status, payload, author)
                    VALUES ('00000000-0000-0000-0000-000000000002',
                            '00000000-0000-0000-0000-000000000001',
                            1, 'published', '{"model_id":"claude-haiku-4-5"}', 'fixture')
                """)
                )
                conn.execute(
                    text("""
                    INSERT INTO user_account (id, email, role, is_active)
                    VALUES ('00000000-0000-0000-0000-000000000003',
                            'fixture@example.test', 'viewer', true)
                """)
                )
                conn.execute(
                    text("""
                    INSERT INTO channel
                      (id, kind, name, config_id, credentials_encrypted, created_by)
                    VALUES ('00000000-0000-0000-0000-000000000004', 'whatsapp', 'Canal de teste',
                            '00000000-0000-0000-0000-000000000001', 'fixture-only', 'fixture')
                """)
                )
                before = conn.execute(snapshot).one()
            assert all(before)

            command.upgrade(config, "0064")
            settings = Settings(_env_file=None)
            assert not settings.otel_export_enabled and not attach_otlp(settings)
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0064"
                assert conn.scalar(text("SELECT count(*) FROM otlp_batch")) == 0

            command.downgrade(config, original)
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT version_num FROM alembic_version")) == original
                assert conn.execute(snapshot).one() == before
                assert conn.execute(
                    text("""
                    SELECT to_regclass('public.otlp_batch'), to_regclass('public.otlp_erased_trace')
                """)
                ).one() == (None, None)
            assert not attach_otlp(settings)
        finally:
            engine.dispose()


@pytest.mark.parametrize("target", ["0063", "0061"])
def test_rollback_da_0064_bloqueia_lote_otlp_pendente(
    target: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    trace_id = "1" * 32
    request = ExportTraceServiceRequest()
    request.resource_spans.add().scope_spans.add().spans.add(
        trace_id=bytes.fromhex(trace_id), span_id=b"fixture1", name="trace fictício"
    )
    payload = request.SerializeToString()
    config = Config("alembic.ini")
    snapshot = text("SELECT * FROM public.otlp_batch ORDER BY destination, batch_id")
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        monkeypatch.setenv("DATABASE_URL", url)
        engine = create_engine(url)
        try:
            command.upgrade(config, "0064")
            with engine.begin() as conn:
                conn.execute(
                    text("""
                        INSERT INTO public.otlp_batch (destination, batch_id, payload, trace_ids)
                        VALUES ('fixture', 'pendente', :payload, ARRAY[:trace_id])
                    """),
                    {"payload": payload, "trace_id": trace_id},
                )
                before = conn.execute(snapshot).one()

            with pytest.raises(RuntimeError, match="Há lotes OTLP aguardando envio"):
                command.downgrade(config, target)
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0064"
                assert conn.execute(snapshot).one() == before
                assert (
                    conn.scalar(text("SELECT to_regclass('public.otlp_erased_trace')")) is not None
                )
        finally:
            engine.dispose()
