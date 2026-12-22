"""Travas distribuídas da execução e da exclusão nos canais."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from hashlib import sha256
from uuid import UUID

from sqlalchemy import URL, Connection, Engine, create_engine, func, select
from sqlalchemy.pool import NullPool

from app.db import get_engine

ERASE_LOCK_TIMEOUT = "120s"


def _lock_id(namespace: str, key: str) -> int:
    digest = sha256(f"automata:channel:{namespace}:{key}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def message_lock_id(message_id: UUID) -> int:
    """Mesmo identificador para o worker e o poller de retomada."""
    return _lock_id("message", str(message_id))


@lru_cache(maxsize=1)
def _lock_engine(url: URL) -> Engine:
    # Uma execução lenta não ocupa uma conexão do pool que grava seus próprios dados.
    return create_engine(url, poolclass=NullPool)


def _acquire(message_id: UUID, subjects: tuple[str, ...]) -> Connection | None:
    conn = _lock_engine(get_engine().url).connect()
    try:
        if conn.scalar(select(func.pg_try_advisory_lock(message_lock_id(message_id)))) and all(
            conn.scalar(select(func.pg_try_advisory_lock_shared(_lock_id("subject", subject))))
            for subject in subjects
        ):
            conn.commit()
            return conn
    except BaseException:
        conn.close()
        raise
    conn.close()
    return None


@asynccontextmanager
async def claim(message_id: UUID, subjects: tuple[str, ...]) -> AsyncIterator[bool]:
    """Reserva a mensagem e protege seus titulares até o worker sair."""
    conn = await asyncio.to_thread(_acquire, message_id, subjects)
    try:
        yield conn is not None
    finally:
        # As travas pertencem à conexão dedicada, liberada pelo NullPool ao sair.
        if conn is not None:
            await asyncio.to_thread(conn.close)


def wait_for_channel_work(conn: Connection, user_id: str) -> None:
    """Espera as gravações do canal ou falha antes de apagar dados do titular."""
    if not user_id.startswith(("slack:", "whatsapp:")):
        return
    previous_timeout = conn.scalar(select(func.current_setting("lock_timeout")))
    conn.execute(select(func.set_config("lock_timeout", ERASE_LOCK_TIMEOUT, True)))
    conn.execute(select(func.pg_advisory_xact_lock(_lock_id("subject", user_id))))
    conn.execute(select(func.set_config("lock_timeout", previous_timeout, True)))
