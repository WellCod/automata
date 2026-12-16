from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.rate_limit import LOGIN_FAILURES_BEFORE_WAIT, MemoryRateLimiter, RedisRateLimiter


def test_memoria_bloqueia_apos_limite() -> None:
    limiter = MemoryRateLimiter(limit=2, window=60)
    limiter.check("k")
    limiter.check("k")
    with pytest.raises(HTTPException) as exc:
        limiter.check("k")
    assert exc.value.status_code == 429


def test_memoria_limite_por_chamada_sobrepoe_o_padrao() -> None:
    limiter = MemoryRateLimiter(limit=1, window=60)
    limiter.check("ip", limit=3)
    limiter.check("ip", limit=3)
    limiter.check("ip", limit=3)
    with pytest.raises(HTTPException):
        limiter.check("ip", limit=3)


def test_redis_nao_renova_janela_a_cada_tentativa(monkeypatch: pytest.MonkeyPatch) -> None:
    client = MagicMock()
    pipe = client.pipeline.return_value
    pipe.execute.return_value = [1, True]
    monkeypatch.setattr("app.rate_limit.Redis.from_url", lambda *a, **k: client)

    RedisRateLimiter("redis://x", limit=5, window=60).check("k")

    pipe.expire.assert_called_once_with("k", 60, nx=True)


def test_redis_bloqueia_acima_do_limite(monkeypatch: pytest.MonkeyPatch) -> None:
    client = MagicMock()
    client.pipeline.return_value.execute.return_value = [6, False]
    monkeypatch.setattr("app.rate_limit.Redis.from_url", lambda *a, **k: client)

    with pytest.raises(HTTPException):
        RedisRateLimiter("redis://x", limit=5, window=60).check("k")


def test_espera_cresce_e_chaves_expiradas_saem_da_memoria(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 0.0
    monkeypatch.setattr("app.rate_limit.time.monotonic", lambda: now)
    limiter = MemoryRateLimiter()
    limiter.check("ip-ficticio", window=60)
    for _ in range(LOGIN_FAILURES_BEFORE_WAIT):
        limiter.login_wait("conta-ficticia")
        limiter.login_failure("conta-ficticia")
    with pytest.raises(HTTPException) as first:
        limiter.login_wait("conta-ficticia")
    assert first.value.headers == {"Retry-After": "1"}
    now = 1.0
    limiter.login_wait("conta-ficticia")
    limiter.login_failure("conta-ficticia")
    with pytest.raises(HTTPException) as second:
        limiter.login_wait("conta-ficticia")
    assert second.value.headers == {"Retry-After": "2"}
    now = 65.0
    limiter.login_wait("conta-ficticia")
    assert not limiter._attempts and not limiter._backoff
