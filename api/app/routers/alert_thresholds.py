"""Limites dos avisos de erro e de latência (ADR-0065): os da instância e as exceções."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.alerts import DEFAULT_LIMITS
from app.audit import note
from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.models.alert import AlertThreshold
from app.models.config import AgentConfig
from app.repositories.user import emails_by_id
from app.schemas.alert_threshold import (
    AgentAlertLimits,
    AlertLimits,
    AlertLimitsResponse,
    InstanceAlertLimits,
)

router = APIRouter(
    prefix="/api/v1/alert-thresholds",
    tags=["alerts"],
    dependencies=[Depends(require_scopes(Scope.INTEGRATIONS_WRITE))],
)


def _limits(row: AlertThreshold) -> dict[str, Any]:
    return {
        "error_rate_percent": row.error_rate_percent,
        "p95_ms": row.p95_ms,
        "min_runs": row.min_runs,
        "window_minutes": row.window_minutes,
    }


def _find(session: Session, config_id: UUID | None) -> AlertThreshold | None:
    return session.scalar(
        select(AlertThreshold).where(AlertThreshold.agent_config_id.is_not_distinct_from(config_id))
    )


def _response(session: Session) -> AlertLimitsResponse:
    rows = session.execute(
        select(AlertThreshold, AgentConfig.name, AgentConfig.kind)
        .outerjoin(AgentConfig, AgentConfig.id == AlertThreshold.agent_config_id)
        .order_by(AgentConfig.name)
    ).all()
    emails = emails_by_id(session, {row.updated_by for row, _, _ in rows})
    instance = InstanceAlertLimits(
        is_default=True,
        error_rate_percent=DEFAULT_LIMITS.error_rate_percent,
        p95_ms=DEFAULT_LIMITS.p95_ms,
        min_runs=DEFAULT_LIMITS.min_runs,
        window_minutes=DEFAULT_LIMITS.window_minutes,
    )
    agents = []
    for row, name, kind in rows:
        saved = _limits(row) | {
            "updated_by": emails.get(row.updated_by, row.updated_by),
            "updated_at": row.updated_at,
        }
        if row.agent_config_id is None:
            instance = InstanceAlertLimits(is_default=False, **saved)
        else:
            agents.append(
                AgentAlertLimits(
                    config_id=row.agent_config_id, config_name=name, config_kind=kind, **saved
                )
            )
    return AlertLimitsResponse(instance=instance, agents=agents)


def _save(session: Session, request: Request, config_id: UUID | None, body: AlertLimits) -> None:
    """Grava os limites da instância ou de um config, com o antes e o depois na trilha."""
    current = _find(session, config_id)
    note(request, before=_limits(current) if current else None, after=body.model_dump())
    values = body.model_dump() | {
        "updated_by": str(getattr(request.state, "user_id", None) or "panel")
    }
    # upsert: duas gravações ao mesmo tempo não criam a linha em dobro
    session.execute(
        insert(AlertThreshold)
        .values(agent_config_id=config_id, **values)
        .on_conflict_do_update(constraint="uq_alert_threshold_config", set_=values)
    )
    session.commit()


@router.get("", response_model=AlertLimitsResponse)
def read_limits(session: SessionDep) -> AlertLimitsResponse:
    """Limites em uso na instância e os agentes, times e workflows com limites próprios."""
    return _response(session)


@router.put("/instance", response_model=AlertLimitsResponse)
def update_instance_limits(
    body: AlertLimits, session: SessionDep, request: Request
) -> AlertLimitsResponse:
    """Troca os limites que valem para todos os que não têm os próprios."""
    _save(session, request, None, body)
    return _response(session)


@router.put("/configs/{config_id}", response_model=AlertLimitsResponse)
def update_config_limits(
    config_id: UUID, body: AlertLimits, session: SessionDep, request: Request
) -> AlertLimitsResponse:
    """Dá limites próprios a um config; eles substituem todos os da instância."""
    if session.get(AgentConfig, config_id) is None:
        raise HTTPException(status_code=404, detail="Config não encontrada")
    _save(session, request, config_id, body)
    return _response(session)


@router.delete("/configs/{config_id}", response_model=AlertLimitsResponse)
def delete_config_limits(
    config_id: UUID, session: SessionDep, request: Request
) -> AlertLimitsResponse:
    """Tira os limites próprios: o config volta a seguir os da instância."""
    current = _find(session, config_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Este config não tem limites próprios")
    note(request, before=_limits(current), after=None)
    session.delete(current)
    session.commit()
    return _response(session)
