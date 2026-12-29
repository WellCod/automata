"""Internos do Agno e do httpx que o Automata usa, conferidos a cada upgrade (ARQ-01).

Um upgrade que renomeie um destes atributos desligaria em silêncio a proteção que
depende dele: o pino de IP das saídas (SSRF), o mapa de tipos de etapa, o reranker que
levanta erro, a conexão estrita do MCP e a exclusão do titular nas tabelas do Agno.
"""

import httpx

# tabelas do Agno com user_id que a exclusão do titular não precisa varrer, e por quê
IGNORED_USER_TABLES = {
    # recursos do AgentOS que o Automata não usa ou bloqueia
    "AUTH_TOKEN_TABLE_SCHEMA",
    "SERVICE_ACCOUNT_TABLE_SCHEMA",
    "COMPONENT_TABLE_SCHEMA",
    "KNOWLEDGE_TABLE_SCHEMA",
    "PRODUCTS_TABLE_SCHEMA",
    "PROJECTS_TABLE_SCHEMA",
    "SOURCES_TABLE_SCHEMA",
    "TASKS_TABLE_SCHEMA",
    "SCHEDULE_TABLE_SCHEMA",
    # saem pela sessão do titular, na ordem do delete_session
    "COMPACTIONS_TABLE_SCHEMA",
}
COVERED = {
    "SESSION_TABLE_SCHEMA": "sessions",
    "MEMORY_TABLE_SCHEMA": "memories",
    "APPROVAL_TABLE_SCHEMA": "approvals",
    "TOOL_RESULTS_TABLE_SCHEMA": "tool_results",
    "TRACE_TABLE_SCHEMA": "traces",
    "JOBS_TABLE_SCHEMA": "jobs",
    "EVAL_TABLE_SCHEMA": "eval_runs",
    "LEARNINGS_TABLE_SCHEMA": "learnings",
    "GOALS_TABLE_SCHEMA": "goals",
    "METRICS_TABLE_SCHEMA": "metrics",
    "AGGREGATE_METRICS_TABLE_SCHEMA": "aggregate_metrics",
    "COMPONENT_METRICS_TABLE_SCHEMA": "component_metrics",
}


def test_pino_de_ip_do_httpx_ainda_alcanca_o_backend() -> None:
    from app.mcp.egress import guarded_client

    client = httpx.Client()
    assert hasattr(client._transport._pool, "_network_backend")  # type: ignore[attr-defined]
    guarded = guarded_client()
    backend = guarded._transport._pool._network_backend  # type: ignore[attr-defined]
    assert type(backend).__name__ == "_PinnedBackend"


def test_internos_do_agno_usados_pelo_app() -> None:
    from agno.knowledge.reranker.cohere import CohereReranker
    from agno.tools.mcp import MCPTools
    from agno.vectordb.pgvector import PgVector
    from agno.workflow.workflow import STEP_TYPE_MAPPING

    assert isinstance(STEP_TYPE_MAPPING, dict)
    assert callable(getattr(CohereReranker, "_rerank", None))
    assert callable(getattr(MCPTools, "_connect", None))
    # `app/knowledge/hybrid.py` restringe a busca aos candidatos por este ponto
    assert "_apply_user_scope" in PgVector.hybrid_search.__code__.co_names
    # e lê por este a versão do documento de cada trecho
    assert "_with_recency" in PgVector.hybrid_search.__code__.co_names
    # `app/mcp/client.py` fecha a sessão parcial por ele quando a conexão falha
    assert callable(getattr(MCPTools, "_safe_cleanup", None))


def test_rota_nativa_de_compactacoes_pede_leitura_de_sessao() -> None:
    """Sem scope no mapa, a rota do AgentOS fica aberta a qualquer token válido; a das
    compactações (Agno 3.2.1) devolve o resumo da conversa, que o viewer não pode ler."""
    from agno.os.scopes import get_default_scope_mappings, get_required_scopes_for_route

    mappings = get_default_scope_mappings()
    for path in ("/sessions/s1", "/sessions/s1/runs", "/sessions/s1/compactions"):
        assert get_required_scopes_for_route(mappings, "GET", path) == ["sessions:read"]


def test_tabelas_do_agno_com_user_id_estao_no_mapa_da_exclusao() -> None:
    import agno.db.postgres.schemas as schemas

    from app.data_subjects import AGNO_BY_USER

    with_user = {
        name
        for name in dir(schemas)
        if name.endswith("_TABLE_SCHEMA") and "user_id" in getattr(schemas, name)
    }
    # tabela nova com user_id num upgrade: decidir se a exclusão a varre
    assert with_user - IGNORED_USER_TABLES == set(COVERED)
    assert set(COVERED.values()) | {"runs"} == set(AGNO_BY_USER)
    assert "user_id" in schemas._get_run_table_schema()


def test_rotas_montadas_do_agno_tem_escopo() -> None:
    import os
    import re
    from unittest.mock import patch

    from agno.os.scopes import get_required_scopes_for_route
    from starlette.routing import Mount

    from app.agents.registry import PublishedAgents
    from app.settings import get_settings

    env = {
        "DATABASE_URL": "postgresql+psycopg://teste:teste@127.0.0.1:1/teste?connect_timeout=1",
        "JWT_PRIVATE_KEY": "fixture",
        "JWT_PUBLIC_KEY": "fixture",
        "TRACING_ENABLED": "false",
        "INGEST_WORKER": "true",
    }
    with patch.dict(os.environ, env), patch.object(PublishedAgents, "sync", return_value=0):
        get_settings.cache_clear()
        from app.main import create_app

        with patch("app.main._fail_stale_evals"):
            api = create_app(auto_provision_dbs=False)
        get_settings.cache_clear()
    [mounted] = [route.app for route in api.routes if isinstance(route, Mount)]
    mappings = mounted.state.scope_mappings
    paths = mounted.openapi()["paths"]
    assert "/authz/roles" not in paths
    assert get_required_scopes_for_route(mappings, "POST", "/teams/team/sessions/s1/compact") == [
        "sessions:write"
    ]
    uncovered = []
    for path, operations in paths.items():
        if path in {"/", "/health", "/info"} or path.startswith("/api/v1/"):
            continue
        candidate = re.sub(r"\{[^}]+\}", "example", path)
        for method in operations:
            if not get_required_scopes_for_route(mappings, method.upper(), candidate):
                uncovered.append(f"{method.upper()} {path}")
    assert not uncovered


def test_rotas_de_run_ignoram_o_run_id_do_formulario() -> None:
    """A lista é lida a cada chamada; copiada para outro nome, a nossa troca não valeria."""
    from agno.os import utils

    import app.main  # noqa: F401

    assert "run_id" in utils.INTERNAL_RUN_OPTIONS
    assert "INTERNAL_RUN_OPTIONS" in utils.get_request_kwargs.__code__.co_names
