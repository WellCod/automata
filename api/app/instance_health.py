"""Situação de cada parte da instância e o que falta implantar (ADR-0053).

Só leitura: a página não executa nada, não fala com o Docker e não repara o que achar. O
backup roda em outro container e avisa por um arquivo num volume comum, montado aqui
somente para leitura.
"""

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import audit_export, job_queue, mailer
from app.agents.models_map import demo_replay, key_env_of, supported_models
from app.agents.shutdowns import is_retired, shutdown_of
from app.alerts import CHANNEL_MIN_FAILURES
from app.channels.health import failing_channels
from app.heartbeat import POLLER_STALE_S
from app.instance_budget import published_models
from app.models.alert import AlertDestination
from app.models.channel import Channel, ChannelMessage
from app.models.config import AgentConfig
from app.models.ingest_job import IngestJob
from app.models.instance import InstanceHeartbeat
from app.models.user import User, UserRole
from app.settings import get_settings

logger = logging.getLogger(__name__)

PartKey = Literal[
    "database",
    "poller",
    "ingest_worker",
    "retention",
    "backup",
    "queue",
    "channels",
    "audit_export",
    "models",
]
# attention: ainda não dá para dizer que funciona. off: desligada na configuração
PartStatus = Literal["ok", "attention", "failing", "off"]
SetupKey = Literal[
    "model_key", "published_agent", "backup", "email", "alert_destination", "password_changed"
]

# volume do serviço `backup` do docker-compose.yml, montado sem escrita na API
BACKUP_STATUS_DIR = Path("/backup-status")

# o poller roda de minuto em minuto, e o worker bate a cada 5 min durante um job longo
WORKER_STALE_AFTER = timedelta(minutes=10)
# trabalho diário, com folga para a duração dele
DAILY_STALE_AFTER = timedelta(hours=26)
QUEUE_WAIT_LIMIT = timedelta(minutes=15)
RECENT = timedelta(hours=24)


@dataclass(frozen=True)
class PartHealth:
    key: PartKey
    status: PartStatus
    message: str
    last_ok_at: datetime | None = None


def _size_text(size_bytes: int) -> str:
    """Tamanho em MB ou GB, com vírgula decimal."""
    megabytes = size_bytes / 1024**2
    if megabytes < 1024:
        return f"{megabytes:.0f} MB"
    return f"{megabytes / 1024:.1f} GB".replace(".", ",")


def _count_text(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"


def _from_last_run(
    key: PartKey,
    last_ok_at: datetime | None,
    last_failed_at: datetime | None,
    now: datetime,
    stale_after: timedelta,
    ok_message: str,
) -> PartHealth:
    """Situação de quem trabalha sozinho, pela última vez que funcionou e que falhou."""
    # no mesmo segundo vale a falha: o backup registra o envio e só depois a retenção
    if last_failed_at is not None and (last_ok_at is None or last_failed_at >= last_ok_at):
        return PartHealth(key, "failing", "A última rodada falhou. Veja o log.", last_ok_at)
    if last_ok_at is None:
        return PartHealth(key, "attention", "Ligado, mas ainda não rodou nenhuma vez.")
    if now - last_ok_at > stale_after:
        return PartHealth(key, "failing", "Parou de rodar.", last_ok_at)
    return PartHealth(key, "ok", ok_message, last_ok_at)


def _heartbeat(session: Session, part: str) -> tuple[datetime | None, datetime | None]:
    row = session.get(InstanceHeartbeat, part)
    return (row.last_ok_at, row.last_failed_at) if row is not None else (None, None)


def poller_enabled() -> bool:
    """O laço do poller não sobe no modo demo nem com EVAL_SCHEDULER_ENABLED=false."""
    return get_settings().eval_scheduler_enabled and not demo_replay()


def _database(session: Session, now: datetime) -> PartHealth:
    size_bytes = session.scalar(text("SELECT pg_database_size(current_database())"))
    return PartHealth("database", "ok", f"Ocupa {_size_text(int(size_bytes or 0))}.", now)


def _poller(session: Session, now: datetime) -> PartHealth:
    if not poller_enabled():
        return PartHealth(
            "poller", "off", "Desligado na configuração: sem avisos, suítes agendadas e retenção."
        )
    return _from_last_run(
        "poller",
        *_heartbeat(session, "poller"),
        now,
        timedelta(seconds=POLLER_STALE_S),
        "Avisos, suítes agendadas e retenção em dia.",
    )


def _ingest_worker(session: Session, now: datetime) -> PartHealth:
    if not get_settings().ingest_worker:
        return PartHealth(
            "ingest_worker", "off", "Desligado na configuração: a própria API indexa."
        )
    queued = session.scalar(select(func.count(IngestJob.id)).where(IngestJob.status == "queued"))
    return _from_last_run(
        "ingest_worker",
        *_heartbeat(session, "ingest_worker"),
        now,
        WORKER_STALE_AFTER,
        f"{_count_text(int(queued or 0), 'trabalho', 'trabalhos')} na fila.",
    )


def _retention(session: Session, now: datetime) -> PartHealth:
    days = get_settings().conversation_retention_days
    if days <= 0:
        return PartHealth(
            "retention", "off", "Desligada na configuração: as conversas ficam para sempre."
        )
    if not poller_enabled():
        # prazo configurado e nada que o cumpra: não é o mesmo que desligado
        return PartHealth(
            "retention",
            "failing",
            f"Prazo de {days} dias configurado, mas o poller, que apaga, está desligado.",
        )
    return _from_last_run(
        "retention",
        *_heartbeat(session, "retention"),
        now,
        DAILY_STALE_AFTER,
        f"Conversas com mais de {_count_text(days, 'dia', 'dias')} são apagadas.",
    )


def _status_time(name: str) -> datetime | None:
    """Instante gravado pelo container de backup; None sem arquivo ou com conteúdo inválido."""
    try:
        with (BACKUP_STATUS_DIR / name).open(encoding="utf-8") as status_file:
            written_at = datetime.fromisoformat(status_file.read(64).strip())
    except OSError, ValueError:
        return None
    return written_at if written_at.tzinfo is not None else None


def _backup(session: Session, now: datetime) -> PartHealth:
    if not os.environ.get("BACKUP_BUCKET"):
        return PartHealth("backup", "off", "Desligado na configuração: BACKUP_BUCKET vazio.")
    return _from_last_run(
        "backup",
        _status_time("last-success"),
        _status_time("last-failure"),
        now,
        DAILY_STALE_AFTER,
        "Último backup enviado para o bucket.",
    )


def _queue(session: Session, now: datetime) -> PartHealth:
    if not job_queue.durable():
        return PartHealth(
            "queue", "off", "Desligada na configuração: runs em background só em memória."
        )
    jobs = job_queue.jobs_db()
    waiting, waiting_count = jobs.list_jobs(
        status="queued", limit=1, sort_by="created_at", sort_order="asc"
    )
    failed, _ = jobs.list_jobs(status="failed", limit=100, sort_by="updated_at")
    completed, _ = jobs.list_jobs(status="completed", limit=1, sort_by="updated_at")
    last_ok_at = job_queue.when(completed[0].get("completed_at")) if completed else None
    message = f"{_count_text(waiting_count, 'execução', 'execuções')} na fila."
    oldest = job_queue.when(waiting[0]["created_at"]) if waiting else None
    if oldest is not None and now - oldest > QUEUE_WAIT_LIMIT:
        return PartHealth(
            "queue", "failing", f"{message} A mais antiga espera há mais de 15 minutos.", last_ok_at
        )
    recent_failures = sum(
        1
        for job in failed
        if (failed_at := job_queue.when(job.get("completed_at") or job.get("updated_at")))
        and now - failed_at <= RECENT
    )
    if recent_failures:
        failures_text = _count_text(recent_failures, "falhou", "falharam")
        return PartHealth(
            "queue", "attention", f"{message} {failures_text} nas últimas 24 horas.", last_ok_at
        )
    return PartHealth("queue", "ok", message, last_ok_at)


def _channels(session: Session, now: datetime) -> PartHealth:
    enabled = session.scalar(select(func.count(Channel.id)).where(Channel.enabled)) or 0
    if not enabled:
        return PartHealth("channels", "off", "Nenhum canal ligado.")
    last_sent_at = session.scalar(
        select(func.max(ChannelMessage.created_at)).where(
            ChannelMessage.direction == "out", ChannelMessage.status == "sent"
        )
    )
    failing = failing_channels(session, now - RECENT)
    if failing:
        names = ", ".join(channel.name for channel in failing)
        # recusa isolada pode ser só daquele destinatário; o limite é o mesmo do aviso por
        # webhook, para a página e o aviso não discordarem
        persistent = any(channel.failures >= CHANNEL_MIN_FAILURES for channel in failing)
        return PartHealth(
            "channels",
            "failing" if persistent else "attention",
            f"Envio recusado em: {names}.",
            last_sent_at,
        )
    return PartHealth(
        "channels",
        "ok",
        f"{_count_text(enabled, 'canal ligado', 'canais ligados')}, sem envio recusado.",
        last_sent_at,
    )


def _audit_export(session: Session, now: datetime) -> PartHealth:
    """Envio da trilha: último lote aceito, atraso e motivo da última falha (ADR-0062)."""
    state = audit_export.read_state(session)
    if state is None:
        return PartHealth("audit_export", "off", "Nenhum destino configurado em Auditoria.")
    backlog = state.backlog
    waiting = "Nada na fila."
    late = False
    if backlog.oldest_at is not None:
        delay = max(now - backlog.oldest_at, timedelta())
        # quem começou do início manda eventos antigos por um tempo: com lote aceito há pouco,
        # é fila andando, não atraso
        last_progress = state.last_sent_at or state.start_from
        late = (
            delay > audit_export.LATE_AFTER
            and last_progress is not None
            and now - last_progress > audit_export.LATE_AFTER
        )
        waiting = f"{backlog.count_text()} na fila, o mais antigo há {_delay_text(delay)}."
    # perda antiga continua na página Auditoria; aqui ela não pode acusar atenção para sempre
    recent_loss = state.lost_at is not None and now - state.lost_at <= timedelta(days=30)
    lost = f" A retenção apagou sem o destino receber: {state.lost_events}." if recent_loss else ""
    status: PartStatus
    if not state.enabled:
        status, message = "attention", f"Pausado. {waiting}"
    elif not poller_enabled():
        status, message = "failing", f"O poller, que envia, está desligado. {waiting}"
    elif state.failures:
        persistent = late or state.failures >= audit_export.ALERT_AFTER_FAILURES
        status = "failing" if persistent else "attention"
        message = f"A última tentativa falhou ({state.last_error}). {waiting}"
    else:
        status, message = ("failing" if late else "attention" if lost else "ok"), waiting
    return PartHealth("audit_export", status, f"{message}{lost}", state.last_sent_at)


def _models(session: Session, now: datetime) -> PartHealth:
    """Modelo publicado que o provedor já desligou ou marcou para desligar (ADR-0068)."""
    if demo_replay():
        return PartHealth("models", "off", "O modo demo não chama provedor.")
    retired: list[str] = []
    leaving: list[str] = []
    for model_id in sorted(published_models(session)):
        shutdown = shutdown_of(model_id)
        if shutdown is None:
            continue
        is_gone = is_retired(model_id, now.date())
        verb = "saiu" if is_gone else "sai"
        (retired if is_gone else leaving).append(
            f"{model_id} {verb} em {shutdown.shutdown_on:%d/%m/%Y}, troque por {shutdown.successor}"
        )
    if not retired and not leaving:
        return PartHealth("models", "ok", "Nenhum modelo publicado com data para sair.")
    status: PartStatus = "failing" if retired else "attention"
    return PartHealth("models", status, f"{'; '.join([*retired, *leaving])}.")


def _delay_text(delay: timedelta) -> str:
    """Atraso na maior unidade que couber: minutos, horas ou dias."""
    minutes = int(delay.total_seconds() // 60)
    if minutes < 60:
        return _count_text(max(minutes, 1), "minuto", "minutos")
    if minutes < 48 * 60:
        return _count_text(minutes // 60, "hora", "horas")
    return _count_text(minutes // (24 * 60), "dia", "dias")


_CHECKS: tuple[tuple[PartKey, Callable[[Session, datetime], PartHealth]], ...] = (
    ("database", _database),
    ("poller", _poller),
    ("ingest_worker", _ingest_worker),
    ("retention", _retention),
    ("backup", _backup),
    ("queue", _queue),
    ("channels", _channels),
    ("audit_export", _audit_export),
    ("models", _models),
)


def read_parts(session: Session, now: datetime | None = None) -> list[PartHealth]:
    """Situação de todas as partes; a consulta que falha derruba só a parte dela."""
    moment = now or datetime.now(UTC)
    parts: list[PartHealth] = []
    for key, check in _CHECKS:
        try:
            parts.append(check(session, moment))
        except Exception as exc:
            session.rollback()
            logger.warning(
                "parte da saúde não pôde ser lida",
                extra={"part": key, "error_type": type(exc).__name__},
            )
            parts.append(PartHealth(key, "failing", "Não foi possível consultar. Veja o log."))
    return parts


def setup_steps(session: Session, now: datetime | None = None) -> dict[SetupKey, bool]:
    """O que falta para a instância atender, calculado do estado real, sem marcação manual."""
    moment = now or datetime.now(UTC)
    owner_with_initial_password = session.scalar(
        select(User.id)
        .where(User.role == UserRole.owner, User.is_active, User.must_change_password)
        .limit(1)
    )
    published = session.scalar(
        select(AgentConfig.id)
        .where(AgentConfig.current_version_id.is_not(None), AgentConfig.archived_at.is_(None))
        .limit(1)
    )
    destination = session.scalar(select(AlertDestination.id).limit(1))
    return {
        "password_changed": owner_with_initial_password is None,
        "model_key": demo_replay()
        or any(os.environ.get(key_env_of(model_id)) for model_id in supported_models()),
        "published_agent": published is not None,
        # bucket preenchido não basta: conta o backup que chegou lá
        "backup": _backup(session, moment).status == "ok",
        "email": mailer.configured(),
        "alert_destination": destination is not None,
    }
