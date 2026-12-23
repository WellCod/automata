"""Liberação gradual de versão (ADR-0040): ligar, comparar, promover e desligar o canário."""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.agents.canary import MAX_PERCENT
from app.audit import note
from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.evals.gate import draft_verdict
from app.models.config import AgentConfig, AgentConfigVersion
from app.models.eval import EvalRun
from app.models.run import AgentRun
from app.models.usage import UsageEvent
from app.repositories.config import ConfigRepository
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.mcp_server import McpServerRepository
from app.routers.configs import require_mcp_version_policy
from app.schemas.config import ConfigPayload, ConfigPayloadStatus
from app.services.config import ConfigService, stop_canary

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/configs/{config_id}/canary", tags=["canary"])
_READ = [Depends(require_scopes(Scope.CONFIGS_READ))]
_PUBLISH = [Depends(require_scopes(Scope.CONFIGS_PUBLISH))]


class CanaryStart(BaseModel):
    # vazio publica o rascunho como versão nova, sem mover a vigente
    version_id: UUID | None = None
    percent: int = Field(ge=1, le=MAX_PERCENT)


class CanaryPercent(BaseModel):
    percent: int = Field(ge=1, le=MAX_PERCENT)


class SuiteResult(BaseModel):
    status: str
    total: int
    passed: int
    failed: int
    created_at: datetime


class VersionStats(BaseModel):
    version_id: UUID
    version_number: int
    runs: int
    errors: int
    error_rate: float
    p50_ms: float | None
    p95_ms: float | None
    avg_cost: float | None
    suite: SuiteResult | None


class CanaryState(BaseModel):
    active: bool
    percent: int | None
    started_at: datetime | None
    current: VersionStats | None
    canary: VersionStats | None


def _config_or_404(session: Session, config_id: UUID, lock: bool = False) -> AgentConfig:
    # escrita trava a linha: dois inícios simultâneos publicariam duas versões, e promover
    # junto com publicar deixaria canário sobre a vigente nova (Fase 49)
    config = (
        session.get(AgentConfig, config_id, with_for_update=True, populate_existing=True)
        if lock
        else ConfigRepository(session).get_config(config_id)
    )
    if config is None:
        raise HTTPException(status_code=404, detail="Config não encontrada")
    if config.kind not in ("agent", "team"):
        raise HTTPException(status_code=422, detail="Canário vale para agente e time")
    return config


def version_stats(
    session: Session, config_id: UUID, version: AgentConfigVersion, since: datetime | None
) -> VersionStats:
    """Conversas da versão desde o início do canário; testes da suíte ficam fora."""
    run_filters: list[Any] = [
        AgentRun.agent_config_id == config_id,
        AgentRun.version_id == version.id,
        AgentRun.eval_run_id.is_(None),
        # run filho (etapa de workflow) não é conversa do agente
        AgentRun.parent_run_id.is_(None),
    ]
    if since is not None:
        run_filters.append(AgentRun.created_at >= since)
    run_totals = session.execute(
        select(
            func.count(AgentRun.id),
            func.coalesce(func.sum(case((AgentRun.status == "error", 1), else_=0)), 0),
            func.percentile_cont(0.5).within_group(AgentRun.duration_ms),
            func.percentile_cont(0.95).within_group(AgentRun.duration_ms),
        ).where(*run_filters)
    ).one()
    runs, errors = int(run_totals[0]), int(run_totals[1])
    total_cost = session.scalar(
        select(func.sum(UsageEvent.cost)).where(
            UsageEvent.run_id.in_(select(AgentRun.run_id).where(*run_filters))
        )
    )
    latest_suite_run = session.scalars(
        select(EvalRun)
        .where(EvalRun.version_id == version.id, EvalRun.is_case_retry.is_(False))
        .order_by(EvalRun.created_at.desc())
        .limit(1)
    ).first()
    return VersionStats(
        version_id=version.id,
        version_number=version.version_number,
        runs=runs,
        errors=errors,
        error_rate=errors / runs if runs else 0.0,
        p50_ms=float(run_totals[2]) if run_totals[2] is not None else None,
        p95_ms=float(run_totals[3]) if run_totals[3] is not None else None,
        avg_cost=float(total_cost) / runs if total_cost is not None and runs else None,
        suite=SuiteResult(
            status=latest_suite_run.status,
            total=latest_suite_run.total,
            passed=latest_suite_run.passed,
            failed=latest_suite_run.failed,
            created_at=latest_suite_run.created_at,
        )
        if latest_suite_run is not None
        else None,
    )


def _state(session: Session, config: AgentConfig) -> CanaryState:
    """Estado do canário com os números da vigente e do canário no mesmo intervalo."""
    config_repo = ConfigRepository(session)
    since = config.canary_started_at
    current = (
        config_repo.get_version(config.current_version_id) if config.current_version_id else None
    )
    canary = config_repo.get_version(config.canary_version_id) if config.canary_version_id else None
    return CanaryState(
        active=canary is not None,
        percent=config.canary_percent,
        started_at=since,
        current=version_stats(session, config.id, current, since) if current else None,
        canary=version_stats(session, config.id, canary, since) if canary else None,
    )


@router.get("", response_model=CanaryState, dependencies=_READ)
def get_canary(config_id: UUID, session: SessionDep) -> CanaryState:
    return _state(session, _config_or_404(session, config_id))


def _ensure_canary_can_start(config: AgentConfig) -> None:
    if config.archived_at is not None:
        # ligado aqui, começaria a atender sozinho ao desarquivar (ADR-0055)
        raise HTTPException(status_code=409, detail="Desarquive antes de ligar um canário")
    if config.canary_version_id is not None:
        raise HTTPException(status_code=409, detail="Já há um canário; promova ou desligue antes")
    if config.current_version_id is None:
        raise HTTPException(status_code=409, detail="Publique uma primeira versão antes")


def _published_candidate(
    config: AgentConfig, repository: ConfigRepository, version_id: UUID
) -> AgentConfigVersion:
    version = repository.get_version(version_id)
    if (
        version is None
        or version.config_id != config.id
        or version.status != ConfigPayloadStatus.published
    ):
        raise HTTPException(status_code=422, detail="Versão publicada deste config não encontrada")
    if version.id == config.current_version_id:
        raise HTTPException(status_code=422, detail="Essa já é a versão vigente")
    return version


def _published_payload(session: Session, config_id: UUID, version_id: UUID) -> ConfigPayload:
    config = _config_or_404(session, config_id)
    _ensure_canary_can_start(config)
    version = _published_candidate(config, ConfigRepository(session), version_id)
    return ConfigPayload.model_validate(version.payload)


def _check_activation(session: Session, config: AgentConfig, version: AgentConfigVersion) -> None:
    """Mesmas regras da publicação sobre times e workflows que usam este config."""
    service = ConfigService(ConfigRepository(session), McpServerRepository(session))
    try:
        service.check_activation(config, ConfigPayload.model_validate(version.payload))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _require_compatible_mcp(session: Session, payload: ConfigPayload) -> None:
    service = ConfigService(ConfigRepository(session), McpServerRepository(session))
    issues = await service.version_mcp_issues(payload)
    if issues:
        raise HTTPException(status_code=409, detail=" ".join(issues))


@router.post("", response_model=CanaryState, status_code=201, dependencies=_PUBLISH)
async def start_canary(
    config_id: UUID, body: CanaryStart, session: SessionDep, request: Request
) -> CanaryState:
    """Liga o canário com uma versão publicada ou com o rascunho publicado na hora."""
    if body.version_id is not None:
        # Consulta o MCP antes de travar a configuração. A versão publicada é imutável.
        payload = await run_in_threadpool(_published_payload, session, config_id, body.version_id)
        await _require_compatible_mcp(session, payload)
    return await run_in_threadpool(_activate_canary, config_id, body, session, request)


def _activate_canary(
    config_id: UUID, body: CanaryStart, session: Session, request: Request
) -> CanaryState:
    config = _config_or_404(session, config_id, lock=True)
    _ensure_canary_can_start(config)
    require_mcp_version_policy(request, config, body.version_id or config.draft_version_id, session)
    config_repo = ConfigRepository(session)
    if body.version_id is None:
        # mesmo gate da publicação: o canário recebe conversa de verdade
        if config.require_passing_evals:
            verdict = draft_verdict(session, config)
            if not verdict.ok:
                raise HTTPException(
                    status_code=409, detail=f"Canário exige a suíte verde: {verdict.reason}"
                )
        service = ConfigService(
            config_repo, McpServerRepository(session), KnowledgeBaseRepository(session)
        )
        try:
            version = service.publish_canary(config_id, author="panel")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        version = _published_candidate(config, config_repo, body.version_id)
        _check_activation(session, config, version)
    config.canary_version_id = version.id
    config.canary_percent = body.percent
    config.canary_started_at = datetime.now(UTC)
    session.commit()
    note(
        request, canary_version=version.id, percent=body.percent, from_draft=body.version_id is None
    )
    logger.info(
        "canário ligado",
        extra={"config_id": str(config_id), "version_id": str(version.id), "percent": body.percent},
    )
    return _state(session, config)


def _active_canary(config: AgentConfig) -> UUID:
    if config.canary_version_id is None:
        raise HTTPException(status_code=409, detail="Não há canário ligado")
    return config.canary_version_id


def _ensure_same_canary(config: AgentConfig, version_id: UUID, started_at: datetime | None) -> None:
    if config.canary_version_id != version_id or config.canary_started_at != started_at:
        raise HTTPException(
            status_code=409, detail="O canário mudou durante a verificação. Confirme novamente."
        )


def _canary_payload(session: Session, config: AgentConfig, version_id: UUID) -> ConfigPayload:
    version = _published_candidate(config, ConfigRepository(session), version_id)
    return ConfigPayload.model_validate(version.payload)


def _percentage_candidate(
    session: Session, config_id: UUID, percent: int
) -> tuple[UUID, datetime | None, ConfigPayload | None]:
    config = _config_or_404(session, config_id)
    version_id = _active_canary(config)
    payload = (
        _canary_payload(session, config, version_id)
        if percent > (config.canary_percent or 0)
        else None
    )
    return version_id, config.canary_started_at, payload


@router.patch("", response_model=CanaryState, dependencies=_PUBLISH)
async def change_percent(
    config_id: UUID, body: CanaryPercent, session: SessionDep, request: Request
) -> CanaryState:
    version_id, started_at, payload = await run_in_threadpool(
        _percentage_candidate, session, config_id, body.percent
    )
    if payload is not None:
        await _require_compatible_mcp(session, payload)
    return await run_in_threadpool(
        _set_canary_percent,
        session,
        config_id,
        version_id,
        started_at,
        body.percent,
        payload is not None,
        request,
    )


def _set_canary_percent(
    session: Session,
    config_id: UUID,
    version_id: UUID,
    started_at: datetime | None,
    percent: int,
    checked: bool,
    request: Request,
) -> CanaryState:
    config = _config_or_404(session, config_id, lock=True)
    _ensure_same_canary(config, version_id, started_at)
    # Uma redução concorrente pode transformar este pedido em aumento.
    if not checked and percent > (config.canary_percent or 0):
        raise HTTPException(
            status_code=409, detail="O percentual do canário mudou. Ajuste novamente."
        )
    if percent > (config.canary_percent or 0):
        require_mcp_version_policy(request, config, version_id, session)
    note(request, percent_before=config.canary_percent, percent_after=percent)
    config.canary_percent = percent
    session.commit()
    return _state(session, config)


def _promotion_candidate(
    session: Session, config_id: UUID
) -> tuple[UUID, datetime | None, ConfigPayload]:
    config = _config_or_404(session, config_id)
    version_id = _active_canary(config)
    return version_id, config.canary_started_at, _canary_payload(session, config, version_id)


@router.post("/promote", response_model=CanaryState, dependencies=_PUBLISH)
async def promote(config_id: UUID, session: SessionDep, request: Request) -> CanaryState:
    """Revalida as ferramentas do canário antes de torná-lo vigente."""
    version_id, started_at, payload = await run_in_threadpool(
        _promotion_candidate, session, config_id
    )
    await _require_compatible_mcp(session, payload)
    return await run_in_threadpool(
        _promote_canary, session, config_id, version_id, started_at, request
    )


def _promote_canary(
    session: Session, config_id: UUID, promoted: UUID, started_at: datetime | None, request: Request
) -> CanaryState:
    config = _config_or_404(session, config_id, lock=True)
    _ensure_same_canary(config, promoted, started_at)
    require_mcp_version_policy(request, config, promoted, session)
    # um workflow pode ter passado a usar este config depois de o canário ligar
    _check_activation(
        session, config, _published_candidate(config, ConfigRepository(session), promoted)
    )
    note(request, current_before=config.current_version_id, current_after=promoted)
    ConfigRepository(session).set_current_version(config, promoted)
    stop_canary(config)
    session.commit()
    request.app.state.published_agents.sync()
    logger.info(
        "canário promovido", extra={"config_id": str(config_id), "version_id": str(promoted)}
    )
    return _state(session, config)


@router.delete("", response_model=CanaryState, dependencies=_PUBLISH)
def stop(config_id: UUID, session: SessionDep, request: Request) -> CanaryState:
    """Desliga o canário; a vigente volta a receber todas as conversas."""
    config = _config_or_404(session, config_id, lock=True)
    if config.canary_version_id is None:
        raise HTTPException(status_code=409, detail="Não há canário ligado")
    note(request, canary_version=config.canary_version_id, percent=config.canary_percent)
    stop_canary(config)
    session.commit()
    return _state(session, config)
