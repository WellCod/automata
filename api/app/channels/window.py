"""Janela de 24 horas do WhatsApp: depois dela, só modelo de mensagem aprovado (ADR-0061)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.channels.providers import WINDOW_CLOSED
from app.models.channel import ChannelMessage

WINDOW = timedelta(hours=24)
CLOSED_MESSAGE = (
    "A janela de 24 horas do WhatsApp fechou: a Meta só aceita um modelo de mensagem aprovado "
    "até a pessoa escrever de novo."
)


def last_inbound(session: Session, conversation_id: UUID) -> ChannelMessage | None:
    """Última mensagem da pessoa na conversa."""
    return session.scalars(
        select(ChannelMessage)
        .where(ChannelMessage.conversation_id == conversation_id, ChannelMessage.direction == "in")
        .order_by(ChannelMessage.created_at.desc())
        .limit(1)
    ).first()


def closes_at(session: Session, conversation_id: UUID) -> datetime | None:
    """Fim da janela; None quando ela está fechada, e nunca um horário passado.

    Conta da hora em que a pessoa mandou, e não da chegada do webhook. A recusa da Meta por
    janela vale mais que a conta: fecha até a próxima mensagem da pessoa.
    """
    message = last_inbound(session, conversation_id)
    if message is None:
        return None
    started = message.created_at
    sent_at = (message.meta or {}).get("sent_at")
    if sent_at is not None:
        started = min(started, datetime.fromtimestamp(float(sent_at), UTC))
    if started + WINDOW <= datetime.now(UTC):
        return None
    refused = session.scalar(
        select(ChannelMessage.id)
        .where(
            ChannelMessage.conversation_id == conversation_id,
            ChannelMessage.direction == "out",
            ChannelMessage.created_at > message.created_at,
            ChannelMessage.error.endswith(WINDOW_CLOSED, autoescape=True),
        )
        .limit(1)
    )
    return None if refused is not None else started + WINDOW
