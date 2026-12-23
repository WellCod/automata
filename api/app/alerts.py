"""Destinos de aviso da instância (ADR-0021).

Cada destino assina eventos e recebe os de todos os configs. A entrega é a do
webhook da suíte (ADR-0018): HMAC, `text` em português e saída pelo filtro de
URL. Orçamento e pico de erro são conferidos pelo poller a cada minuto; a
tabela `alert_sent` guarda o que já foi mandado, com chave única por config,
evento e janela, e é ela que impede duas réplicas de mandar o mesmo aviso.
"""

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import budget, mailer
from app.db import get_engine
from app.evals import webhook
from app.models.alert import AlertDestination, AlertSent, AlertThreshold
from app.models.config import AgentConfig
from app.models.run import AgentRun
from app.secrets import SecretsKeyMissing

logger = logging.getLogger(__name__)

BUDGET_WARNING = "budget.warning"
BUDGET_EXCEEDED = "budget.exceeded"
ERRORS_SPIKE = "errors.spike"
SUITE_EVENTS = ("suite.regressed", "suite.failing", "suite.recovered")
CHANNEL_FAILING = "channel.failing"
LATENCY_HIGH = "latency.high"
EVENTS = (
    BUDGET_WARNING,
    BUDGET_EXCEEDED,
    ERRORS_SPIKE,
    LATENCY_HIGH,
    CHANNEL_FAILING,
    *SUITE_EVENTS,
)
# envios recusados seguidos, sem nenhum aceito depois, que indicam canal parado
CHANNEL_MIN_FAILURES = 3


def _usd(value: float) -> str:
    """Valor em dólar no formato brasileiro: US$ 1.234,56."""
    return f"US$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def destinations_for(session: Session, event: str) -> list[AlertDestination]:
    """Destinos que assinam o evento, na ordem de criação."""
    rows = session.scalars(select(AlertDestination).order_by(AlertDestination.created_at)).all()
    return [destination for destination in rows if event in destination.events]


def broadcast(session: Session, event: str, data: dict[str, Any], text: str) -> int:
    """Manda a todos os destinos do evento; devolve quantos receberam. Nunca levanta."""
    delivered = 0
    body = webhook.body_for(event, data, text)
    for destination in destinations_for(session, event):
        if destination.kind == "email":
            # o mesmo texto do webhook; nada de dado de conversa (ADR-0037)
            status = mailer.send(list(destination.email_to or []), f"[Automata] {event}", text)
            was_delivered = status == mailer.SENT
        else:
            try:
                status = webhook.deliver(
                    webhook.unseal(destination.webhook_encrypted or ""), event, body
                )
            except SecretsKeyMissing as exc:
                status = f"recusado: {exc}"
            was_delivered = status.startswith("HTTP 2")
        destination.last_status = status
        destination.last_at = datetime.now(UTC)
        delivered += was_delivered
    session.commit()
    return delivered


def claim(session: Session, config_id: UUID, event: str, window: str) -> bool:
    """Reserva o aviso da janela; False quando ele já saiu (aqui ou em outra réplica)."""
    inserted = session.execute(
        insert(AlertSent)
        .values(agent_config_id=config_id, event=event, window=window)
        .on_conflict_do_nothing()
        .returning(AlertSent.event)
    ).first()
    session.commit()
    return inserted is not None


def _already_sent(session: Session, config_id: UUID, event: str, window: str) -> bool:
    return session.get(AlertSent, (config_id, event, window)) is not None


def deliver_once(
    session: Session,
    config_id: UUID,
    event: str,
    window: str,
    now: datetime,
    data: dict[str, Any],
    text: str,
) -> bool:
    """Manda o aviso da janela uma vez, com nova tentativa de hora em hora se ninguém recebeu.

    A tentativa é reservada antes do envio, para duas réplicas não mandarem juntas. A janela
    só conta como avisada quando algum destino recebe: marcada antes, uma falha de rede
    calava o aviso até o mês virar.
    """
    if _already_sent(session, config_id, event, window):
        return False
    if not claim(session, config_id, f"try:{event}", now.strftime("%Y%m%d%H")):
        return False
    if broadcast(session, event, data, text) == 0:
        return False
    return claim(session, config_id, event, window)


def _budget_text(event: str, config: AgentConfig, state: budget.BudgetState) -> str:
    """Texto do aviso de orçamento: chegada ao percentual ou estouro, com o efeito do bloqueio."""
    assert state.limit_usd is not None and state.percent is not None
    if event == BUDGET_WARNING:
        return (
            f"Orçamento de {config.name} chegou a {state.percent:.0f}% no mês: "
            f"{_usd(state.spent_usd)} de {_usd(state.limit_usd)}."
        )
    stop = (
        "Os próximos runs ficam barrados até o mês virar ou o limite subir."
        if state.hard_stop
        else "O bloqueio está desligado: "
        f"{'o fluxo' if config.kind == 'workflow' else 'o agente'} continua atendendo."
    )
    return (
        f"Orçamento de {config.name} estourou: {_usd(state.spent_usd)} de "
        f"{_usd(state.limit_usd)} no mês. {stop}"
    )


def check_budgets(session: Session, now: datetime) -> list[tuple[UUID, str]]:
    """Rodada do poller: um aviso e um estouro de orçamento por config e mês."""
    period = budget.current_period(now)
    sent: list[tuple[UUID, str]] = []
    # sem destino para o aviso, nada a somar (Fase 44)
    if not destinations_for(session, BUDGET_WARNING) and not destinations_for(
        session, BUDGET_EXCEEDED
    ):
        return sent
    # lista fechada antes do laço: o claim faz commit no meio
    configs = session.scalars(
        select(AgentConfig).where(AgentConfig.budget_monthly_usd.is_not(None))
    ).all()
    spends = budget.month_spends(session, [c.id for c in configs], period)
    for config in configs:
        state = budget.state_for(config, spends.get(config.id, 0.0))
        # estourar direto, sem passar pelo aviso, manda só o estouro
        event = {"warning": BUDGET_WARNING, "exceeded": BUDGET_EXCEEDED}.get(state.level or "")
        if event is None or not destinations_for(session, event):
            continue
        if deliver_once(
            session,
            config.id,
            event,
            period,
            now,
            {
                "config_id": str(config.id),
                "config_name": config.name,
                "period": period,
                "spent_usd": round(state.spent_usd, 4),
                "limit_usd": state.limit_usd,
                "percent": round(state.percent or 0, 1),
                "hard_stop": state.hard_stop,
            },
            _budget_text(event, config, state),
        ):
            sent.append((config.id, event))
    return sent


@dataclass(frozen=True)
class Limits:
    """Quando avisar de erro e de latência (ADR-0065); os padrões valem sem nada gravado."""

    # vazio desliga o aviso
    error_rate_percent: int | None = 50
    p95_ms: int | None = None
    min_runs: int = 5
    window_minutes: int = 15


DEFAULT_LIMITS = Limits()


def limits_in_use(session: Session) -> tuple[Limits, dict[UUID, Limits]]:
    """Limites da instância e as exceções por config, que substituem todos os valores."""
    instance = DEFAULT_LIMITS
    exceptions: dict[UUID, Limits] = {}
    for row in session.scalars(select(AlertThreshold)):
        limits = Limits(row.error_rate_percent, row.p95_ms, row.min_runs, row.window_minutes)
        if row.agent_config_id is None:
            instance = limits
        else:
            exceptions[row.agent_config_id] = limits
    return instance, exceptions


def is_spike(runs: int, errors: int, limits: Limits = DEFAULT_LIMITS) -> bool:
    """Pico: o mínimo de runs na janela e a taxa de erro no limite ou acima."""
    if limits.error_rate_percent is None or runs < limits.min_runs:
        return False
    return errors * 100 >= limits.error_rate_percent * runs


def is_slow(answered: int, p95_ms: float | None, limits: Limits) -> bool:
    """Latência alta: o mínimo de respostas na janela e o p95 acima do limite."""
    if limits.p95_ms is None or p95_ms is None or answered < limits.min_runs:
        return False
    return p95_ms > limits.p95_ms


@dataclass(frozen=True)
class RecentRuns:
    config_id: UUID
    runs: int
    errors: int
    p95_ms: float | None

    @property
    def answered(self) -> int:
        return self.runs - self.errors


def recent_runs(session: Session, now: datetime, window_minutes: int) -> list[RecentRuns]:
    """Erros e p95 recentes por config, só de conversa: bloqueio não é erro e teste fica fora.

    O p95 é só das respostas: o erro costuma voltar rápido e esconderia a lentidão.
    """
    is_error = AgentRun.status == "error"
    p95 = func.percentile_cont(0.95).within_group(AgentRun.duration_ms)
    rows = session.execute(
        select(
            AgentRun.agent_config_id,
            func.count(AgentRun.id),
            func.count(AgentRun.id).filter(is_error),
            p95.filter(~is_error),
        )
        .where(
            AgentRun.created_at >= now - timedelta(minutes=window_minutes),
            AgentRun.status.in_(("success", "error")),
            AgentRun.is_conversation,
        )
        .group_by(AgentRun.agent_config_id)
    )
    return [
        RecentRuns(config_id, int(runs), int(errors), float(p95) if p95 is not None else None)
        for config_id, runs, errors, p95 in rows
    ]


def _notice_window(now: datetime, window_minutes: int) -> str:
    """Período em que o mesmo aviso sai uma vez só: uma hora ou a janela, a que for maior.

    Com janela de um dia, os mesmos erros seguem contando por um dia: avisar de hora em hora
    seria repetir a notícia.
    """
    hours = -(-window_minutes // 60)
    if hours <= 1:
        return now.strftime("%Y%m%d%H")
    return f"{hours}h{int(now.timestamp()) // (hours * 3600)}"


def _span(window_minutes: int) -> str:
    """Tamanho da janela no texto do aviso, em horas quando é hora cheia."""
    if window_minutes % 60:
        return f"nos últimos {window_minutes} minutos"
    hours = window_minutes // 60
    return "na última hora" if hours == 1 else f"nas últimas {hours} horas"


def _seconds(milliseconds: float) -> str:
    return f"{milliseconds / 1000:.1f} s".replace(".", ",")


def check_performance(session: Session, now: datetime) -> list[tuple[UUID, str]]:
    """Rodada do poller: aviso de pico de erro e de latência alta, um por período e config."""
    wanted = {event for event in (ERRORS_SPIKE, LATENCY_HIGH) if destinations_for(session, event)}
    if not wanted:
        return []
    instance, exceptions = limits_in_use(session)
    sent: list[tuple[UUID, str]] = []
    # uma leitura por janela diferente; cada config é olhado só na janela dele
    for window_minutes in sorted(
        {limits.window_minutes for limits in (instance, *exceptions.values())}
    ):
        for recent in recent_runs(session, now, window_minutes):
            limits = exceptions.get(recent.config_id, instance)
            if limits.window_minutes != window_minutes:
                continue
            for event in _broken_limits(recent, limits) & wanted:
                if _warn_performance(session, now, event, recent, limits):
                    sent.append((recent.config_id, event))
    return sent


def _broken_limits(recent: RecentRuns, limits: Limits) -> set[str]:
    broken = set()
    if is_spike(recent.runs, recent.errors, limits):
        broken.add(ERRORS_SPIKE)
    if is_slow(recent.answered, recent.p95_ms, limits):
        broken.add(LATENCY_HIGH)
    return broken


def _warn_performance(
    session: Session, now: datetime, event: str, recent: RecentRuns, limits: Limits
) -> bool:
    config = session.get(AgentConfig, recent.config_id)
    name = config.name if config is not None else str(recent.config_id)
    span = _span(limits.window_minutes)
    data: dict[str, Any] = {
        "config_id": str(recent.config_id),
        "config_name": name,
        "window_minutes": limits.window_minutes,
        "runs": recent.runs,
        "errors": recent.errors,
    }
    if event == ERRORS_SPIKE:
        percent = recent.errors / recent.runs * 100
        text = (
            f"Taxa de erro de {name} em {percent:.0f}% {span} "
            f"({recent.errors} de {recent.runs} runs)."
        )
    else:
        assert recent.p95_ms is not None and limits.p95_ms is not None
        data |= {"p95_ms": round(recent.p95_ms), "limit_ms": limits.p95_ms}
        text = (
            f"{name} está lento: 95% das respostas saíram em até {_seconds(recent.p95_ms)} {span}, "
            f"acima do limite de {_seconds(limits.p95_ms)}."
        )
    window = _notice_window(now, limits.window_minutes)
    return deliver_once(session, recent.config_id, event, window, now, data, text)


def check_channels(session: Session, now: datetime) -> list[UUID]:
    """Avisa quando um canal para de conseguir enviar: em geral, credencial vencida."""
    from app.channels.health import failing_channels

    if not destinations_for(session, CHANNEL_FAILING):
        return []
    sent: list[UUID] = []
    for failing in failing_channels(session, now - timedelta(days=1), CHANNEL_MIN_FAILURES):
        # um aviso por canal e por dia; a chave do aviso é do agente, então o canal entra na janela
        window = f"{now:%y%m%d}{failing.channel_id.hex[:10]}"
        if deliver_once(
            session,
            failing.config_id,
            CHANNEL_FAILING,
            window,
            now,
            {
                "channel_id": str(failing.channel_id),
                "channel_name": failing.name,
                "failures": failing.failures,
            },
            f"O canal {failing.name} não consegue enviar: {failing.failures} mensagens recusadas "
            "e nenhuma aceita depois. Confira a credencial em Canais.",
        ):
            sent.append(failing.channel_id)
    return sent


_last_cycle: float | None = None


def last_cycle_age(now_monotonic: float) -> float | None:
    """Segundos desde a última rodada do poller neste processo; None se nunca rodou."""
    return None if _last_cycle is None else now_monotonic - _last_cycle


def check_otlp_rejections(session: Session, now: datetime) -> None:
    """Avisa no máximo de hora em hora sobre lotes recusados no destino ativo."""
    from app.models.otlp_batch import OtlpBatch, OtlpDeliveryStats
    from app.otlp_queue import otlp_destination, otlp_endpoint
    from app.settings import get_settings

    settings = get_settings()
    endpoint = otlp_endpoint()
    if not endpoint or not settings.otel_export_enabled or not settings.tracing_enabled:
        return
    event = "otlp.rejected"
    if not destinations_for(session, event):
        return

    destination = otlp_destination(endpoint, settings.otel_export_content, settings.jwt_private_key)
    refused = session.scalar(
        select(OtlpBatch.batch_id)
        .where(
            OtlpBatch.destination == destination,
            OtlpBatch.payload.is_not(None),
            OtlpBatch.collector_refused,
        )
        .limit(1)
    )
    if refused is None:
        return

    session.execute(select(func.pg_advisory_xact_lock(0x4F544C51)))
    last_alert = session.scalar(select(func.max(OtlpDeliveryStats.last_rejection_alert_at)))
    if last_alert is not None and last_alert > now - timedelta(hours=1):
        return
    entry = insert(OtlpDeliveryStats).values(
        destination=destination,
        accepted_spans=0,
        rejected_spans=0,
        partial_batches=0,
        discarded_batches=0,
        last_rejection_alert_at=now,
    )
    session.execute(
        entry.on_conflict_do_update(
            index_elements=[OtlpDeliveryStats.destination],
            set_={"last_rejection_alert_at": now},
        )
    )
    session.commit()
    broadcast(
        session,
        event,
        {},
        "O coletor OTLP recusou a configuração. Os lotes continuam pendentes. "
        "A troca de credencial isola os lotes da configuração anterior.",
    )


def poll_once(now: datetime | None = None) -> None:
    """Executa as checagens periódicas, isolando falhas por checagem."""
    moment = now or datetime.now(UTC)
    from app.agents.review_timeout import expire_reviews
    from app.audit import purge_daily
    from app.audit_export import check_audit_export
    from app.caller_budget import check_caller_budgets
    from app.data_subjects import check_requests
    from app.evals.notify import warn_waiting_acceptance
    from app.evals.runner import check_stale_runs
    from app.heartbeat import beat
    from app.instance_budget import check_instance_budget
    from app.integration_expiry import check_expiring_credentials
    from app.job_queue import check_jobs
    from app.problem_alerts import check_knowledge, check_mcp_contracts
    from app.reconciliation import check_divergence
    from app.retention import check_retention
    from app.user_sessions import purge_sessions_daily
    from app.waiting_alerts import check_waiting

    checks = (
        # prazo da decisão humana vencido (Fase 44); não manda aviso, só cancela o run
        expire_reviews,
        check_waiting,
        check_stale_runs,
        warn_waiting_acceptance,
        check_budgets,
        check_caller_budgets,
        check_instance_budget,
        check_performance,
        check_knowledge,
        check_mcp_contracts,
        check_channels,
        check_expiring_credentials,
        check_requests,
        check_jobs,
        check_divergence,
        check_otlp_rejections,
        check_audit_export,
        purge_daily,
        check_retention,
        purge_sessions_daily,
    )
    for check in checks:
        try:
            with Session(get_engine()) as session:
                check(session, moment)
        except Exception as exc:
            logger.warning(
                "falha na checagem de avisos", extra={"check": check.__name__, "error": str(exc)}
            )
    global _last_cycle
    _last_cycle = time.monotonic()
    beat("poller")
