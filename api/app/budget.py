"""Orçamento mensal por config (ADR-0021).

O gasto do mês é a soma do `usage_event` do config no período corrente, com
testes e HyDE, porque é tudo gasto real. Com bloqueio ligado, um hook antes dos
guardrails barra o run como `blocked` (`budget_exceeded`) sem chamar o modelo.
A checagem é antes do run: um run longo pode passar um pouco do limite, e o
bloqueio vale do seguinte em diante.
"""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic
from typing import Literal
from uuid import UUID

from agno.exceptions import CheckTrigger
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_engine
from app.guardrails.input import AnyInput, BlockLog, _block, _Guardrail
from app.models.config import AgentConfig
from app.models.usage import UsageEvent
from app.pricing import missing_prices
from app.schemas.config import ConfigPayload

RULE_BUDGET = "budget_exceeded"
MISSING_PRICE_MESSAGE = "Configure o preço do modelo antes de executar com orçamento bloqueante."
BUDGET_MESSAGE = (
    "O orçamento deste agente para o mês acabou. Fale com quem administra o agente "
    "para aumentar o limite."
)
CACHE_S = 30.0

Level = Literal["ok", "warning", "exceeded"]

_cache: dict[UUID, tuple[float, float]] = {}


def current_period(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("%Y%m")


def month_spend(session: Session, config_id: UUID, period: str | None = None) -> float:
    """Gasto do config no período (`AAAAMM`, o corrente por padrão)."""
    total = session.scalar(
        select(func.coalesce(func.sum(UsageEvent.cost), 0)).where(
            UsageEvent.agent_config_id == config_id,
            UsageEvent.period == (period or current_period()),
        )
    )
    return float(total or 0)


def month_spends(session: Session, config_ids: list[UUID], period: str) -> dict[UUID, float]:
    """Gasto do mês de vários configs numa consulta, pelo índice com o custo (Fase 44)."""
    if not config_ids:
        return {}
    rows = session.execute(
        select(UsageEvent.agent_config_id, func.coalesce(func.sum(UsageEvent.cost), 0))
        .where(UsageEvent.period == period, UsageEvent.agent_config_id.in_(config_ids))
        .group_by(UsageEvent.agent_config_id)
    )
    return {config_id: float(total or 0) for config_id, total in rows}


def cached_spend(config_id: UUID) -> float:
    # um run por mensagem consultaria o banco a cada turno; 30 s bastam para barrar
    cached = _cache.get(config_id)
    if cached is not None and monotonic() - cached[0] < CACHE_S:
        return cached[1]
    with Session(get_engine()) as session:
        spent = month_spend(session, config_id)
    _cache[config_id] = (monotonic(), spent)
    return spent


def forget(config_id: UUID) -> None:
    """Limite alterado: o próximo run lê o gasto de novo."""
    _cache.pop(config_id, None)


@dataclass(frozen=True)
class BudgetState:
    limit_usd: float | None
    spent_usd: float
    alert_percent: int
    hard_stop: bool
    # gasto sobre o limite, em %; None sem orçamento
    percent: float | None
    level: Level | None


def state_for(config: AgentConfig, spent: float) -> BudgetState:
    """Nível do orçamento: aviso a partir do percentual do config, estouro em 100%.

    Limite zero conta como estourado.
    """
    limit_usd = float(config.budget_monthly_usd) if config.budget_monthly_usd is not None else None
    percent: float | None = None
    level: Level | None = None
    if limit_usd is not None:
        percent = spent / limit_usd * 100 if limit_usd > 0 else 100.0
        if percent >= 100:
            level = "exceeded"
        elif percent >= config.budget_alert_percent:
            level = "warning"
        else:
            level = "ok"
    return BudgetState(
        limit_usd=limit_usd,
        spent_usd=spent,
        alert_percent=config.budget_alert_percent,
        hard_stop=config.budget_hard_stop,
        percent=percent,
        level=level,
    )


def hard_limit(config: AgentConfig) -> float | None:
    """Limite que barra o run; None quando não há orçamento ou o bloqueio está desligado."""
    if not config.budget_hard_stop or config.budget_monthly_usd is None:
        return None
    return float(config.budget_monthly_usd)


def budget_model_ids(*payloads: ConfigPayload) -> tuple[str, ...]:
    """Modelos principais e reserva das versões que podem executar no run."""
    return tuple(
        model_id
        for payload in payloads
        for model_id in (payload.model_id, *payload.run.fallback_models)
        if model_id
    )


def require_prices(model_ids: tuple[str, ...]) -> None:
    missing = missing_prices(model_ids)
    if missing:
        raise _block(
            MISSING_PRICE_MESSAGE,
            CheckTrigger.INPUT_NOT_ALLOWED,
            RULE_BUDGET,
            models_without_price=missing,
        )


class BudgetGuardrail(_Guardrail):
    """Pre-hook que barra o run quando o gasto do mês do config chegou ao limite."""

    def __init__(
        self,
        config_id: UUID,
        limit_usd: float,
        log: BlockLog | None = None,
        *,
        model_ids: tuple[str, ...] = (),
    ) -> None:
        super().__init__(BUDGET_MESSAGE, log)
        self.config_id = config_id
        self.limit_usd = limit_usd
        self.model_ids = model_ids

    def check_spend(self, spent: float) -> None:
        require_prices(self.model_ids)
        if spent >= self.limit_usd:
            raise _block(
                self.blocked_message,
                CheckTrigger.INPUT_NOT_ALLOWED,
                RULE_BUDGET,
                spent_usd=round(spent, 4),
                limit_usd=self.limit_usd,
            )

    def _check(self, run_input: AnyInput) -> None:
        self.check_spend(cached_spend(self.config_id))

    async def _acheck(self, run_input: AnyInput) -> None:
        self.check_spend(await asyncio.to_thread(cached_spend, self.config_id))
