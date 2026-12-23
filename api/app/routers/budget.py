"""Orçamento mensal por config (ADR-0021): fora da versão, como o gate da suíte."""

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from app import budget
from app.audit import note
from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.models.config import AgentConfig
from app.pricing import missing_prices
from app.repositories.config import ConfigRepository
from app.schemas.budget import BudgetInput, BudgetResponse
from app.schemas.config import ConfigPayload
from app.schemas.workflow import step_nodes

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


def _payloads_in_use(
    repo: ConfigRepository, config_id: UUID, version_id: UUID | None
) -> list[ConfigPayload]:
    """Versões que podem chamar modelo num run: a do config, as dos membros e as das etapas.

    `version_id` vazio é a vigente. Workflow tem time, que tem membros: a recursão para aí.
    """
    if version_id is None:
        config = repo.get_config(config_id)
        version_id = config.current_version_id if config else None
    version = repo.get_version(version_id) if version_id is not None else None
    if version is None or version.config_id != config_id:
        return []
    payload = ConfigPayload.model_validate(version.payload)
    linked = [(m.agent_id, m.version_id) for m in payload.team.members] if payload.team else []
    if payload.workflow is not None:
        linked += [
            (executor_id, step.version_id)
            for step in step_nodes(payload.workflow.steps)
            if (executor_id := step.agent_id or step.team_id) is not None
        ]
    return [
        payload,
        *(
            nested
            for linked_id, linked_version_id in dict.fromkeys(linked)
            for nested in _payloads_in_use(repo, linked_id, linked_version_id)
        ),
    ]


def _response(session: SessionDep, config: AgentConfig) -> BudgetResponse:
    """Orçamento do config com o gasto e o nível de alerta do mês corrente."""
    period = budget.current_period()
    state = budget.state_for(config, budget.month_spend(session, config.id, period))
    unpriced = missing_prices(
        budget.budget_model_ids(*_payloads_in_use(ConfigRepository(session), config.id, None))
    )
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
