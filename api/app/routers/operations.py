"""Resumos das pendências operacionais, sem conteúdo da execução nem segredos."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import func, select

from app.authz import Scope, require_scopes, sees_everyone
from app.db import SessionDep
from app.models.config import AgentConfig
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_connector import KnowledgeConnector
from app.models.run import AgentRun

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
    """Erros recentes de execuções reais. Quem não é owner vê somente as próprias."""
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
