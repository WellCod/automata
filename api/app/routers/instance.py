"""Saúde, checklist de implantação e teto de custo da instância (ADR-0053), só para o owner."""

import os
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app import budget, instance_budget
from app.audit import note
from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.instance_health import PartKey, PartStatus, SetupKey, read_parts, setup_steps
from app.models.instance import InstanceBudget
from app.routers.health import read_migration

router = APIRouter(
    prefix="/api/v1/instance",
    tags=["instance"],
    dependencies=[Depends(require_scopes(Scope.INSTANCE_ADMIN))],
)


class InstancePart(BaseModel):
    key: PartKey
    status: PartStatus
    message: str
    # última vez em que a parte funcionou
    last_ok_at: datetime | None


class InstanceHealth(BaseModel):
    version: str
    migration: str | None
    checked_at: datetime
    parts: list[InstancePart]


class SetupStep(BaseModel):
    key: SetupKey
    done: bool


class InstanceBudgetInput(BaseModel):
    # vazio tira o teto
    monthly_usd: float | None = Field(default=None, ge=0.01, le=1_000_000)
    hard_stop: bool = False


class InstanceBudgetResponse(BaseModel):
    monthly_usd: float | None
    hard_stop: bool
    # período corrente, AAAAMM em UTC
    period: str
    spent_usd: float
    daily_average_usd: float
    forecast_usd: float
    percent: float | None
    level: Literal["ok", "warning", "exceeded"] | None
    models_without_price: list[str]


@router.get("/health", response_model=InstanceHealth)
def instance_health(session: SessionDep) -> InstanceHealth:
    """Situação de cada parte e a última vez em que ela funcionou."""
    now = datetime.now(UTC)
    return InstanceHealth(
        version=os.environ.get("AUTOMATA_VERSION", "dev"),
        migration=read_migration(session.connection()),
        checked_at=now,
        parts=[
            InstancePart(
                key=part.key,
                status=part.status,
                message=part.message,
                last_ok_at=part.last_ok_at,
            )
            for part in read_parts(session, now)
        ],
    )


@router.get("/setup", response_model=list[SetupStep])
def instance_setup(session: SessionDep) -> list[SetupStep]:
    """O que já foi feito e o que falta na implantação."""
    return [SetupStep(key=key, done=done) for key, done in setup_steps(session).items()]


def _budget_response(session: SessionDep) -> InstanceBudgetResponse:
    """Teto, gasto do mês e previsão; sem teto, só o gasto e a previsão."""
    now = datetime.now(UTC)
    period = budget.current_period(now)
    row = session.get(InstanceBudget, instance_budget.BUDGET_ID)
    spent = instance_budget.month_spend(session, period)
    month = instance_budget.forecast(session, spent, now)
    limit_usd = float(row.monthly_usd) if row is not None else None
    percent, level = (
        instance_budget.level_for(spent, limit_usd) if limit_usd is not None else (None, None)
    )
    return InstanceBudgetResponse(
        monthly_usd=limit_usd,
        hard_stop=row.hard_stop if row is not None else False,
        period=period,
        spent_usd=spent,
        daily_average_usd=month.daily_average_usd,
        forecast_usd=month.month_usd,
        percent=percent,
        level=level,
        models_without_price=instance_budget.published_models_without_price(session),
    )


@router.get("/budget", response_model=InstanceBudgetResponse)
def read_instance_budget(session: SessionDep) -> InstanceBudgetResponse:
    return _budget_response(session)


@router.put("/budget", response_model=InstanceBudgetResponse)
def update_instance_budget(
    body: InstanceBudgetInput, session: SessionDep, request: Request
) -> InstanceBudgetResponse:
    """Troca ou tira o teto da instância, com o antes e o depois na trilha de auditoria."""
    row = session.get(InstanceBudget, instance_budget.BUDGET_ID)
    note(
        request,
        before={"monthly_usd": float(row.monthly_usd), "hard_stop": row.hard_stop}
        if row is not None
        else None,
        after=body.model_dump(mode="json") if body.monthly_usd is not None else None,
    )
    if body.monthly_usd is None:
        if row is not None:
            session.delete(row)
    else:
        monthly_usd = Decimal(str(round(body.monthly_usd, 2)))
        if row is None:
            row = InstanceBudget(id=instance_budget.BUDGET_ID)
            session.add(row)
        elif row.monthly_usd != monthly_usd:
            # teto novo, avisos novos: subir o limite e estourar de novo precisa avisar
            row.warned_period = row.exceeded_period = None
        row.monthly_usd = monthly_usd
        row.hard_stop = body.hard_stop
        row.updated_by = str(getattr(request.state, "user_id", None) or "panel")
    session.commit()
    # o teto fica em cache por processo; sem isso o próximo run usaria o limite antigo
    instance_budget.forget()
    return _budget_response(session)
