"""A conversa do chat do site como o visitante a vê (ADR-0060)."""

from typing import Literal

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app import feedback
from app.channels import service
from app.models.channel import ChannelConversation, ChannelMessage
from app.models.feedback import RunFeedback
from app.models.widget import WidgetVisitor
from app.schemas.widget import WebSettings, WidgetConversation, WidgetMessage

# mensagens que a página carrega; o começo de uma conversa longa fica de fora
MAX_MESSAGES = 100
# mensagem do visitante que o agente ainda vai responder
_IN_PROGRESS = frozenset({"received", service.PROCESSING, service.RETRYING, service.TRANSCRIBING})


def conversation_key(visitor: WidgetVisitor) -> str:
    """Uma conversa por pessoa no canal: a identificada continua a dela em outro aparelho."""
    return visitor.user_id.split(":", 1)[1]


def _conversation(session: Session, visitor: WidgetVisitor) -> ChannelConversation | None:
    return session.scalars(
        select(ChannelConversation).where(
            ChannelConversation.channel_id == visitor.channel_id,
            ChannelConversation.external_id == conversation_key(visitor),
        )
    ).first()


def _author(message: ChannelMessage) -> Literal["visitor", "assistant", "attendant", "system"]:
    if message.direction == "in":
        return "visitor"
    if message.author.startswith("attendant:"):
        # sem nome nem e-mail de quem atende
        return "attendant"
    return "assistant" if message.author == "agent" else "system"


def view(session: Session, settings: WebSettings, visitor: WidgetVisitor) -> WidgetConversation:
    """Últimas mensagens da conversa. A resposta retida para o atendente não aparece."""
    conversation = _conversation(session, visitor)
    messages: list[ChannelMessage] = []
    ratings: dict[str, feedback.Rating | None] = {}
    if conversation is not None:
        newest_first = session.scalars(
            select(ChannelMessage)
            .where(
                ChannelMessage.conversation_id == conversation.id,
                (ChannelMessage.direction == "in") | (ChannelMessage.status == "sent"),
            )
            .order_by(desc(ChannelMessage.created_at), desc(ChannelMessage.id))
            .limit(MAX_MESSAGES)
        ).all()
        messages = list(reversed(newest_first))
        run_ids = [message.run_id for message in messages if message.run_id]
        for run_id, rating in session.execute(
            select(RunFeedback.run_id, RunFeedback.rating).where(
                RunFeedback.run_id.in_(run_ids), RunFeedback.rated_by == visitor.user_id
            )
        ):
            ratings[run_id] = rating
    status = conversation.status if conversation is not None else "bot"
    return WidgetConversation(
        code=visitor.user_id,
        identified=visitor.identified,
        greeting=settings.greeting,
        status=status,
        waiting=status == "bot"
        and any(
            message.direction == "in" and message.status in _IN_PROGRESS for message in messages
        ),
        messages=[
            WidgetMessage(
                id=message.id,
                author=_author(message),
                text=message.text,
                created_at=message.created_at,
                can_rate=message.author == "agent" and message.run_id is not None,
                rating=ratings.get(message.run_id) if message.run_id else None,
            )
            for message in messages
        ],
    )


def rated_run_id(session: Session, visitor: WidgetVisitor, message_id: object) -> str | None:
    """Run da resposta avaliada, só se ela estiver na conversa do próprio visitante."""
    conversation = _conversation(session, visitor)
    if conversation is None:
        return None
    return session.scalar(
        select(ChannelMessage.run_id).where(
            ChannelMessage.id == message_id,
            ChannelMessage.conversation_id == conversation.id,
            ChannelMessage.author == "agent",
            ChannelMessage.status == "sent",
        )
    )
