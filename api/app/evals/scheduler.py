"""Agendamento da suíte com poller próprio (ADR-0016).

Um laço no lifespan da API acorda a cada minuto, reivindica os agendamentos
vencidos com `FOR UPDATE SKIP LOCKED` e cria a execução pelo mesmo caminho do
botão Rodar (`create_run`), sem HTTP. Com mais de uma réplica, a que travou a
linha cria a execução e as outras pulam. O próximo horário é calculado a partir
de agora: se a API ficou fora do ar, a execução vencida roda uma vez só na volta.

A validação e o cálculo do próximo horário vêm do `agno.scheduler.cron`; o
scheduler do AgentOS não é usado, porque o token interno dele não cobre as
rotas próprias e o vínculo de origem só aceita run de agente, time ou workflow.
"""

import asyncio
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID

from agno.scheduler.cron import compute_next_run, validate_cron_expr, validate_timezone
from sqlalchemy.orm import Session

from app import alerts, audit_export, outbound
from app.agents import memory_admin
from app.channels import reviews as channel_reviews
from app.channels import service as channel_service
from app.db import get_engine
from app.evals.notify import notify_after
from app.evals.real_tools import report
from app.evals.runner import execute
from app.evals.service import EvalRunRefused, create_run, resolve_version
from app.knowledge import jobs as knowledge_jobs
from app.knowledge import schedule as knowledge_schedule
from app.knowledge.connector_sync import sync
from app.models.config import AgentConfig
from app.models.eval import EvalSchedule
from app.repositories.config import ConfigRepository
from app.repositories.eval import EvalCaseRepository, EvalScheduleRepository
from app.schemas.eval import EvalRunCreate

logger = logging.getLogger(__name__)

ACTOR = "agendamento"
POLL_SECONDS = 60
MIN_INTERVAL = timedelta(hours=1)
# horários seguidos conferidos contra o intervalo mínimo: cobre dois dias de um cron horário
_SAMPLES = 48


def next_run(cron_expr: str, timezone: str, after: datetime) -> datetime:
    """Próximo horário do cron depois de `after`, em UTC."""
    epoch = compute_next_run(cron_expr, timezone, after_epoch=int(after.timestamp()))
    return datetime.fromtimestamp(epoch, tz=UTC)


def validate(cron_expr: str, timezone: str) -> str | None:
    """Motivo da recusa, ou None. Cron vazio (sob demanda no Agno) não vale aqui."""
    if not cron_expr.strip() or not validate_cron_expr(cron_expr):
        return "Expressão cron inválida"
    if not validate_timezone(timezone):
        return f"Fuso horário desconhecido: {timezone}"
    # só entre horários seguidos do cron: de agora até o primeiro pode ser curto
    previous = next_run(cron_expr, timezone, datetime.now(UTC))
    for _ in range(_SAMPLES):
        following = next_run(cron_expr, timezone, previous)
        if following - previous < MIN_INTERVAL:
            return "O intervalo mínimo entre execuções é de 1 hora"
        previous = following
    return None


ACCEPTANCE_MISSING = (
    "A suíte não rodou: o proprietário precisa aceitar as ferramentas que ela executa de"
    " verdade e que podem alterar dados."
)


def writing_tools(session: Session, config: AgentConfig, target: str) -> list[str]:
    """Ferramentas que alteram dados e que a agenda executaria hoje neste alvo."""
    try:
        version_id = resolve_version(config, EvalRunCreate.model_validate({"target": target}))
    except EvalRunRefused:
        # sem versão no alvo nada roda; a execução é recusada com o motivo próprio
        return []
    return report(session, version_id, EvalCaseRepository(session).list_by_config(config.id)).writes


def pending_tools(session: Session, schedule: EvalSchedule) -> list[str]:
    """Ferramentas à espera do aceite; vazia quando a agenda pode rodar (ADR-0064).

    O aceite vale para a lista exata: uma ferramenta a mais ou a menos pede outro.
    """
    config = ConfigRepository(session).get_config(schedule.agent_config_id)
    if config is None:
        return []
    writes = writing_tools(session, config, schedule.target)
    return [] if writes == (schedule.accepted_tools or []) else writes


def _clear_acceptance(schedule: EvalSchedule) -> None:
    schedule.accepted_tools = None
    schedule.accepted_by = None
    schedule.accepted_at = None


def accept(schedule: EvalSchedule, tools: list[str], actor: str, now: datetime) -> None:
    """Grava o aceite do proprietário para esta lista de ferramentas."""
    schedule.accepted_tools = tools
    schedule.accepted_by = actor
    schedule.accepted_at = now


def _fire(session: Session, schedule: EvalSchedule, now: datetime) -> UUID | None:
    """Cria a execução do agendamento vencido e avança o próximo horário, sem commit.

    O horário avança mesmo quando a execução é recusada ou o config sumiu: o
    agendamento não fica vencido para sempre.
    """
    schedule.next_run_at = next_run(schedule.cron_expr, schedule.timezone, now)
    schedule.last_attempt_at = now
    config = ConfigRepository(session).get_config(schedule.agent_config_id)
    # arquivado mantém o agendamento, que volta a rodar quando ele voltar a circular
    if config is None or config.archived_at is not None:
        return None
    body = EvalRunCreate.model_validate(
        {"target": schedule.target, "judge_model": schedule.judge_model}
    )
    if pending_tools(session, schedule):
        # o aceite antigo não volta a valer se a lista mudar de novo para a de antes
        _clear_acceptance(schedule)
        schedule.last_error = ACCEPTANCE_MISSING
        # só o primeiro horário perdido: é ele que dispara o aviso, uma vez
        schedule.blocked_at = schedule.blocked_at or now
        return None
    schedule.blocked_at = None
    try:
        run = create_run(session, config, body, actor=ACTOR, trigger="schedule", commit=False)
    except EvalRunRefused as exc:
        # o horário passa; o motivo fica visível na aba Testes
        schedule.last_error = exc.detail
        return None
    schedule.last_run_id = run.id
    schedule.last_error = None
    return run.id


def poll_once(now: datetime | None = None) -> list[UUID]:
    """Cria as execuções vencidas e devolve os ids; quem chama roda o `execute`."""
    now = now or datetime.now(UTC)
    started: list[UUID] = []
    with Session(get_engine()) as session:
        for schedule in EvalScheduleRepository(session).claim_due(now):
            run_id = _fire(session, schedule, now)
            if run_id is not None:
                started.append(run_id)
        # um commit só: as travas valem até aqui, e a execução nasce junto com o próximo horário
        session.commit()
    return started


async def _run_and_notify(run_id: UUID) -> None:
    """Roda a suíte agendada e manda o aviso de mudança de estado."""
    await execute(run_id)
    # o aviso só sai em mudança de estado e nunca levanta (ADR-0018)
    await asyncio.to_thread(notify_after, run_id)


def _enqueue_due(connectors: list[UUID], urls: list[UUID]) -> None:
    """Põe na fila do worker de ingestão os conectores e URLs vencidos."""
    with Session(get_engine()) as session:
        for connector_id in connectors:
            knowledge_jobs.enqueue(session, "sync", connector_id)
        for content_id in urls:
            knowledge_jobs.enqueue(session, "refresh", content_id)
        session.commit()


SYNC_WORKERS = 2
# sincronização longa num executor próprio: no padrão do asyncio ela ocupava as threads
# que montam os agentes e gravam os runs (Fase 44)
_SYNC_EXECUTOR = ThreadPoolExecutor(max_workers=SYNC_WORKERS, thread_name_prefix="kb-sync")


async def _in_thread(job: Callable[[UUID], object], item: UUID) -> None:
    """Roda a sincronização ou reindexação no executor próprio."""
    # cada um grava o próprio resultado; aqui só não deixa a exceção sumir no loop
    try:
        await asyncio.get_running_loop().run_in_executor(_SYNC_EXECUTOR, job, item)
    except Exception as exc:
        logger.warning("reindexação agendada falhou", extra={"id": str(item), "error": str(exc)})


async def _resume_channels() -> None:
    """Mensagens presas e respostas de revisão já decidida; uma falha não impede a outra."""
    for resume in (channel_service.retry_stuck, channel_reviews.deliver_all):
        try:
            await resume()
        except Exception as exc:
            logger.warning("falha ao retomar mensagens de canal", extra={"error": str(exc)})


def _resume_deliveries() -> None:
    """Webhook de saída das integrações que ficou sem entrega (ADR-0057)."""
    try:
        outbound.poll()
    except Exception as exc:
        logger.warning("falha ao retomar webhooks de saída", extra={"error": str(exc)})


async def run_forever(poll_seconds: int = POLL_SECONDS) -> None:
    """Laço do poller no lifespan: suíte agendada, avisos, canais, memórias e reindexação.

    Cada tarefa tem o próprio try: uma falha não impede as outras no mesmo minuto.
    """
    # referência forte às tasks em andamento: o asyncio só guarda referência fraca
    tasks: set[asyncio.Task[None]] = set()
    resuming: asyncio.Task[None] | None = None
    while True:
        try:
            for run_id in await asyncio.to_thread(poll_once):
                logger.info("suíte agendada iniciada", extra={"eval_run_id": str(run_id)})
                task = asyncio.create_task(_run_and_notify(run_id))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        except Exception as exc:
            logger.warning("falha no agendamento da suíte", extra={"error": str(exc)})
        # orçamento e pico de erro dos destinos de aviso (ADR-0021), no mesmo minuto
        await asyncio.to_thread(alerts.poll_once)
        await asyncio.to_thread(_resume_deliveries)
        # trilha para o destino externo (ADR-0062), em thread própria: não espera a rede aqui
        audit_export.wake()
        # mensagem de canal que ficou sem resposta num deploy (OPS-07)
        # em tarefa própria: esperar os agentes responderem atrasaria os avisos e a suíte
        if resuming is None or resuming.done():
            resuming = asyncio.create_task(_resume_channels())
        # memórias que passaram da retenção, de hora em hora (ADR-0025)
        await asyncio.to_thread(memory_admin.purge_if_due)
        # conectores e URLs com reindexação vencida (ADR-0024)
        try:
            released = await asyncio.to_thread(knowledge_schedule.release_stuck)
            if released:
                logger.warning("conectores presos liberados", extra={"count": released})
            connectors, urls = await asyncio.to_thread(knowledge_schedule.claim_due)
            if knowledge_jobs.worker_enabled():
                # com o worker separado (ADR-0039) a API só enfileira
                await asyncio.to_thread(_enqueue_due, connectors, urls)
                connectors, urls = [], []
            jobs = [_in_thread(sync, connector_id) for connector_id in connectors]
            jobs += [_in_thread(knowledge_schedule.refresh_url, content_id) for content_id in urls]
            for job in jobs:
                task = asyncio.create_task(job)
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        except Exception as exc:
            logger.warning("falha na reindexação agendada", extra={"error": str(exc)})
        await asyncio.sleep(poll_seconds)
