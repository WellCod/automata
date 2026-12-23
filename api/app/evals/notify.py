"""Aviso da suíte agendada nas mudanças de estado (ADR-0018).

Depois de cada execução agendada, compara com a agendada anterior e só avisa
quando o estado muda: suíte quebrada há dias não manda uma mensagem por horário.
O mesmo evento vai ao webhook do agendamento e aos destinos de aviso da
instância que o assinam (ADR-0021).
"""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import alerts
from app.db import get_engine
from app.evals import webhook
from app.evals.compare import compare
from app.evals.runner import SUITE_INTERRUPTED_MESSAGE
from app.models.config import AgentConfig
from app.models.eval import EvalRun, EvalSchedule
from app.repositories.eval import EvalRunRepository, EvalScheduleRepository
from app.secrets import SecretsKeyMissing

logger = logging.getLogger(__name__)


def green(run: EvalRun) -> bool:
    # mesma régua do verdict e do gate: não avaliado não conta como aprovado
    return run.status == "completed" and run.total > 0 and run.passed == run.total


def transition(previous: EvalRun | None, current: EvalRun, regressions: list[str]) -> str | None:
    """Evento a mandar, ou None quando o estado não mudou."""
    if green(current):
        return "suite.recovered" if previous is not None and not green(previous) else None
    if previous is None or not green(previous):
        # primeira agendada já falhando avisa; falha seguida de falha, não
        return "suite.failing" if previous is None else None
    return "suite.regressed" if regressions else "suite.failing"


def _previous(session: Session, run: EvalRun) -> EvalRun | None:
    """Agendada terminada antes desta, para comparar o estado.

    A interrompida por queda da API não diz nada do agente: usá-la como anterior
    escondia a regressão da execução seguinte.
    """
    stmt = (
        select(EvalRun)
        .where(
            EvalRun.agent_config_id == run.agent_config_id,
            EvalRun.trigger == "schedule",
            EvalRun.status.in_(("completed", "failed")),
            EvalRun.error.is_distinct_from(SUITE_INTERRUPTED_MESSAGE),
            EvalRun.created_at < run.created_at,
        )
        .order_by(EvalRun.created_at.desc())
        .limit(1)
    )
    return session.scalars(stmt).first()


def _text(event: str, name: str, run: EvalRun, regressions: list[str]) -> str:
    """Mensagem legível do aviso; no máximo cinco casos citados pelo nome."""
    score = f"{run.passed} de {run.total} casos passaram"
    if event == "suite.regressed":
        cases = ", ".join(regressions[:5]) + ("…" if len(regressions) > 5 else "")
        return (
            f"Suíte de {name} regrediu: {len(regressions)} caso(s) que passavam "
            f"falharam ({cases}). {score}."
        )
    if event == "suite.recovered":
        return f"Suíte de {name} voltou a passar: {score}."
    if run.status == "failed":
        return f"Suíte de {name} não terminou: {run.error or 'erro na execução'}."
    return f"Suíte de {name} está falhando: {score}."


def notify_after(run_id: UUID) -> str | None:
    """Avisa se a execução agendada mudou o estado; devolve o evento mandado. Nunca levanta."""
    try:
        return _notify(run_id)
    except Exception as exc:
        logger.warning(
            "aviso da suíte falhou", extra={"eval_run_id": str(run_id), "error": str(exc)}
        )
        return None


def _notify(run_id: UUID) -> str | None:
    """Corpo de `notify_after`: manda aos destinos da instância e ao webhook do agendamento."""
    with Session(get_engine()) as session:
        run = session.get(EvalRun, run_id)
        if run is None or run.trigger != "schedule":
            return None
        # não diz nada do agente, e a próxima verde não mandaria o "voltou a passar"
        if run.error == SUITE_INTERRUPTED_MESSAGE:
            return None
        schedule = EvalScheduleRepository(session).get(run.agent_config_id)
        if schedule is None:
            return None
        previous = _previous(session, run)
        regressions: list[str] = []
        if previous is not None and previous.status == "completed" and run.status == "completed":
            changes = compare(EvalRunRepository(session), previous, run)
            regressions = [
                case_change.case_name
                for case_change in changes
                if case_change.change == "regression"
            ]
        event = transition(previous, run, regressions)
        if event is None:
            return None
        config = session.get(AgentConfig, run.agent_config_id)
        name = config.name if config is not None else str(run.agent_config_id)
        payload = {
            "config_id": str(run.agent_config_id),
            "config_name": name,
            "run_id": str(run.id),
            "previous_run_id": str(previous.id) if previous is not None else None,
            "passed": run.passed,
            "total": run.total,
            "regressions": regressions,
        }
        text = _text(event, name, run, regressions)
        sent = alerts.broadcast(session, event, payload, text) > 0
        if schedule.webhook_encrypted is not None:
            sent = _to_webhook(schedule, event, payload, text) or sent
            session.commit()
        return event if sent else None


def _to_webhook(schedule: EvalSchedule, event: str, payload: dict[str, Any], text: str) -> bool:
    """Manda ao webhook do agendamento e guarda o desfecho; False quando nem saiu."""
    assert schedule.webhook_encrypted is not None
    try:
        target = webhook.unseal(schedule.webhook_encrypted)
        status = webhook.deliver(target, event, webhook.body_for(event, payload, text))
        sent = True
    except SecretsKeyMissing as exc:
        status = f"recusado: {exc}"
        sent = False
    schedule.webhook_last_status = status
    schedule.webhook_last_at = datetime.now(UTC)
    return sent


def warn_waiting_acceptance(session: Session, now: datetime) -> list[UUID]:
    """Avisa, uma vez, da agenda que parou à espera do aceite do proprietário (ADR-0064).

    Sem isto, a agenda que já existia antes da regra pararia em silêncio. Usa o evento de
    suíte falhando, que os destinos já assinam.
    """
    # importado aqui: o agendador importa este módulo
    from app.evals.scheduler import pending_tools

    stopped = session.scalars(
        select(EvalSchedule).where(
            EvalSchedule.enabled.is_(True), EvalSchedule.blocked_at.is_not(None)
        )
    )
    warned: list[UUID] = []
    for schedule in list(stopped):
        tools = pending_tools(session, schedule)
        config = session.get(AgentConfig, schedule.agent_config_id)
        if not tools or config is None or schedule.blocked_at is None:
            continue
        event = "suite.failing"
        # o horário da parada entra na janela: parar de novo depois de um aceite avisa de novo
        window = f"{schedule.blocked_at:%y%m%d%H%M%S}"
        payload = {
            "config_id": str(config.id),
            "config_name": config.name,
            "reason": "acceptance_required",
            "tools": tools,
        }
        text = (
            f"A suíte agendada de {config.name} parou: ela executaria ferramentas que podem"
            f" alterar dados ({', '.join(tools)}). O proprietário precisa aceitar a lista na agenda"
            " da suíte, ou simular a resposta delas em todos os casos."
        )
        sent = alerts.deliver_once(session, config.id, event, f"acc{window}", now, payload, text)
        if schedule.webhook_encrypted is not None and alerts.claim(
            session, config.id, event, f"whk{window}"
        ):
            sent = _to_webhook(schedule, event, payload, text) or sent
            session.commit()
        if sent:
            warned.append(config.id)
    return warned
