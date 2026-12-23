"""Prazo da revisão de etapa (ADR-0023) e da aprovação de tool (ADR-0049) vencendo sozinho.

O Agno só confere o `timeout_at` quando alguém tenta continuar o run. Sem varredura,
o run vencido ficava pausado para sempre e a pendência seguia em Aprovações. A rodada
do poller marca o run como cancelado, com o motivo e a entrada no registro de revisões.
Na etapa, se alguém ainda tentar o continue, o Agno aplica o mesmo cancelamento. A tool não
tem prazo no Agno: quem recusa a decisão atrasada é o guard do continue.
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import null, or_, select, update
from sqlalchemy.orm import Session

from app.models.run import AgentRun
from app.repositories.run import RunRepository

logger = logging.getLogger(__name__)

STOP_REVIEW_TIMEOUT = "review_timeout"
STOP_APPROVAL_TIMEOUT = "approval_timeout"


def is_expired(pending: dict[str, Any], now: datetime) -> bool:
    """Se o prazo da etapa ou tool pendente já passou; sem prazo ou com data ilegível, não."""
    raw_timeout = pending.get("timeout_at")
    if not raw_timeout:
        return False
    try:
        timeout_at = datetime.fromisoformat(str(raw_timeout))
    except ValueError:
        return False
    # data sem fuso vale como UTC, para comparar com o `now` com fuso
    if timeout_at.tzinfo is None:
        timeout_at = timeout_at.replace(tzinfo=UTC)
    return timeout_at <= now


def _log_entry(pending: dict[str, Any], decision: str, at: str) -> dict[str, Any]:
    """Linha do registro de decisões; na tool, o nome dela ocupa o lugar do da etapa."""
    return {
        "step_id": str(pending.get("step_id") or pending.get("tool_call_id")),
        "step_name": pending.get("step_name") or pending.get("tool_name"),
        "decision": decision,
        "by": "prazo",
        "at": at,
    }


# decisão tomada há pouco: o workflow ainda está rodando o que vem depois dela
DECISION_IN_PROGRESS = timedelta(hours=1)


def _being_continued(pending: dict[str, Any], log: list[Any] | None, now: datetime) -> bool:
    """Se alguém já decidiu esta pausa e o run só não terminou de gravar o desfecho.

    O `agent_run` segue `paused` enquanto o workflow continua: vencer o prazo aí avisaria a
    pessoa de um cancelamento que não houve (ADR-0057).
    """
    if not log or not pending.get("paused_at"):
        return False
    try:
        decided_at = datetime.fromisoformat(str(log[-1].get("at")))
        paused_at = datetime.fromisoformat(str(pending["paused_at"]))
    except ValueError:
        return False
    return decided_at > paused_at and now - decided_at < DECISION_IN_PROGRESS


def expire_reviews(session: Session, now: datetime) -> list[str]:
    """Runs pausados com prazo de decisão vencido viram cancelados; devolve os run_ids."""
    # skip locked: duas rodadas do poller (ou duas réplicas) não cancelam o mesmo run, e uma
    # aprovação sendo consumida agora fica com quem decidiu
    rows = session.scalars(
        select(AgentRun)
        .where(
            AgentRun.status == "paused",
            or_(AgentRun.pending_steps.is_not(None), AgentRun.pending_tools.is_not(None)),
        )
        .with_for_update(skip_locked=True)
    ).all()
    expired: list[tuple[AgentRun, str, str, list[dict[str, Any]]]] = []
    for row in rows:
        if not row.run_id:
            continue
        for pendings, stop_reason, decision in (
            (row.pending_steps, STOP_REVIEW_TIMEOUT, "timeout"),
            (row.pending_tools, STOP_APPROVAL_TIMEOUT, "tool_timeout"),
        ):
            entries = [
                _log_entry(pending, decision, now.isoformat())
                for pending in pendings or []
                if is_expired(pending, now) and not _being_continued(pending, row.review_log, now)
            ]
            if entries:
                expired.append((row, row.run_id, stop_reason, entries))
    from app import outbound

    repo = RunRepository(session)
    has_delivery = False
    for row, run_id, stop_reason, entries in expired:
        # o status no WHERE evita cancelar run que alguém continuou entre a leitura e aqui
        session.execute(
            update(AgentRun)
            .where(AgentRun.run_id == run_id, AgentRun.status == "paused")
            .values(
                status="cancelled",
                stop_reason=stop_reason,
                pending_steps=null(),
                pending_tools=null(),
            )
        )
        repo.append_reviews(run_id, entries)
        with outbound.guarded(session, "run"):
            has_delivery |= outbound.emit_run(
                session,
                config_id=row.agent_config_id,
                user_id=row.user_id,
                run_id=run_id,
                session_id=row.session_id,
                status="cancelled",
                parent_run_id=row.parent_run_id,
                eval_run_id=row.eval_run_id,
            )
    session.commit()
    if has_delivery:
        outbound.wake()
    if expired:
        logger.info("decisões vencidas canceladas", extra={"count": len(expired)})
    return [run_id for _, run_id, _, _ in expired]
