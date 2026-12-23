"""Canais que pararam de conseguir enviar: o cliente fica sem resposta e ninguém vê."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import Session

from app.channels.providers import WINDOW_CLOSED
from app.models.channel import Channel, ChannelMessage


@dataclass(frozen=True)
class FailingChannel:
    channel_id: UUID
    config_id: UUID
    name: str
    failures: int
    last_failure_at: datetime
    last_error: str | None


def failing_channels(
    session: Session, since: datetime, min_failures: int = 1
) -> list[FailingChannel]:
    """Canais ligados com envios recusados desde o último aceito, do mais recente ao mais antigo.

    A janela de 24 horas do WhatsApp fica de fora: é regra da conversa, não defeito do canal.
    """
    last_sent = (
        select(ChannelMessage.channel_id, func.max(ChannelMessage.created_at).label("sent_at"))
        .where(
            ChannelMessage.direction == "out",
            ChannelMessage.status == "sent",
            ChannelMessage.created_at >= since,
        )
        .group_by(ChannelMessage.channel_id)
        .subquery()
    )
    failures = func.count(ChannelMessage.id)
    last_failure = func.max(ChannelMessage.created_at)
    rows = session.execute(
        select(
            Channel.id,
            Channel.config_id,
            Channel.name,
            failures,
            last_failure,
            func.array_agg(
                aggregate_order_by(ChannelMessage.error, ChannelMessage.created_at.desc())
            ),
        )
        .join(ChannelMessage, ChannelMessage.channel_id == Channel.id)
        .outerjoin(last_sent, last_sent.c.channel_id == Channel.id)
        .where(
            Channel.enabled,
            ChannelMessage.direction == "out",
            ChannelMessage.status == "failed",
            ChannelMessage.created_at >= since,
            # modelo pausado ou contato que não aceita marketing também não é defeito do canal
            ChannelMessage.meta["template"].astext.is_(None),
            func.coalesce(ChannelMessage.error, "").not_like(f"%{WINDOW_CLOSED}"),
            (last_sent.c.sent_at.is_(None)) | (ChannelMessage.created_at > last_sent.c.sent_at),
        )
        .group_by(Channel.id)
        .having(failures >= min_failures)
        .order_by(last_failure.desc())
    )
    return [
        FailingChannel(channel_id, config_id, name, count, failed_at, errors[0])
        for channel_id, config_id, name, count, failed_at, errors in rows
    ]
