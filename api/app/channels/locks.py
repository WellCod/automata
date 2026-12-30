"""Travas distribuídas entre a execução dos agentes e a exclusão do titular."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from functools import lru_cache
from hashlib import sha256
from uuid import UUID

from sqlalchemy import URL, Connection, Engine, create_engine, func, select
from sqlalchemy.pool import NullPool

from app.db import get_engine

ERASE_LOCK_TIMEOUT = "120s"

# titulares que esta tarefa já protege: o run dentro dela não pega a trava de novo
held_subjects: ContextVar[frozenset[str]] = ContextVar("held_subjects", default=frozenset())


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


def open_connection() -> Connection:
    """Conexão fora do pool, sem transação aberta, para guardar travas por muito tempo."""
    engine = _lock_engine(get_engine().url).execution_options(isolation_level="AUTOCOMMIT")
    return engine.connect()


def try_share(conn: Connection, subject: str) -> bool:
    """Trava compartilhada do titular nesta conexão; False quando a exclusão está com ela."""
    lock_id = _lock_id("subject", subject)
    return bool(conn.scalar(select(func.pg_try_advisory_lock_shared(lock_id))))


def unshare(conn: Connection, subject: str) -> None:
    """Devolve uma das vezes em que `try_share` pegou a trava."""
    conn.execute(select(func.pg_advisory_unlock_shared(_lock_id("subject", subject))))


def session_subject(session_id: str) -> str:
    """Chave da conversa entre os titulares: a exclusão espera a retomada de um run pausado."""
    return f"session:{session_id}"


def _acquire(
    conversation_id: UUID | None, message_ids: tuple[UUID, ...], subjects: tuple[str, ...]
) -> Connection | None:
    conn = _lock_engine(get_engine().url).connect()
    # a conversa primeiro: duas mensagens da mesma pessoa nunca rodam ao mesmo tempo
    exclusive = [
        *([_lock_id("conversation", str(conversation_id))] if conversation_id else []),
        *(message_lock_id(message_id) for message_id in message_ids),
    ]
    try:
        if all(
            conn.scalar(select(func.pg_try_advisory_lock(lock_id))) for lock_id in exclusive
        ) and all(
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
async def claim(
    conversation_id: UUID | None, message_ids: tuple[UUID, ...], subjects: tuple[str, ...]
) -> AsyncIterator[bool]:
    """Reserva a conversa e as mensagens e protege os titulares até o worker sair.

    Sem `conversation_id`, só as mensagens: a transcrição não disputa com a resposta que o
    agente já está dando.

    A trava é da conexão: se o processo cair, o Postgres a solta na hora. O número de
    conexões é limitado por `CHANNEL_MAX_CONCURRENT`.
    """
    conn = await asyncio.to_thread(_acquire, conversation_id, message_ids, subjects)
    outer = held_subjects.get()
    if conn is not None:
        held_subjects.set(outer | frozenset(subjects))
    try:
        yield conn is not None
    finally:
        held_subjects.set(outer)
        # As travas pertencem à conexão dedicada, liberada pelo NullPool ao sair.
        if conn is not None:
            await asyncio.to_thread(conn.close)


@contextmanager
def hold_subject(user_id: str) -> Iterator[bool]:
    """Segura a exclusão do titular durante um envio; False quando ela já começou."""
    conn = _acquire(None, (), (user_id,))
    try:
        yield conn is not None
    finally:
        if conn is not None:
            conn.close()


def wait_for_channel_work(conn: Connection, *subjects: str) -> None:
    """Espera os runs e envios do titular, ou falha, antes de apagar os dados dele."""
    previous_timeout = conn.scalar(select(func.current_setting("lock_timeout")))
    conn.execute(select(func.set_config("lock_timeout", ERASE_LOCK_TIMEOUT, True)))
    for subject in sorted(subjects):
        conn.execute(select(func.pg_advisory_xact_lock(_lock_id("subject", subject))))
    conn.execute(select(func.set_config("lock_timeout", previous_timeout, True)))
