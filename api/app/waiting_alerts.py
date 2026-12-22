"""Aviso de quem está esperando uma pessoa: aprovação pendente ou conversa de canal (ADR-0049).

Passado `PENDING_ALERT_MINUTES`, sai um aviso por pendência. O corpo leva o nome do agente ou
do canal e o tempo de espera, nunca quem pediu, os argumentos da tool ou a mensagem.
"""

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.channel import Channel, ChannelConversation, ChannelMessage
from app.models.config import AgentConfig
from app.repositories.run import RunRepository

APPROVAL_WAITING = "approval.waiting"
CONVERSATION_WAITING = "conversation.waiting"


@dataclass(frozen=True)
class _Waiting:
    """Uma pendência: `key` muda quando a espera é outra, mesmo no mesmo run ou conversa."""

    config_id: UUID
    key: str
    since: datetime
    subject: str
    data: dict[str, Any]


def _paused_at(pendings: list[dict[str, Any]], fallback: datetime) -> datetime:
    """Início da pausa; pendência gravada antes de existir `paused_at` usa o do run."""
    raw = pendings[-1].get("paused_at")
    return datetime.fromisoformat(raw) if raw else fallback


def _approvals(session: Session) -> list[_Waiting]:
    """Runs pausados à espera de decisão, com a chamada ou a etapa na chave."""
    waiting: list[_Waiting] = []
    for run in RunRepository(session).list_paused():
        pendings = run.pending_tools or run.pending_steps or []
        config = session.get(AgentConfig, run.agent_config_id)
        if config is None or not pendings:
            continue
        # o mesmo run pode pausar de novo: outra chamada, outra etapa ou outra tentativa
        calls = [
            f"{item.get('tool_call_id') or item.get('step_id')}:{item.get('retry_count', 0)}"
            for item in pendings
        ]
        waiting.append(
            _Waiting(
                config_id=config.id,
                key="|".join([str(run.run_id), *sorted(calls)]),
                since=_paused_at(pendings, run.created_at),
                subject=f"Aprovação de {config.name} espera uma decisão",
                data={
                    "config_id": str(config.id),
                    "config_name": config.name,
                    "run_id": run.run_id,
                },
            )
        )
    return waiting


def _conversations(session: Session, limit: datetime) -> list[_Waiting]:
    """Conversas com atendente em que o cliente escreveu, ou foi passado, e ninguém respondeu.

    A espera começa na primeira mensagem depois da última resposta que saiu. O aviso de
    passagem (autor `system`) conta como início: quando o próprio agente passa a conversa, a
    resposta dele vem depois da mensagem do cliente.
    """
    answered = (
        select(
            ChannelMessage.conversation_id,
            func.max(ChannelMessage.created_at).label("last_answer"),
        )
        .where(
            ChannelMessage.status == "sent",
            or_(ChannelMessage.author == "agent", ChannelMessage.author.like("attendant:%")),
        )
        .group_by(ChannelMessage.conversation_id)
        .subquery()
    )
    since = func.min(ChannelMessage.created_at)
    rows = session.execute(
        select(ChannelConversation.id, Channel.name, Channel.config_id, since)
        .join(Channel, Channel.id == ChannelConversation.channel_id)
        .join(ChannelMessage, ChannelMessage.conversation_id == ChannelConversation.id)
        .outerjoin(answered, answered.c.conversation_id == ChannelConversation.id)
        .where(
            ChannelConversation.status == "human",
            or_(
                ChannelMessage.direction == "in",
                and_(ChannelMessage.direction == "out", ChannelMessage.author == "system"),
            ),
            or_(
                answered.c.last_answer.is_(None),
                ChannelMessage.created_at > answered.c.last_answer,
            ),
        )
        .group_by(ChannelConversation.id, Channel.name, Channel.config_id)
        .having(since <= limit)
    )
    return [
        _Waiting(
            config_id=config_id,
            key=f"{conversation_id}|{started.isoformat()}",
            since=started,
            subject=f"Conversa do canal {channel_name} espera um atendente",
            data={
                "config_id": str(config_id),
                "channel_name": channel_name,
                "conversation_id": str(conversation_id),
            },
        )
        for conversation_id, channel_name, config_id, started in rows
    ]


def check_waiting(session: Session, now: datetime) -> list[tuple[str, str]]:
    """Rodada do poller: um aviso por pendência que passou do tempo configurado."""
    from app.alerts import broadcast, claim, destinations_for
    from app.settings import get_settings

    minutes = get_settings().pending_alert_minutes
    if not minutes:
        return []
    limit = now - timedelta(minutes=minutes)
    sent: list[tuple[str, str]] = []
    for event in (APPROVAL_WAITING, CONVERSATION_WAITING):
        # sem destino para o evento, nada a procurar
        if not destinations_for(session, event):
            continue
        found = _approvals(session) if event == APPROVAL_WAITING else _conversations(session, limit)
        for waiting in found:
            started = waiting.since if waiting.since.tzinfo else waiting.since.replace(tzinfo=UTC)
            if started > limit:
                continue
            # a janela de `alert_sent` tem 16 caracteres e identifica a pendência
            window = hashlib.sha256(waiting.key.encode()).hexdigest()[:16]
            if not claim(session, waiting.config_id, event, window):
                continue
            waited = int((now - started).total_seconds() // 60)
            broadcast(
                session,
                event,
                {**waiting.data, "waiting_minutes": waited},
                f"{waiting.subject} há {waited} minutos.",
            )
            sent.append((event, waiting.key))
    return sent
