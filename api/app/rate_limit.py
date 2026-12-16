import logging
import time
from collections import defaultdict
from contextlib import suppress
from math import ceil
from threading import Lock

from fastapi import HTTPException
from redis import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

LOGIN_FAILURES_BEFORE_WAIT = 30
LOGIN_BACKOFF_STEPS = 5


def _retry_after(seconds: float) -> None:
    raise HTTPException(
        status_code=429,
        detail="Aguarde antes de tentar novamente.",
        headers={"Retry-After": str(ceil(seconds))},
    )


class MemoryRateLimiter:
    """Janela deslizante por chave, na memória do processo: cada réplica conta a sua."""

    def __init__(self, limit: int = 10, window: int = 60) -> None:
        self._limit = limit
        self._window = window
        self._attempts: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()
        self._expires: dict[str, float] = {}
        self._sweep_at = 0.0
        self._backoff: dict[str, tuple[int, float, float]] = {}

    def check(self, key: str, limit: int | None = None, window: int | None = None) -> None:
        limit = limit or self._limit
        window_seconds = window or self._window
        now = time.monotonic()
        with self._lock:
            self._sweep(now)
            self._expires[key] = max(self._expires.get(key, now), now + window_seconds)
            self._attempts[key] = [
                attempted_at
                for attempted_at in self._attempts[key]
                if now - attempted_at < window_seconds
            ]
            if len(self._attempts[key]) >= limit:
                raise HTTPException(
                    status_code=429, detail="Muitas tentativas. Tente novamente em breve."
                )
            self._attempts[key].append(now)

    def _sweep(self, now: float) -> None:
        if now < self._sweep_at:
            return
        self._sweep_at = now + 60
        for key, expires in list(self._expires.items()):
            if expires <= now:
                del self._expires[key]
                del self._attempts[key]
        self._backoff = {key: row for key, row in self._backoff.items() if row[2] > now}

    def login_wait(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._sweep(now)
            _, until, expires = self._backoff.get(key, (0, 0.0, 0.0))
            if expires > now and until > now:
                _retry_after(until - now)

    def login_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._sweep(now)
            count, _, expires = self._backoff.get(key, (0, 0.0, 0.0))
            max_failures = LOGIN_FAILURES_BEFORE_WAIT + LOGIN_BACKOFF_STEPS
            count = min(count + 1, max_failures) if expires > now else 1
            wait = (
                0
                if count < LOGIN_FAILURES_BEFORE_WAIT
                else 2 ** (count - LOGIN_FAILURES_BEFORE_WAIT)
            )
            self._backoff[key] = (count, now + wait, now + 60)

    def clear_login(self, key: str) -> None:
        with self._lock:
            self._backoff.pop(key, None)

    def state(self) -> str:
        """Para o /health: sem Redis, o limite é por processo."""
        return "off"


class RedisRateLimiter:
    """Contador por chave no Redis, válido entre réplicas, com janela fixa."""

    def __init__(self, redis_url: str, limit: int = 10, window: int = 60) -> None:
        # Redis travado não pendura o login (Fase 44)
        self._client: Redis = Redis.from_url(
            redis_url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2
        )
        self._limit = limit
        self._window = window
        # Redis fora não derruba login nem webhook: o limite vale por processo até voltar
        self._fallback = MemoryRateLimiter(limit=limit, window=window)

    def check(self, key: str, limit: int | None = None, window: int | None = None) -> None:
        try:
            self._check(key, limit, window)
        except RedisError as exc:
            logger.warning("redis fora: limite em memória", extra={"error": type(exc).__name__})
            self._fallback.check(key, limit, window)

    def _check(self, key: str, limit: int | None, window: int | None) -> None:
        limit = limit or self._limit
        pipeline = self._client.pipeline()
        pipeline.incr(key)
        # NX: a janela começa na primeira tentativa; renovar a cada tentativa
        # manteria a chave bloqueada para sempre sob tentativas contínuas
        pipeline.expire(key, window or self._window, nx=True)
        pipeline_results = pipeline.execute()
        attempts_in_window = int(pipeline_results[0])
        if attempts_in_window > limit:
            raise HTTPException(
                status_code=429, detail="Muitas tentativas. Tente novamente em breve."
            )

    def login_wait(self, key: str) -> None:
        try:
            wait = int(self._client.pttl(f"{key}:wait"))
        except RedisError:
            self._fallback.login_wait(key)
        else:
            if wait > 0:
                _retry_after(wait / 1000)

    def login_failure(self, key: str) -> None:
        try:
            self._client.eval(
                "local n=redis.call('INCR',KEYS[1]); redis.call('EXPIRE',KEYS[1],60); "
                "local threshold=tonumber(ARGV[1]); local steps=tonumber(ARGV[2]); "
                "if n>=threshold then "
                "redis.call('SET',KEYS[2],'1','EX',2^math.min(n-threshold,steps)) end",
                2,
                f"{key}:failures",
                f"{key}:wait",
                LOGIN_FAILURES_BEFORE_WAIT,
                LOGIN_BACKOFF_STEPS,
            )
        except RedisError:
            self._fallback.login_failure(key)

    def clear_login(self, key: str) -> None:
        with suppress(RedisError):
            self._client.delete(f"{key}:failures", f"{key}:wait")
        self._fallback.clear_login(key)

    def state(self) -> str:
        """Para o /health: "ok" ou "unreachable"."""
        try:
            self._client.ping()
        except Exception:
            return "unreachable"
        return "ok"


def make_rate_limiter(
    redis_url: str | None, limit: int = 10, window: int = 60
) -> MemoryRateLimiter | RedisRateLimiter:
    """Com Redis o limite vale entre réplicas; sem ele, por processo."""
    if redis_url:
        return RedisRateLimiter(redis_url, limit=limit, window=window)
    return MemoryRateLimiter(limit=limit, window=window)
