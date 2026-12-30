"""Conversas dos canais nos pedidos do titular (ADR-0032, ADR-0044).

O `user_id` da conversa é `whatsapp:<número ou id da Meta>` ou `slack:<usuário>`, o mesmo
dos runs.
"""

from typing import Any

from sqlalchemy import String, and_, cast, delete, exists, func, or_, select
from sqlalchemy.orm import Session

from app.models.channel import ChannelConversation, ChannelMessage
from app.models.integration import IntegrationDelivery


def _messages_of(user_id: str) -> Any:
    sender = ChannelMessage.meta["sender"].astext
    return or_(
        sender == user_id,
        and_(sender.is_(None), ChannelConversation.user_id == user_id),
    )


def count(session: Session, user_id: str) -> int:
    """Mensagens de canal guardadas do titular."""
    return int(
        session.scalar(
            select(func.count(ChannelMessage.id))
            .join(ChannelConversation, ChannelConversation.id == ChannelMessage.conversation_id)
            .where(_messages_of(user_id))
        )
        or 0
    )


def export(session: Session, user_id: str) -> list[dict[str, Any]]:
    """Conversas do titular com as mensagens em ordem, para o arquivo de exportação."""
    exported: list[dict[str, Any]] = []
    conversations = session.scalars(
        select(ChannelConversation)
        .join(ChannelMessage, ChannelMessage.conversation_id == ChannelConversation.id)
        .where(_messages_of(user_id))
        .distinct()
    )
    for conversation in conversations:
        messages = session.scalars(
            select(ChannelMessage)
            .join(ChannelConversation, ChannelConversation.id == ChannelMessage.conversation_id)
            .where(ChannelConversation.id == conversation.id, _messages_of(user_id))
            .order_by(ChannelMessage.created_at)
        )
        exported.append(
            {
                "conversation_id": str(conversation.id),
                "channel_id": str(conversation.channel_id),
                "status": conversation.status,
                "created_at": conversation.created_at.isoformat(),
                "messages": [
                    {
                        "direction": message.direction,
                        "author": message.author,
                        "text": message.text,
                        "status": message.status,
                        "created_at": message.created_at.isoformat(),
                    }
                    for message in messages
                ],
            }
        )
    return exported


def _leave_shared_threads(session: Session, user_id: str) -> None:
    """Tira o titular das threads do Slack em que outras pessoas também falaram.

    Só o Slack junta várias pessoas numa conversa. As mensagens dos outros ficam, e o
    pseudônimo entra no lugar de quem abriu a thread. A que ficou sem ninguém sai inteira.
    """
    from app.data_subjects import pseudonym

    if not user_id.startswith("slack:"):
        return
    sender = ChannelMessage.meta["sender"].astext
    of_conversation = ChannelMessage.conversation_id == ChannelConversation.id
    spoke = exists().where(of_conversation, sender == user_id)
    others = exists().where(of_conversation, sender != user_id)
    shared = session.scalars(
        select(ChannelConversation).where(ChannelConversation.user_id == user_id, others)
    ).all()
    abandoned = session.scalars(
        select(ChannelConversation.id).where(
            ChannelConversation.user_id.startswith("apagado:"), spoke, ~others
        )
    ).all()
    for conversation in shared:
        session.execute(
            delete(ChannelMessage).where(
                ChannelMessage.conversation_id == conversation.id,
                or_(sender == user_id, sender.is_(None)),
            )
        )
        conversation.user_id = pseudonym(user_id)
        # o motivo da passagem pode citar o que a pessoa disse
        conversation.handoff_reason = None
    session.execute(delete(ChannelConversation).where(ChannelConversation.id.in_(abandoned)))
    session.flush()


def erase(session: Session, user_id: str) -> int:
    """Apaga as conversas do titular; as mensagens saem em cascata."""
    _leave_shared_threads(session, user_id)
    # o evento da passagem para atendente cita a conversa (ADR-0057)
    conversation_ids = select(cast(ChannelConversation.id, String)).where(
        ChannelConversation.user_id == user_id
    )
    session.execute(
        delete(IntegrationDelivery)
        .where(IntegrationDelivery.session_id.in_(conversation_ids))
        .execution_options(synchronize_session=False)
    )
    session.execute(delete(ChannelMessage).where(ChannelMessage.meta["sender"].astext == user_id))
    result = session.execute(
        delete(ChannelConversation).where(ChannelConversation.user_id == user_id)
    )
    return int(getattr(result, "rowcount", 0) or 0)
