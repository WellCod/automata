"""Rota do runtime sincroniza o que outra réplica publicou antes de atender."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.settings import get_settings


class _Published:
    def __init__(self) -> None:
        self.synced = 0

    def is_stale(self) -> bool:
        return True

    def sync(self) -> int:
        self.synced += 1
        return 0


@pytest.mark.parametrize("path", ["/agents/x/runs", "/teams/x/runs", "/workflows/x/runs", "/mcp"])
def test_rota_de_run_sincroniza(path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # app.main monta o app ao ser importado: pede uma URL válida, mas não conecta
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://x:x@127.0.0.1:1/x")
    get_settings.cache_clear()
    from app.main import SyncPublishedAgentsMiddleware

    published = _Published()
    app = FastAPI()
    app.add_middleware(SyncPublishedAgentsMiddleware, published=published)  # type: ignore[arg-type]
    TestClient(app).get(path)
    assert published.synced == 1
