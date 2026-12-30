"""Resposta ao visitante do link de teste (ADR-0059).

O run acontece dentro da API, como o dos canais: o visitante não chega às rotas do AgentOS.
O contexto `current_share_link` marca o run e o consumo como teste.
"""

import asyncio
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID, uuid4
from weakref import WeakKeyDictionary

from agno.run.cancel import acancel_run
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.budget import RULE_BUDGET
from app.channels import locks
from app.data_subjects import erase_in_progress
from app.db import get_db, get_engine
from app.models.config import AgentConfig
from app.models.feedback import RunFeedback
from app.models.run import AgentRun
from app.privacy import redact_text
from app.repositories.conversation import MAX_TEXT_CHARS, ConversationRepository, Texts
from app.share import links
from app.share.budget import RULE_SHARE, SHARE_LIMIT_MESSAGE
from app.share.links import RUN_TIMEOUT_S, Turn, release, still_allowed, unavailable
from app.spend_scope import current_share_link

logger = logging.getLogger(__name__)

# respostas ao mesmo tempo neste processo, somando todos os links: cada uma abre uma conexão
# à parte para a trava, e um teste não pode tomar o lugar das conversas reais
MAX_CONCURRENT = 8
WATCH_INTERVAL_S = 0.5

FAILED = "Não consegui responder agora. Tente de novo em instantes."
BLOCKED = "Esta mensagem foi recusada pelas regras de segurança do teste."
OUT_OF_BUDGET = "O teste está sem orçamento no momento. Avise quem enviou o link."

Status = Literal["answered", "blocked", "failed"]


@dataclass(frozen=True)
class Reply:
    """O que o visitante recebe de uma mensagem."""

    run_id: str
    status: Status
    text: str


def _target(turn: Turn) -> Any:
    """A versão do link, sem memória, sem ferramenta sob aprovação e com o saldo do link."""
    # importados aqui: a factory depende de `app.share.budget`
    from app.agents.factory import (
        SuiteOverrides,
        agent_from,
        load_team,
        load_version,
        team_from,
    )
    from app.agents.workflow_factory import load_workflow, workflow_from

    overrides = SuiteOverrides(
        pinned_versions=turn.pinned_versions,
        without_confirmation_tools=True,
        max_run_cost_usd=turn.remaining_usd,
    )
    with Session(get_engine()) as session:
        config = session.get(AgentConfig, turn.config_id)
        kind = config.kind if config is not None else None
    target: Any
    if kind == "workflow":
        workflow = load_workflow(turn.config_id, turn.version_id, suite=overrides)
        target = workflow_from(turn.config_id, workflow, turn.user_id)
    elif kind == "team":
        team = load_team(turn.config_id, turn.version_id, suite=overrides)
        target = team_from(turn.config_id, team)
    else:
        agent = load_version(turn.config_id, turn.version_id, suite=overrides)
        target = agent_from(turn.config_id, agent, tracked=True)
    target.db = get_db()
    return target


def _text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, dict | list):
        return json.dumps(content, ensure_ascii=False)
    return str(content)


def visible_reply(status: str, blocked_by: str | None, answer: str | None) -> tuple[Status, str]:
    """Situação e texto que o visitante lê; erro interno e nome de regra ficam de fora."""
    if status == "blocked":
        if blocked_by == RULE_SHARE:
            return "blocked", SHARE_LIMIT_MESSAGE
        # a mensagem do orçamento fala de limite e de modelo, que não são assunto do visitante
        return "blocked", OUT_OF_BUDGET if blocked_by == RULE_BUDGET else answer or BLOCKED
    if status == "success" and answer:
        return "answered", answer
    return "failed", FAILED


def _can_start(turn: Turn) -> bool:
    """Se o link e o visitante ainda valem depois da espera pela vaga e pela trava."""
    if not still_allowed(turn):
        return False
    with Session(get_engine()) as session:
        return not erase_in_progress(session, turn.user_id)


async def _until_forbidden(turn: Turn) -> None:
    """Termina quando o link é revogado, vence ou o titular pede a exclusão."""
    while await asyncio.to_thread(still_allowed, turn):
        await asyncio.sleep(WATCH_INTERVAL_S)


async def _run(turn: Turn, message: str, run_id: str) -> str:
    """Roda a versão e devolve o texto; TimeoutError no prazo, `unavailable` no corte."""
    target = await asyncio.to_thread(_target, turn)
    running = asyncio.create_task(
        target.arun(
            message,
            session_id=turn.session_id,
            user_id=turn.user_id,
            run_id=run_id,
            stream=False,
        )
    )
    watching = asyncio.create_task(_until_forbidden(turn))
    try:
        done, _ = await asyncio.wait(
            {running, watching}, timeout=RUN_TIMEOUT_S, return_when=asyncio.FIRST_COMPLETED
        )
        if running in done and watching not in done:
            return _text(running.result().content)
        # cooperativo, como nos canais: cancelar a tarefa faria o Agno gravar numa tarefa
        # solta, depois de a trava do titular já ter saído
        await acancel_run(run_id)
        if watching in done:
            raise unavailable()
        raise TimeoutError
    finally:
        watching.cancel()
        await asyncio.gather(running, watching, return_exceptions=True)


def _outcome(run_id: str) -> tuple[str, str | None]:
    """Status e regra de bloqueio que o tracking gravou para o run."""
    with Session(get_engine()) as session:
        row = session.execute(
            select(AgentRun.status, AgentRun.blocked_by).where(
                AgentRun.run_id == run_id, AgentRun.parent_run_id.is_(None)
            )
        ).first()
    return (row.status, row.blocked_by) if row is not None else ("error", None)


_slots: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = WeakKeyDictionary()


def _slot() -> asyncio.Semaphore:
    """Vaga de resposta deste processo."""
    return _slots.setdefault(asyncio.get_running_loop(), asyncio.Semaphore(MAX_CONCURRENT))


async def _keep_place(visitor_id: UUID) -> None:
    """Renova a vaga do visitante enquanto a resposta dele espera na fila ou roda.

    O prazo da vaga só existe para o processo que cai. Sem renovar, ele vencia numa fila
    longa, e mais de `MAX_RUNNING` respostas do link rodavam sobre o mesmo saldo.
    """
    while True:
        await asyncio.sleep(links.RUNNING_LEASE.total_seconds() / 4)
        try:
            await asyncio.to_thread(links.renew, visitor_id)
        except SQLAlchemyError as exc:
            # a próxima volta tenta de novo, ainda dentro do prazo
            logger.warning(
                "link de teste: vaga não renovada", extra={"error_type": type(exc).__name__}
            )


async def _answer(turn: Turn, message: str) -> Reply:
    # vale só nesta tarefa e nas que ela abrir
    current_share_link.set(turn.link_id)
    message_id = uuid4()
    run_id = str(message_id)
    keeping = asyncio.create_task(_keep_place(turn.visitor_id))
    try:
        async with (
            _slot(),
            # a exclusão do titular espera esta trava antes de apagar
            locks.claim(turn.visitor_id, (message_id,), (turn.user_id,)) as owned,
        ):
            # a mensagem foi aceita antes da espera: o link pode ter sido revogado nela
            if not owned or not await asyncio.to_thread(_can_start, turn):
                raise unavailable()
            try:
                answer = await _run(turn, message, run_id)
                status, blocked_by = await asyncio.to_thread(_outcome, run_id)
            except Exception as exc:
                if not await asyncio.to_thread(still_allowed, turn):
                    raise unavailable() from exc
                logger.warning(
                    "link de teste: resposta falhou",
                    extra={"link_id": str(turn.link_id), "error_type": type(exc).__name__},
                )
                return Reply(run_id, "failed", FAILED)
            # revogado entre a última olhada e o fim: a resposta não sai
            if not await asyncio.to_thread(still_allowed, turn):
                raise unavailable()
    finally:
        keeping.cancel()
        await asyncio.to_thread(release, turn.visitor_id)
    visible_status, text = visible_reply(status, blocked_by, redact_text(answer).strip())
    return Reply(run_id, visible_status, text)


async def answer(turn: Turn, message: str) -> Reply:
    """Responde a mensagem já reservada; termina de gravar mesmo se o visitante sair."""
    worker = asyncio.create_task(_answer(turn, message))
    try:
        return await asyncio.shield(worker)
    except asyncio.CancelledError:
        await asyncio.gather(worker, return_exceptions=True)
        raise


@dataclass(frozen=True)
class PastTurn:
    """Mensagem guardada com a resposta e o comentário do visitante."""

    run: AgentRun
    message: str | None
    answer: str | None
    feedback: RunFeedback | None


def past_turns(session: Session, runs: Sequence[AgentRun]) -> list[PastTurn]:
    """Textos e comentário de cada run, na ordem recebida."""
    run_ids = [run.run_id for run in runs if run.run_id]
    texts = ConversationRepository(session).texts(runs)
    comments = {
        entry.run_id: entry
        for entry in session.scalars(
            select(RunFeedback).where(
                RunFeedback.run_id.in_(run_ids),
                RunFeedback.source == "share",
                RunFeedback.rating.is_not(None),
            )
        )
    }
    found: list[PastTurn] = []
    for run in runs:
        content = texts.get(run.run_id or "", Texts())
        found.append(PastTurn(run, content.message, content.answer, comments.get(run.run_id or "")))
    return found


def runs_of(link_id: UUID) -> Any:
    """Consulta das mensagens do link, sem as etapas internas."""
    return select(AgentRun).where(
        AgentRun.share_link_id == link_id, AgentRun.parent_run_id.is_(None)
    )


def run_of_visitor(link_id: UUID, user_id: str, run_id: str) -> Any:
    """Consulta de uma mensagem, só quando ela é daquele visitante naquele link."""
    return runs_of(link_id).where(AgentRun.user_id == user_id, AgentRun.run_id == run_id)


def history(session: Session, link_id: UUID, user_id: str, limit: int) -> list[PastTurn]:
    """Últimas mensagens do visitante, da mais antiga à mais nova."""
    runs = session.scalars(
        runs_of(link_id)
        .where(AgentRun.user_id == user_id)
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(limit)
    ).all()
    return past_turns(session, list(reversed(runs)))


def shown(text: str | None) -> str | None:
    """Texto para a equipe, cortado e com dado pessoal mascarado, como na conversa inteira."""
    return None if text is None else redact_text(text[:MAX_TEXT_CHARS], personal=True)
