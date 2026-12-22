"""Duas buscas da mesma base ao mesmo tempo, como o modelo pede em tools paralelas."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

import pytest
from agno.vectordb.pgvector import PgVector

from app.knowledge import hybrid


def test_uma_busca_nao_usa_os_candidatos_da_outra(monkeypatch: pytest.MonkeyPatch) -> None:
    both_searching = Barrier(2, timeout=10)

    def agno_search(self: PgVector, query: str, **_: Any) -> list[str] | None:
        # as duas já escolheram os candidatos quando a nota começa a ser calculada
        both_searching.wait()
        return hybrid._candidate_ids.get()

    monkeypatch.setattr(PgVector, "hybrid_search", agno_search)
    monkeypatch.setattr(
        hybrid.IndexedPgVector, "_find_candidates", lambda self, query, *_: [f"trecho-{query}"]
    )
    store = hybrid.IndexedPgVector.__new__(hybrid.IndexedPgVector)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(store.hybrid_search, ["a", "b"])) == [["trecho-a"], ["trecho-b"]]
