"""Vínculo da sessão com o titular informado pelo integrador."""

import json
from contextvars import ContextVar
from typing import Annotated, Any

from agno.factory.utils import FactoryPermissionError
from fastapi import HTTPException
from pydantic import StringConstraints, TypeAdapter
from sqlalchemy import Connection, Select, Table, delete, func, select, union
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.data_subjects import agno_table, erase_in_progress, subject_hash
from app.db import get_engine, one_of
from app.integrations import current_actor
from app.models.integration import IntegrationSession
from app.models.knowledge_usage import KnowledgeGap
from app.models.run import AgentRun

EndUser = Annotated[
    str, StringConstraints(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.@:+-]+$")
]
end_user_id = TypeAdapter(EndUser)
session_end_user: ContextVar[str | None] = ContextVar("session_end_user", default=None)
END_USER_HEADER = "x-automata-end-user"
UNAVAILABLE = "Sessão indisponível"


def _owner_hash(session_id: str, actor: str, end_user: str | None) -> str:
    return subject_hash(json.dumps([session_id, actor, end_user], ensure_ascii=True))


def split_integration_subject(user_id: str) -> tuple[str, str] | None:
    """Separa a integração e o usuário final sem alterar identificadores que contêm dois-pontos."""
    if user_id.startswith("integration:"):
        integration_id, _, end_user = user_id.removeprefix("integration:").partition(":")
        if integration_id and end_user:
            return f"integration:{integration_id}", end_user
    return None


def bound_integration_session_ids(
    conn: Connection, sessions: Table | None, actor: str, end_user: str
) -> list[str]:
    """Seleciona sessões cujo vínculo existente identifica o titular solicitado.

    O vínculo só guarda o hash da sessão. O id em claro vem do Agno e também dos registros da
    API, que ficam quando a conversa é apagada pela rota de sessões do AgentOS.
    """
    sources: list[Select[tuple[Any]]] = [
        select(AgentRun.session_id.label("session_id")).where(AgentRun.user_id == actor),
        select(KnowledgeGap.session_id).where(KnowledgeGap.user_id == actor),
    ]
    if sessions is not None:
        sources.append(select(sessions.c.session_id).where(sessions.c.user_id == actor))
    known = union(*sources).subquery()
    session_hash = func.encode(func.sha256(func.convert_to(known.c.session_id, "UTF8")), "hex")
    rows = conn.execute(
        select(known.c.session_id, IntegrationSession.owner_hash).join(
            IntegrationSession, IntegrationSession.session_hash == session_hash
        )
    )
    return [
        session_id
        for session_id, owner_hash in rows
        if owner_hash == _owner_hash(session_id, actor, end_user)
    ]


def bind_integration_session(session_id: str, actor: str, end_user: str | None) -> None:
    """Reserva o vínculo entre réplicas antes de o SDK acessar o histórico."""
    session_hash = subject_hash(session_id)
    owner_hash = _owner_hash(session_id, actor, end_user)
    with Session(get_engine()) as session, session.begin():
        if end_user is not None and erase_in_progress(session, f"{actor}:{end_user}"):
            raise FactoryPermissionError(UNAVAILABLE)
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


def owns_session(
    session: Session, session_id: str | None, actor: str, end_user: str | None
) -> bool:
    """Se a conversa é daquela integração e daquele usuário final.

    Conversa sem vínculo gravado é de antes dele: só serve ao pedido sem usuário final.
    """
    binding = session.get(IntegrationSession, subject_hash(session_id)) if session_id else None
    if binding is None or session_id is None:
        return end_user is None
    return binding.owner_hash == _owner_hash(session_id, actor, end_user)


def check_integration_session(session_id: str) -> None:
    """Recusa acesso ao histórico de outro titular em REST e MCP."""
    actor = current_actor.get()
    if actor is None or not actor.startswith("integration:"):
        return
    end_user = session_end_user.get()
    with Session(get_engine()) as session:
        if owns_session(session, session_id, actor, end_user):
            return
    raise HTTPException(status_code=404, detail=UNAVAILABLE)


def forget_integration_sessions(conn: Connection, session_ids: list[str]) -> None:
    """Esquece o vínculo quando o histórico é apagado na mesma transação."""
    if session_ids:
        conn.execute(
            delete(IntegrationSession).where(
                one_of(
                    IntegrationSession.session_hash,
                    [subject_hash(value) for value in session_ids],
                )
            )
        )
