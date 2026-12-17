"""Orçamento mensal por config (ADR-0021): fora da versão, como o gate da suíte."""

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app import budget
from app.audit import note
from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.models.config import AgentConfig, AgentConfigVersion
from app.pricing import missing_prices
from app.repositories.config import ConfigRepository
from app.schemas.budget import BudgetInput, BudgetResponse
from app.schemas.config import ConfigPayload

router = APIRouter(
    prefix="/api/v1/configs/{config_id}/budget",
    tags=["budget"],
    dependencies=[Depends(require_scopes(Scope.METRICS_READ))],
)


def _config_or_404(session: SessionDep, config_id: UUID) -> AgentConfig:
    config = ConfigRepository(session).get_config(config_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Config não encontrada")
    return config


def _response(session: SessionDep, config: AgentConfig) -> BudgetResponse:
    """Orçamento do config com o gasto e o nível de alerta do mês corrente."""
    period = budget.current_period()
    state = budget.state_for(config, budget.month_spend(session, config.id, period))
    version = (
        session.get(AgentConfigVersion, config.current_version_id)
        if config.current_version_id
        else None
    )
    unpriced: tuple[str, ...] = ()
    if version is not None:
        payload = ConfigPayload.model_validate(version.payload)
        payloads = [payload]
        repo = ConfigRepository(session)
        if payload.team is not None:
            for member in payload.team.members:
                member_version_id = member.version_id
                if member_version_id is None:
                    member_config = repo.get_config(member.agent_id)
                    member_version_id = member_config.current_version_id if member_config else None
                if member_version_id is None:
                    continue
                member_version = repo.get_version(member_version_id)
                if member_version is not None and member_version.config_id == member.agent_id:
                    payloads.append(ConfigPayload.model_validate(member_version.payload))
        unpriced = missing_prices(budget.budget_model_ids(*payloads))
    return BudgetResponse(
        models_without_price=list(unpriced),
        monthly_usd=state.limit_usd,
        alert_percent=state.alert_percent,
        hard_stop=state.hard_stop,
        period=period,
        spent_usd=state.spent_usd,
        percent=state.percent,
        level=state.level,
    )


@router.get("", response_model=BudgetResponse)
def read_budget(config_id: UUID, session: SessionDep) -> BudgetResponse:
    return _response(session, _config_or_404(session, config_id))


@router.put(
    "",
    response_model=BudgetResponse,
    dependencies=[Depends(require_scopes(Scope.CONFIGS_WRITE))],
)
def update_budget(
    config_id: UUID, body: BudgetInput, session: SessionDep, request: Request
) -> BudgetResponse:
    """Troca o orçamento do config, com o antes e o depois na trilha de auditoria."""
    config = _config_or_404(session, config_id)
    if config.kind == "workflow":
        # o workflow não tem guardrail de orçamento: o consumo das etapas cai no agente de
        # cada uma, então aceitar o valor daria a impressão de um limite que nada aplica
        raise HTTPException(
            status_code=422,
            detail="Workflow não tem orçamento próprio; defina nos agentes das etapas.",
        )
    note(
        request,
        before={
            "monthly_usd": float(config.budget_monthly_usd)
            if config.budget_monthly_usd is not None
            else None,
            "alert_percent": config.budget_alert_percent,
            "hard_stop": config.budget_hard_stop,
        },
        after=body.model_dump(mode="json"),
    )
    config.budget_monthly_usd = (
        Decimal(str(round(body.monthly_usd, 2))) if body.monthly_usd is not None else None
    )
    config.budget_alert_percent = body.alert_percent
    config.budget_hard_stop = body.hard_stop
    session.commit()
    session.refresh(config)
    # o estado do orçamento fica em cache; sem isso o run seguinte usaria o limite antigo
    budget.forget(config.id)
    return _response(session, config)
