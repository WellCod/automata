"""Sessões do chat do site na retenção e nos pedidos do titular (ADR-0032, ADR-0060).

O titular é o `user_id` da sessão, o mesmo dos runs. As mensagens saem com as dos outros
canais; aqui fica só o registro de cada sessão.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.db import get_engine
from app.models.widget import WidgetVisitor


def count(session: Session, user_id: str) -> int:
    statement = (
        select(func.count()).select_from(WidgetVisitor).where(WidgetVisitor.user_id == user_id)
    )
    return int(session.scalar(statement) or 0)


def export(session: Session, user_id: str) -> list[dict[str, Any]]:
    """Quando cada sessão abriu e foi usada; a credencial não sai na cópia."""
    return [
        {
            "channel_id": str(visitor.channel_id),
            "identified": visitor.identified,
            "created_at": visitor.created_at.isoformat(),
            "last_seen_at": visitor.last_seen_at.isoformat(),
        }
        for visitor in session.scalars(
            select(WidgetVisitor).where(WidgetVisitor.user_id == user_id)
        )
    ]


def request_cancellation(user_id: str) -> None:
    """Fecha as sessões antes da exclusão, para nenhuma página continuar conversando."""
    with Session(get_engine()) as session:
        session.execute(
            update(WidgetVisitor)
            .where(WidgetVisitor.user_id == user_id)
            .values(ended_at=datetime.now(UTC))
        )
        session.commit()


def erase(session: Session, user_id: str) -> int:
    result = session.execute(delete(WidgetVisitor).where(WidgetVisitor.user_id == user_id))
    return int(getattr(result, "rowcount", 0) or 0)


def expire(session: Session, cutoff: datetime) -> int:
    """Retenção: sessão parada há mais que o prazo."""
    result = session.execute(delete(WidgetVisitor).where(WidgetVisitor.last_seen_at < cutoff))
    return int(getattr(result, "rowcount", 0) or 0)
