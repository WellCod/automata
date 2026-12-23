"""Resumos das pendências operacionais, sem conteúdo da execução nem segredos."""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.authz import Scope, require_scopes, sees_everyone
from app.channels.health import failing_channels
from app.db import SessionDep
from app.models.config import AgentConfig
from app.models.eval import EvalSchedule
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_connector import KnowledgeConnector
from app.models.otlp_batch import OtlpBatch, OtlpDeliveryStats
from app.models.run import AgentRun
from app.otlp_queue import otlp_destination, otlp_endpoint
from app.settings import get_settings

router = APIRouter(prefix="/api/v1/operations", tags=["operations"])
_LIMIT = 12


class FailedRun(BaseModel):
    id: UUID
    config_id: UUID
    name: str
    kind: str
    created_at: datetime


class FailedSync(BaseModel):
    id: UUID
    base_id: UUID
    base_name: str
    name: str
    last_sync_at: datetime | None


@router.get(
    "/failed-runs",
    response_model=list[FailedRun],
    dependencies=[Depends(require_scopes(Scope.METRICS_READ, Scope.CONFIGS_READ))],
)
def failed_runs(request: Request, session: SessionDep) -> list[FailedRun]:
    """Erros recentes de execuções reais. Quem não é owner vê somente as próprias.

    A etapa que derrubou o workflow fica de fora: a falha do workflow já está na lista.
    """
    parent = aliased(AgentRun)
    failed_parent = (
        select(1).where(parent.run_id == AgentRun.parent_run_id, parent.status == "error").exists()
    )
    query = (
        select(
            AgentRun.id,
            AgentRun.agent_config_id.label("config_id"),
            AgentConfig.name,
            AgentConfig.kind,
            AgentRun.created_at,
        )
        .join(AgentConfig, AgentConfig.id == AgentRun.agent_config_id)
        .where(
            AgentRun.status == "error",
            AgentRun.eval_run_id.is_(None),
            ~failed_parent,
            AgentRun.created_at >= datetime.now(UTC) - timedelta(days=7),
        )
    )
    if not sees_everyone(request):
        query = query.where(AgentRun.user_id == (getattr(request.state, "user_id", None) or ""))
    rows = session.execute(query.order_by(AgentRun.created_at.desc(), AgentRun.id).limit(_LIMIT))
    return [FailedRun.model_validate(row) for row in rows.mappings()]


@router.get(
    "/failed-syncs",
    response_model=list[FailedSync],
    dependencies=[Depends(require_scopes(Scope.KNOWLEDGE_READ))],
)
def failed_syncs(session: SessionDep) -> list[FailedSync]:
    """Conectores cuja sincronização mais recente falhou."""
    query = (
        select(
            KnowledgeConnector.id,
            KnowledgeConnector.base_id,
            KnowledgeBase.name.label("base_name"),
            KnowledgeConnector.name,
            KnowledgeConnector.last_sync_at,
        )
        .join(KnowledgeBase, KnowledgeBase.id == KnowledgeConnector.base_id)
        .where(KnowledgeConnector.last_status == "failed")
        .order_by(
            func.coalesce(KnowledgeConnector.last_sync_at, KnowledgeConnector.created_at).desc(),
            KnowledgeConnector.id,
        )
        .limit(_LIMIT)
    )
    return [FailedSync.model_validate(row) for row in session.execute(query).mappings()]


class FailedChannel(BaseModel):
    id: UUID
    name: str
    failures: int
    last_error: str | None
    last_failure_at: datetime


@router.get(
    "/failed-channels",
    response_model=list[FailedChannel],
    dependencies=[Depends(require_scopes(Scope.METRICS_READ))],
)
def failed_channels(session: SessionDep) -> list[FailedChannel]:
    """Canais com envios recusados nas últimas 24 horas e nenhum aceito depois."""
    since = datetime.now(UTC) - timedelta(days=1)
    return [
        FailedChannel(
            id=failing.channel_id,
            name=failing.name,
            failures=failing.failures,
            last_error=failing.last_error,
            last_failure_at=failing.last_failure_at,
        )
        for failing in failing_channels(session, since)[:_LIMIT]
    ]


class StoppedSuite(BaseModel):
    config_id: UUID
    name: str
    kind: str
    blocked_at: datetime


@router.get(
    "/stopped-suites",
    response_model=list[StoppedSuite],
    dependencies=[Depends(require_scopes(Scope.EVALS_READ))],
)
def stopped_suites(session: SessionDep) -> list[StoppedSuite]:
    """Suítes agendadas paradas à espera do aceite de ferramentas reais (ADR-0064)."""
    query = (
        select(
            EvalSchedule.agent_config_id.label("config_id"),
            AgentConfig.name,
            AgentConfig.kind,
            EvalSchedule.blocked_at,
        )
        .join(AgentConfig, AgentConfig.id == EvalSchedule.agent_config_id)
        .where(
            EvalSchedule.enabled.is_(True),
            EvalSchedule.blocked_at.is_not(None),
            AgentConfig.archived_at.is_(None),
        )
        .order_by(EvalSchedule.blocked_at, EvalSchedule.agent_config_id)
        .limit(_LIMIT)
    )
    return [StoppedSuite.model_validate(row) for row in session.execute(query).mappings()]


class OtlpQueueHealth(BaseModel):
    status: Literal["disabled", "misconfigured", "idle", "pending"]
    pending_batches: int = 0
    isolated_batches: int = 0
    oldest_pending_at: datetime | None = None
    oldest_isolated_at: datetime | None = None
    accepted_spans: int = 0
    rejected_spans: int = 0
    partial_batches: int = 0
    discarded_batches: int = 0
    last_delivery_at: datetime | None = None


@router.get("/otlp-queue", dependencies=[Depends(require_scopes(Scope.METRICS_READ))])
def otlp_queue_health(session: SessionDep) -> OtlpQueueHealth:
    """Indicadores do destino configurado e total de pendências de outros destinos."""
    settings = get_settings()
    if not settings.otel_export_enabled:
        return OtlpQueueHealth(status="disabled")
    endpoint = otlp_endpoint()
    if not endpoint or not settings.tracing_enabled:
        return OtlpQueueHealth(status="misconfigured")
    destination = otlp_destination(endpoint, settings.otel_export_content, settings.jwt_private_key)
    active = OtlpBatch.destination == destination
    inactive = OtlpBatch.destination != destination
    count, oldest, isolated, oldest_isolated = session.execute(
        select(
            func.count().filter(active),
            func.min(OtlpBatch.enqueued_at).filter(active),
            func.count().filter(inactive),
            func.min(OtlpBatch.enqueued_at).filter(inactive),
        ).where(OtlpBatch.payload.is_not(None))
    ).one()
    stats = session.get(OtlpDeliveryStats, destination)
    return OtlpQueueHealth(
        status="pending" if count else "idle",
        pending_batches=count,
        isolated_batches=isolated,
        oldest_pending_at=oldest,
        oldest_isolated_at=oldest_isolated,
        accepted_spans=stats.accepted_spans if stats else 0,
        rejected_spans=stats.rejected_spans if stats else 0,
        partial_batches=stats.partial_batches if stats else 0,
        discarded_batches=stats.discarded_batches if stats else 0,
        last_delivery_at=stats.last_delivery_at if stats else None,
    )
