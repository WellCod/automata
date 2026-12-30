import logging
import os
import time
from dataclasses import dataclass, field
from threading import Lock

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Connection, text

from app.db import get_engine
from app.heartbeat import POLLER_STALE_S

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)

# a rota é pública, no painel e no domínio da API: o estado lido vale para todos por este tempo
CACHE_S = 5.0
# com a leitura presa há mais que isto, o último estado não conta mais como resposta
STALE_S = 30.0


@dataclass
class HealthCache:
    """Último estado lido, com a trava que deixa uma leitura só por vez."""

    reading: Lock = field(default_factory=Lock)
    read_at: float = 0.0
    state: tuple[int, dict[str, object]] | None = None


_new_cache = Lock()


def _cache_of(request: Request) -> HealthCache:
    app_state = request.app.state
    with _new_cache:
        if getattr(app_state, "health_cache", None) is None:
            app_state.health_cache = HealthCache()
        cache: HealthCache = app_state.health_cache
    return cache


def _redis(request: Request) -> str:
    """Estado do Redis do limitador de chamadas; "off" quando a instância roda sem ele."""
    limiter = getattr(request.app.state, "rate_limiter", None)
    return str(limiter.state()) if limiter is not None else "off"


def read_migration(connection: Connection) -> str | None:
    """Revisão do Alembic aplicada no banco, ou None sem a tabela.

    O savepoint isola a falha: sem ele, a consulta errada invalidaria a conexão do health.
    """
    try:
        with connection.begin_nested():
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
    except Exception:
        return None
    return None if revision is None else str(revision)


@router.get("/health")
def health_check(request: Request) -> JSONResponse:
    """Estado da instância para o monitor externo (via `/api/health` do painel).

    503 só com o banco fora; Redis fora ou poller parado deixam `degraded` com 200,
    porque a API segue atendendo. O estado vale por alguns segundos.
    """
    cache = _cache_of(request)
    now = time.monotonic()
    if cache.state is not None and now - cache.read_at < CACHE_S:
        return _response(cache.state)
    # quem chega durante a leitura leva o último estado: esperar ocuparia uma thread da API
    # por pedido anônimo, justo com o banco lento
    if not cache.reading.acquire(blocking=cache.state is None):
        assert cache.state is not None
        if now - cache.read_at < CACHE_S + STALE_S:
            return _response(cache.state)
        return _response((503, {**cache.state[1], "status": "degraded", "db": "timeout"}))
    try:
        # os primeiros pedidos esperam a mesma leitura e a encontram pronta aqui
        if cache.state is None or now - cache.read_at >= CACHE_S:
            cache.state = read_state(request)
            cache.read_at = now
        return _response(cache.state)
    finally:
        cache.reading.release()


def _response(state: tuple[int, dict[str, object]]) -> JSONResponse:
    status_code, body = state
    return JSONResponse(body, status_code=status_code)


def read_state(request: Request) -> tuple[int, dict[str, object]]:
    """Consulta o banco, o Redis e o poller; devolve o status HTTP e o corpo."""
    from app.alerts import last_cycle_age

    body: dict[str, object] = {
        "status": "ok",
        # da imagem publicada (build-arg no publish.yml); "dev" no build local
        "version": os.environ.get("AUTOMATA_VERSION", "dev"),
        "revision": os.environ.get("AUTOMATA_REVISION", ""),
    }
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
            body["migration"] = read_migration(connection)
    except Exception as exc:
        logger.error("health check: db unreachable", extra={"error": str(exc)})
        return 503, {**body, "status": "degraded", "db": "unreachable"}
    body["db"] = "ok"
    body["redis"] = _redis(request)
    poller_age_s = last_cycle_age(time.monotonic())
    body["poller_age_s"] = None if poller_age_s is None else round(poller_age_s)
    if body["redis"] == "unreachable" or (
        poller_age_s is not None and poller_age_s > POLLER_STALE_S
    ):
        body["status"] = "degraded"
    return 200, body
