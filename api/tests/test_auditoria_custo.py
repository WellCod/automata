"""Achados da auditoria de 2026-12-28 em custo e limites que não precisam do banco (Fase 67)."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from typing import Any

import pytest

from app.budget import budget_model_ids
from app.routers import health
from app.schemas.config import ConfigPayload

HAIKU = "claude-haiku-4-5"


def _payload(**fields: Any) -> ConfigPayload:
    return ConfigPayload.model_validate({"model_id": HAIKU, **fields})


@pytest.mark.parametrize(
    "fields",
    [
        {"conversation": {"compaction": True, "summary_model": "auxiliar"}},
        {"run": {"compress_tool_results": {"model_id": "auxiliar"}}},
        {
            "guardrails": {
                "classifier": {"model_id": "auxiliar", "checks": ["injection"]},
            }
        },
        {
            "guardrails": {
                "output": {"classifier": {"model_id": "auxiliar", "checks": ["toxicity"]}},
            }
        },
    ],
)
def test_modelo_auxiliar_entra_na_conferencia_de_preco(fields: dict[str, Any]) -> None:
    """Sem preço, o gasto dele ficaria fora do orçamento que bloqueia."""
    assert set(budget_model_ids(_payload(**fields))) == {HAIKU, "auxiliar"}


def test_modelo_do_resumo_desligado_nao_e_conferido() -> None:
    payload = _payload(conversation={"compaction": False, "summary_model": "auxiliar"})
    assert budget_model_ids(payload) == (HAIKU,)


def test_health_repetido_nao_consulta_o_banco_de_novo(monkeypatch: pytest.MonkeyPatch) -> None:
    checks: list[int] = []
    monkeypatch.setattr(
        health, "read_state", lambda _request: checks.append(1) or (200, {"status": "ok"})
    )
    clock = iter([0.0, 1.0, health.CACHE_S - 0.1, health.CACHE_S + 0.1])
    monkeypatch.setattr(health.time, "monotonic", lambda: next(clock))
    request: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    for _ in range(3):
        assert health.health_check(request).status_code == 200
    assert len(checks) == 1
    health.health_check(request)
    assert len(checks) == 2


def test_health_simultaneo_faz_uma_consulta_so(monkeypatch: pytest.MonkeyPatch) -> None:
    """Com o banco lento, os pedidos seguintes levam o último estado em vez de fazer fila."""
    checks: list[int] = []
    checking, release = Event(), Event()

    def slow(_request: Any) -> tuple[int, dict[str, object]]:
        checks.append(1)
        if len(checks) > 1:
            checking.set()
            release.wait(10)
        return 200, {"status": "ok"}

    monkeypatch.setattr(health, "read_state", slow)
    monkeypatch.setattr(health, "CACHE_S", 0)
    request: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    health.health_check(request)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(health.health_check, request)
        assert checking.wait(10)
        assert health.health_check(request).status_code == 200
        # presa por tempo demais, a leitura vira sinal de banco parado
        monkeypatch.setattr(health, "STALE_S", 0)
        stuck = health.health_check(request)
        assert (stuck.status_code, b'"timeout"' in stuck.body) == (503, True)
        assert len(checks) == 2
        release.set()
        assert first.result(10).status_code == 200
