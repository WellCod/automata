"""Rota do runtime sincroniza o que outra réplica publicou antes de atender."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import SyncPublishedAgentsMiddleware


class _Published:
    def __init__(self) -> None:
        self.synced = 0

    def is_stale(self) -> bool:
        return True

    def sync(self) -> int:
        self.synced += 1
        return 0


@pytest.mark.parametrize("path", ["/agents/x/runs", "/teams/x/runs", "/workflows/x/runs", "/mcp"])
def test_rota_de_run_sincroniza(path: str) -> None:
    published = _Published()
    app = FastAPI()
    app.add_middleware(SyncPublishedAgentsMiddleware, published=published)  # type: ignore[arg-type]
    TestClient(app).get(path)
    assert published.synced == 1
