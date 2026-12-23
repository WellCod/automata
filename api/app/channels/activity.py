"""Dias de conversa por canal, para os resultados saberem o que o agente resolveu sozinho."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.channel import Channel
from app.models.channel_activity import ChannelActivity


def record(session: Session, conversation_id: UUID, channel_id: UUID, *, handed_off: bool) -> None:
    """Marca hoje como dia de conversa; quem confirma a transação é quem chama.

    O atendente num dia vale para o dia inteiro: devolver ao agente não apaga a passagem.
    """
    today = datetime.now(UTC).date()
    row = select(
        literal(conversation_id),
        literal(today),
        Channel.config_id,
        Channel.id,
        literal(handed_off),
    ).where(Channel.id == channel_id)
    statement = insert(ChannelActivity).from_select(
        ["session_id", "day", "config_id", "channel_id", "handed_off"], row
    )
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["session_id", "day", "config_id"],
            set_={"handed_off": ChannelActivity.handed_off | statement.excluded.handed_off},
        )
    )
