"""Visitantes do link de teste na retenção e nos pedidos do titular (ADR-0032, ADR-0059).

O titular é `share:<link>:<visitante>`, o mesmo id dos runs. As conversas, o consumo e os
comentários dele já saem pelas regras gerais; aqui fica só o registro do visitante.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, false, func, select, update
from sqlalchemy.orm import Session

from app.db import get_engine
from app.models.share import ShareVisitor


def _is(user_id: str) -> ColumnElement[bool]:
    """Condição do visitante; id fora do formato não é de ninguém."""
    prefix, _, rest = user_id.partition(":")
    link_id, _, visitor_id = rest.partition(":")
    if prefix != "share":
        return false()
    try:
        return and_(ShareVisitor.link_id == UUID(link_id), ShareVisitor.id == UUID(visitor_id))
    except ValueError:
        return false()


def count(session: Session, user_id: str) -> int:
    statement = select(func.count()).select_from(ShareVisitor).where(_is(user_id))
    return int(session.scalar(statement) or 0)


def export(session: Session, user_id: str) -> list[dict[str, Any]]:
    """Quando o visitante entrou e falou por último; a credencial não sai na cópia."""
    return [
        {
            "link_id": str(visitor.link_id),
            "session_id": visitor.session_id,
            "created_at": visitor.created_at.isoformat(),
            "last_seen_at": visitor.last_seen_at.isoformat(),
        }
        for visitor in session.scalars(select(ShareVisitor).where(_is(user_id)))
    ]


def request_cancellation(user_id: str) -> None:
    """Fecha a porta do visitante: a resposta em andamento para antes da exclusão."""
    with Session(get_engine()) as session:
        session.execute(
            update(ShareVisitor).where(_is(user_id)).values(erasing_at=datetime.now(UTC))
        )
        session.commit()


def erase(session: Session, user_id: str) -> int:
    """Apaga o visitante. O que ele gastou e enviou segue contando no limite do link."""
    result = session.execute(delete(ShareVisitor).where(_is(user_id)))
    return int(getattr(result, "rowcount", 0) or 0)


def expire(session: Session, cutoff: datetime) -> int:
    """Retenção: visitante parado há mais que o prazo."""
    result = session.execute(delete(ShareVisitor).where(ShareVisitor.last_seen_at < cutoff))
    return int(getattr(result, "rowcount", 0) or 0)
