"""Vínculo da sessão com o titular informado pelo integrador."""

import json
from contextvars import ContextVar
from typing import Annotated

from agno.factory.utils import FactoryPermissionError
from fastapi import HTTPException
from pydantic import StringConstraints, TypeAdapter
from sqlalchemy import Connection, delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.data_subjects import agno_table, subject_hash
from app.db import get_engine
from app.integrations import current_actor
from app.models.integration import IntegrationSession

EndUser = Annotated[
    str, StringConstraints(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.@:+-]+$")
]
end_user_id = TypeAdapter(EndUser)
session_end_user: ContextVar[str | None] = ContextVar("session_end_user", default=None)
END_USER_HEADER = "x-automata-end-user"
UNAVAILABLE = "Sessão indisponível"


def _owner_hash(session_id: str, actor: str, end_user: str | None) -> str:
    return subject_hash(json.dumps([session_id, actor, end_user], ensure_ascii=True))


def bind_integration_session(session_id: str, actor: str, end_user: str | None) -> None:
    """Reserva o vínculo entre réplicas antes de o SDK acessar o histórico."""
    session_hash = subject_hash(session_id)
    owner_hash = _owner_hash(session_id, actor, end_user)
    with Session(get_engine()) as session, session.begin():
        inserted = session.scalar(
            insert(IntegrationSession)
            .values(session_hash=session_hash, owner_hash=owner_hash)
            .on_conflict_do_nothing(index_elements=[IntegrationSession.session_hash])
            .returning(IntegrationSession.session_hash)
        )
        if inserted is None:
            binding = session.get(IntegrationSession, session_hash)
            if binding is None or binding.owner_hash != owner_hash:
                raise FactoryPermissionError(UNAVAILABLE)
        elif end_user is not None:
            # O histórico legado não indica com segurança quem criou a sessão.
            sessions = agno_table(session.connection(), "sessions")
            if sessions is not None:
                existing = session.scalar(
                    sessions.select()
                    .with_only_columns(sessions.c.session_id)
                    .where(sessions.c.session_id == session_id)
                )
                if existing is not None:
                    raise FactoryPermissionError(UNAVAILABLE)


def check_integration_session(session_id: str) -> None:
    """Recusa acesso ao histórico de outro titular em REST e MCP."""
    actor = current_actor.get()
    if actor is None or not actor.startswith("integration:"):
        return
    end_user = session_end_user.get()
    with Session(get_engine()) as session:
        binding = session.get(IntegrationSession, subject_hash(session_id))
        if binding is None:
            if end_user is None:
                return
        elif binding.owner_hash == _owner_hash(session_id, actor, end_user):
            return
    raise HTTPException(status_code=404, detail=UNAVAILABLE)


def forget_integration_sessions(conn: Connection, session_ids: list[str]) -> None:
    """Esquece o vínculo quando o histórico é apagado na mesma transação."""
    if session_ids:
        conn.execute(
            delete(IntegrationSession).where(
                IntegrationSession.session_hash.in_([subject_hash(value) for value in session_ids])
            )
        )
