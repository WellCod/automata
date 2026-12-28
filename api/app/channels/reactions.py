"""Reação numa resposta do agente vira avaliação (ADR-0054).

A reação não é mensagem: não entra na conversa, não chega ao agente e não gasta modelo.
"""

import logging
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import feedback
from app.channels import identity, providers
from app.db import get_engine
from app.models.channel import Channel, ChannelConversation, ChannelMessage
from app.models.feedback import RunFeedback

logger = logging.getLogger(__name__)


def _rated_run_id(session: Session, channel: Channel, reaction: providers.Reaction) -> str | None:
    """Run da resposta que recebeu a reação; None quando a mensagem não é deste canal."""
    row = session.execute(
        select(ChannelMessage.run_id, ChannelConversation.external_id)
        .join(ChannelConversation, ChannelConversation.id == ChannelMessage.conversation_id)
        .where(
            ChannelMessage.channel_id == channel.id,
            ChannelMessage.external_id == f"out:{reaction.message_id}",
        )
    ).first()
    if row is None:
        return None
    # o `ts` do Slack só é único dentro do canal dele
    if reaction.room is not None and row.external_id.partition(":")[0] != reaction.room:
        return None
    return str(row.run_id) if row.run_id else None


def apply(channel_id: UUID, reactions: Sequence[providers.Reaction]) -> None:
    """Grava as reações de quem fez a pergunta; as outras são ignoradas."""
    with Session(get_engine()) as session:
        channel = session.get(Channel, channel_id)
        if channel is None or not channel.enabled:
            return
        for reaction in reactions:
            run_id = _rated_run_id(session, channel, reaction)
            run = feedback.rateable_run(session, run_id) if run_id else None
            sender = reaction.sender
            if channel.kind == "whatsapp":
                sender = identity.person_of(session, reaction.phone, reaction.bsuid) or sender
            person = providers.user_id(channel.kind, sender)
            # numa thread do Slack, outra pessoa do canal não avalia por quem perguntou
            if run is None or run.user_id != person:
                continue
            try:
                feedback.save(
                    session,
                    run,
                    rated_by=person,
                    own=True,
                    source="channel",
                    verdict=feedback.Verdict(reaction.rating),
                    event_at=reaction.at,
                    # no Slack as reações convivem: retirar uma só desfaz a nota que ela deu
                    replaces=RunFeedback.rating == reaction.undoes if reaction.undoes else None,
                )
            except feedback.SubjectBeingErased:
                logger.info("canal: reação de titular em exclusão ignorada")
            # cada reação na própria transação: a trava do titular não fica presa às outras
            session.commit()
