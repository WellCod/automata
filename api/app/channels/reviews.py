"""Resposta do workflow que parou numa revisão humana, entregue pelo canal (ADR-0057).

A mensagem do cliente fica em `review` até o run gravado dizer como terminou. Quem decide
pode estar em outra réplica, e o prazo vence no poller: por isso a entrega parte do banco e
não de quem retomou o run. A troca de `review` por `processing`, com a marca de admissão e
debaixo da trava da conversa, garante que a resposta sai no máximo uma vez.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from agno.workflow import Workflow
from sqlalchemy import String, cast, or_, select
from sqlalchemy.orm import Session

from app.agents.review_timeout import STOP_REVIEW_TIMEOUT
from app.agents.tracking import AGNO_NO_STEP, NO_STEP_RAN
from app.budget import RULE_BUDGET
from app.channels import locks, service
from app.data_subjects import erase_in_progress
from app.db import get_db, get_engine
from app.models.channel import Channel, ChannelConversation, ChannelMessage
from app.models.run import AgentRun
from app.privacy import EXECUTION_ERROR, redact_text
from app.workflow_budget import WORKFLOW_BUDGET_MESSAGE

logger = logging.getLogger(__name__)

REJECTED_TEXT = (
    "A equipe conferiu o seu pedido e não seguiu com a resposta. "
    "Se quiser, escreva de novo com mais detalhes."
)
EXPIRED_TEXT = (
    "A conferência da equipe não saiu a tempo e o pedido foi encerrado. "
    "Escreva de novo para tentar outra vez."
)
CANCELLED_TEXT = "O seu pedido foi cancelado antes da resposta. Escreva de novo se precisar."

# run que pausou mas não chegou ao banco: ninguém consegue decidir sobre ele
LOST_AFTER = timedelta(hours=1)
BATCH = 20


@dataclass(frozen=True)
class _Outcome:
    """Como o run terminou, lido do registro."""

    config_id: UUID | None
    status: str
    stop_reason: str | None
    rejected: bool
    # o orçamento do fluxo acabou numa etapa depois da decisão (ADR-0065)
    over_budget: bool


@dataclass(frozen=True)
class _Waiting:
    """Mensagem à espera da decisão, com o que a entrega precisa."""

    channel: Channel
    conversation_id: UUID
    user_id: str
    subjects: tuple[str, ...]
    reply_to: dict[str, str]


def _decided(now: datetime) -> list[UUID]:
    """Mensagens cujo run já saiu da pausa; canal desligado espera ser ligado de novo."""
    with Session(get_engine()) as session:
        return list(
            session.scalars(
                select(ChannelMessage.id)
                .join(Channel, Channel.id == ChannelMessage.channel_id)
                .outerjoin(AgentRun, AgentRun.run_id == cast(ChannelMessage.id, String))
                .where(
                    ChannelMessage.status == service.IN_REVIEW,
                    Channel.enabled.is_(True),
                    or_(
                        AgentRun.status != "paused",
                        AgentRun.id.is_(None) & (ChannelMessage.created_at < now - LOST_AFTER),
                    ),
                )
                .order_by(ChannelMessage.created_at)
                .limit(BATCH)
            )
        )


def _waiting(message_id: UUID) -> _Waiting | None:
    with Session(get_engine(), expire_on_commit=False) as session:
        message = session.get(ChannelMessage, message_id)
        if message is None or message.status != service.IN_REVIEW:
            return None
        conversation = session.get(ChannelConversation, message.conversation_id)
        channel = session.get(Channel, message.channel_id)
        if conversation is None or channel is None or not channel.enabled:
            return None
        meta = message.meta or {}
        user_id = str(meta.get("sender") or conversation.user_id)
        session.expunge(channel)
        return _Waiting(
            channel,
            conversation.id,
            user_id,
            tuple(sorted({user_id, conversation.user_id})),
            dict(meta.get("reply_to") or {}),
        )


def _admit(message_id: UUID, subjects: tuple[str, ...]) -> _Outcome | None:
    """Reserva a entrega; None quando outro já entregou, o run segue pausado ou há exclusão.

    `model_started` faz a retomada de mensagem presa não mandar de novo: numa queda entre
    aqui e o envio, não dá para saber se a resposta saiu.
    """
    with Session(get_engine()) as session:
        if any(erase_in_progress(session, subject) for subject in subjects):
            return None
        message = session.get(ChannelMessage, message_id, with_for_update=True)
        if message is None or message.status != service.IN_REVIEW:
            return None
        run = session.scalar(select(AgentRun).where(AgentRun.run_id == str(message_id)))
        if run is not None and run.status == "paused":
            return None
        message.status = service.PROCESSING
        message.meta = {
            **(message.meta or {}),
            "processing_since": datetime.now(UTC).timestamp(),
            "model_started": True,
        }
        last_decision = (run.review_log or [])[-1:] if run is not None else []
        outcome = _Outcome(
            run.agent_config_id if run is not None else None,
            run.status if run is not None else "error",
            run.stop_reason if run is not None else None,
            any(entry.get("decision") == "rejected" for entry in last_decision),
            run is not None and run.blocked_by == RULE_BUDGET,
        )
        session.commit()
        return outcome


async def _answer_of(outcome: _Outcome, run_id: str, session_id: str) -> str | None:
    """Resposta final do workflow, lida do run que o Agno gravou.

    Sem filtrar por pessoa: numa thread do Slack a sessão do Agno é de quem a abriu, e o run
    de outra pessoa não seria achado. O id do run é o da mensagem, então não há o que vazar.
    """
    # leitor sem etapas: só consulta a sessão, não roda nada
    reader = Workflow(id=str(outcome.config_id), db=get_db())
    output = await reader.aget_run_output(run_id, session_id=session_id)
    if output is None:
        return None
    content: Any = output.content
    text = redact_text(content if isinstance(content, str) else str(content or "")).strip()
    return NO_STEP_RAN if text in ("", AGNO_NO_STEP) else text


def _notice(outcome: _Outcome) -> str:
    """O que dizer quando não há resposta do fluxo."""
    if outcome.over_budget:
        return WORKFLOW_BUDGET_MESSAGE
    if outcome.status != "cancelled":
        return service.FAILED
    if outcome.stop_reason == STOP_REVIEW_TIMEOUT:
        return EXPIRED_TEXT
    return REJECTED_TEXT if outcome.rejected else CANCELLED_TEXT


async def deliver_decided(message_id: UUID) -> bool:
    """Manda a resposta do run decidido; False quando ainda não é a hora ou já saiu."""
    waiting = await asyncio.to_thread(_waiting, message_id)
    if waiting is None:
        return False
    async with (
        service.slot(waiting.channel.id),
        locks.claim(waiting.conversation_id, (message_id,), waiting.subjects) as owned,
    ):
        if not owned:
            return False
        outcome = await asyncio.to_thread(_admit, message_id, waiting.subjects)
        if outcome is None:
            return False
        try:
            await _send(waiting, outcome, str(message_id))
        except Exception as exc:
            logger.warning(
                "canal: resposta depois da revisão falhou",
                extra={"channel_id": str(waiting.channel.id), "error_type": type(exc).__name__},
            )
            await asyncio.to_thread(service._mark, message_id, "failed", EXECUTION_ERROR)
        else:
            await asyncio.to_thread(service._mark, message_id, service.ANSWERED)
    return True


async def _send(waiting: _Waiting, outcome: _Outcome, run_id: str) -> None:
    answer = None
    if outcome.status == "success":
        answer = await _answer_of(outcome, run_id, str(waiting.conversation_id))
    if answer is not None:
        await asyncio.to_thread(
            service.reply_or_record,
            waiting.channel,
            waiting.conversation_id,
            waiting.reply_to,
            answer,
            run_id,
            waiting.user_id,
        )
    elif await asyncio.to_thread(service._status, waiting.conversation_id) == "bot":
        # quem já fala com uma pessoa não recebe aviso do pedido que ficou para trás
        await asyncio.to_thread(
            service.deliver,
            waiting.channel,
            waiting.conversation_id,
            waiting.reply_to,
            _notice(outcome),
            "system",
        )


async def deliver_all(now: datetime | None = None) -> int:
    """Rodada do poller: entrega o que foi decidido, vencido ou cancelado em qualquer réplica."""
    message_ids = await asyncio.to_thread(_decided, now or datetime.now(UTC))
    results = await asyncio.gather(*map(deliver_decided, message_ids), return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            logger.warning(
                "canal: revisão não entregue", extra={"error_type": type(result).__name__}
            )
    return sum(result is True for result in results)


# referência forte às tarefas em andamento: o asyncio só guarda referência fraca
_tasks: set[asyncio.Task[bool]] = set()


def deliver_soon(run_id: str | None) -> None:
    """Depois do continue: entrega já, sem esperar o minuto do poller.

    O run de canal tem o id da mensagem; o de outra origem não acha mensagem em revisão.
    """
    try:
        message_id = UUID(str(run_id))
    except ValueError:
        return
    task = asyncio.get_running_loop().create_task(deliver_decided(message_id))
    _tasks.add(task)
    task.add_done_callback(_finished)


def _finished(task: asyncio.Task[bool]) -> None:
    _tasks.discard(task)
    if not task.cancelled() and (error := task.exception()) is not None:
        # o poller tenta de novo: a mensagem segue em revisão
        logger.warning("canal: revisão não entregue", extra={"error_type": type(error).__name__})
