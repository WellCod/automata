"""Exclusão do titular e run em andamento não se cruzam (auditoria de 2026-12-28).

O run lê o histórico no começo e grava conversa, consumo e registro no fim. Uma exclusão que
passasse no meio dele terminava como feita, e os dados voltavam logo depois. Cada run da API
segura por isso a trava compartilhada do titular, a mesma dos canais, e a exclusão espera por
ela. Os runs dos canais e do link de teste já entram com a trava, e as etapas de um workflow
usam a do workflow.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Lock
from typing import Any

from agno.run.background import _background_tasks as agno_tasks
from agno.run.cancel import acancel_run
from fastapi import HTTPException
from sqlalchemy import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.channels import locks
from app.db import get_engine

logger = logging.getLogger(__name__)

ERASING = "A exclusão dos dados desta pessoa está em andamento. Tente de novo quando ela terminar."
# quanto a trava espera o que o run cancelado ainda está gravando fora da tarefa dele
LATE_WRITES_TIMEOUT_S = 30

# pessoa do run de integração, dada pela factory: na fila não há token nem cabeçalho
run_end_user: ContextVar[str | None] = ContextVar("run_end_user", default=None)


def subjects_of(user_id: str | None, session_id: str | None = None) -> frozenset[str]:
    """Titulares do run. Na integração, a própria e a pessoa que ela informou.

    A conversa entra junto: quem aprova a retomada de um run pausado é outra pessoa, e o id do
    usuário final de uma integração não fica guardado em claro para a trava dele.
    """
    subjects = {locks.session_subject(session_id)} if session_id else set()
    if user_id:
        subjects.add(user_id)
        end_user = run_end_user.get()
        if end_user and user_id.startswith("integration:"):
            subjects.add(f"{user_id}:{end_user}")
    return frozenset(subjects)


class _SharedLocks:
    """Travas compartilhadas de todos os runs do processo numa conexão só.

    Uma conexão por run esgotaria o Postgres com muitos streams abertos. O Postgres conta
    quantas vezes a mesma sessão pegou cada trava, então dois runs da mesma pessoa somam. Sem
    nenhum run a conexão é fechada.
    """

    def __init__(self) -> None:
        self._mutex = Lock()
        self._conn: Connection | None = None
        self._held: dict[str, int] = {}

    def acquire(self, subjects: Iterable[str]) -> bool:
        """Pega as travas; False quando uma delas está com a exclusão."""
        with self._mutex:
            try:
                return self._take(sorted(subjects))
            except DBAPIError:
                # a conexão caiu, e as travas dos outros runs com ela: refaz numa nova
                self._reconnect()
                return self._take(sorted(subjects))

    def release(self, subjects: Iterable[str]) -> None:
        with self._mutex:
            for subject in subjects:
                self._drop(subject)

    def _connection(self) -> Connection:
        if self._conn is None:
            self._conn = locks.open_connection()
        return self._conn

    def _take(self, subjects: list[str]) -> bool:
        taken: list[str] = []
        for subject in subjects:
            if not locks.try_share(self._connection(), subject):
                for previous in taken:
                    self._drop(previous)
                self._close_if_idle()
                return False
            self._held[subject] = self._held.get(subject, 0) + 1
            taken.append(subject)
        return True

    def _drop(self, subject: str) -> None:
        left = self._held.get(subject, 0) - 1
        if left > 0:
            self._held[subject] = left
        else:
            self._held.pop(subject, None)
        if self._conn is not None:
            try:
                locks.unshare(self._conn, subject)
            except DBAPIError:
                # a próxima aquisição abre outra conexão e refaz as que ainda valem
                self._discard()
        self._close_if_idle()

    def _reconnect(self) -> None:
        self._discard()
        for subject, times in self._held.items():
            for _ in range(times):
                if not locks.try_share(self._connection(), subject):
                    logger.warning("trava de titular perdida na queda da conexão")
                    break

    def _close_if_idle(self) -> None:
        if not self._held:
            self._discard()

    def _discard(self) -> None:
        if self._conn is not None:
            conn, self._conn = self._conn, None
            conn.invalidate()
            conn.close()


_locks = _SharedLocks()


@dataclass(frozen=True)
class _Active:
    """Run em andamento neste processo, com o event loop em que ele roda."""

    run_id: str
    loop: asyncio.AbstractEventLoop


_active: dict[str, set[_Active]] = {}
_active_mutex = Lock()
# gravações que o run cancelado deixou em outra thread
_late_writes: set[asyncio.Future[Any]] = set()
_releases: set[asyncio.Task[None]] = set()


def active_runs(subject: str) -> list[str]:
    """Runs do titular em andamento neste processo."""
    with _active_mutex:
        return [run.run_id for run in _active.get(subject, ())]


def request_cancellation(subject: str) -> None:
    """Pede o fim dos runs do titular neste processo, para a exclusão não esperar por eles.

    Em outra réplica o run segue até o fim, e a exclusão espera a trava dele.
    """
    with _active_mutex:
        running = list(_active.get(subject, ()))
    for run in running:
        try:
            asyncio.run_coroutine_threadsafe(acancel_run(run.run_id), run.loop)
        except RuntimeError:
            # o event loop daquele run já fechou: não há o que cancelar
            continue


def add_late_write(write: asyncio.Future[Any]) -> None:
    """Registra uma gravação que continua depois de o run ser cancelado."""
    _late_writes.add(write)
    write.add_done_callback(_late_writes.discard)


def _erasing(subjects: frozenset[str]) -> bool:
    from app.data_subjects import erase_in_progress

    with Session(get_engine()) as session:
        return any(erase_in_progress(session, subject) for subject in sorted(subjects))


def _enter(subjects: frozenset[str]) -> bool:
    if not _locks.acquire(subjects):
        return False
    # o pedido é gravado antes de a exclusão pedir a trava dela: com a nossa na mão, ou ele já
    # aparece aqui, ou a exclusão que vier vai esperar este run
    try:
        erasing = _erasing(subjects)
    except BaseException:
        _locks.release(subjects)
        raise
    if erasing:
        _locks.release(subjects)
    return not erasing


@dataclass
class RunHold:
    """Trava dos titulares e registro do run enquanto ele roda."""

    subjects: frozenset[str]
    run_id: str | None
    # o que este run pegou; o resto já é de quem o chamou (canal, link de teste, workflow)
    _taken: frozenset[str] = frozenset()
    _outer: frozenset[str] = frozenset()
    _entry: _Active | None = None
    _agno_tasks_before: set[Any] = field(default_factory=set)

    async def enter(self) -> bool:
        """False quando a exclusão de um dos titulares já começou."""
        self._outer = locks.held_subjects.get()
        missing = self.subjects - self._outer
        if missing:
            worker = asyncio.ensure_future(asyncio.to_thread(_enter, missing))
            try:
                entered = await asyncio.shield(worker)
            except asyncio.CancelledError:
                # a thread segue sem ninguém para soltar o que ela pegar
                if await worker:
                    await asyncio.to_thread(_locks.release, missing)
                raise
            if not entered:
                return False
        self._taken = missing
        locks.held_subjects.set(self._outer | self.subjects)
        self._agno_tasks_before = set(agno_tasks)
        if self.run_id:
            self._entry = _Active(self.run_id, asyncio.get_running_loop())
            with _active_mutex:
                for subject in self.subjects:
                    _active.setdefault(subject, set()).add(self._entry)
        return True

    async def leave(self) -> None:
        """Solta tudo ao fim normal, quando o run já gravou o que tinha."""
        self._forget()
        if self._taken:
            await asyncio.to_thread(_locks.release, self._taken)

    def leave_later(self) -> None:
        """Solta depois das gravações tardias: cancelado, o run ainda grava em outra tarefa."""
        self._forget()
        if not self._taken:
            return
        late = {*_late_writes, *(set(agno_tasks) - self._agno_tasks_before)}
        task = asyncio.get_running_loop().create_task(self._release_after(late))
        _releases.add(task)
        task.add_done_callback(_releases.discard)

    async def _release_after(self, late: set[Any]) -> None:
        try:
            if late:
                await asyncio.wait(late, timeout=LATE_WRITES_TIMEOUT_S)
        finally:
            # síncrono: no desligamento da API não dá para contar com outra thread
            _locks.release(self._taken)

    def _forget(self) -> None:
        # sem token: o gerador pode ser fechado em outro contexto
        locks.held_subjects.set(self._outer)
        if self._entry is None:
            return
        with _active_mutex:
            for subject in self.subjects:
                running = _active.get(subject, set())
                running.discard(self._entry)
                if not running:
                    _active.pop(subject, None)


async def guarded_output(raw: Any, tracked: Any, subjects: frozenset[str], run_id: str) -> Any:
    """Aguarda o run com a trava na mão. `raw` é a corrotina do Agno dentro de `tracked`."""
    hold = RunHold(subjects, run_id)
    try:
        entered = await hold.enter()
    except BaseException:
        tracked.close()
        raw.close()
        raise
    if not entered:
        tracked.close()
        raw.close()
        raise HTTPException(status_code=409, detail=ERASING)
    try:
        output = await tracked
    except asyncio.CancelledError:
        hold.leave_later()
        raise
    except BaseException:
        await hold.leave()
        raise
    await hold.leave()
    return output


async def guarded_stream(
    raw: Any, tracked: Any, subjects: frozenset[str], run_id: str, refusal: Any
) -> AsyncIterator[Any]:
    """Repassa o stream com a trava na mão; `refusal` monta o evento da recusa."""
    hold = RunHold(subjects, run_id)
    if not await hold.enter():
        await tracked.aclose()
        await raw.aclose()
        yield refusal(ERASING)
        return
    try:
        async for event in tracked:
            yield event
    except asyncio.CancelledError, GeneratorExit:
        # fecha aqui, e não na coleta de lixo: é ao fechar que o Agno agenda a última gravação
        await tracked.aclose()
        await raw.aclose()
        hold.leave_later()
        raise
    except BaseException:
        await hold.leave()
        raise
    await hold.leave()
