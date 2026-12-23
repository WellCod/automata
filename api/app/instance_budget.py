"""Teto mensal de custo da instância e previsão do mês (ADR-0053).

A conta é a do orçamento por agente (ADR-0021), somada em todos os configs: `usage_event`
do mês, com suíte, membros e chamadas auxiliares, sem embeddings. Com bloqueio ligado, um
pre-hook barra o run novo de qualquer agente antes de chamar o modelo.
"""

import asyncio
import calendar
from dataclasses import dataclass
from datetime import datetime, timedelta
from time import monotonic

from agno.exceptions import CheckTrigger
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import budget
from app.db import get_engine
from app.guardrails.input import AnyInput, BlockLog, _block, _Guardrail
from app.models.config import AgentConfig, AgentConfigVersion
from app.models.instance import InstanceBudget
from app.models.usage import UsageEvent
from app.pricing import missing_prices
from app.schemas.config import ConfigPayload

BUDGET_ID = 1
WARNING_PERCENT = 80
FORECAST_WINDOW_DAYS = 7
# quem conversa não precisa saber que o limite é da instância; o owner sabe pelo aviso
INSTANCE_BUDGET_MESSAGE = (
    "O orçamento de uso deste mês acabou. Fale com quem administra o sistema para aumentar "
    "o limite."
)


def month_spend(session: Session, period: str | None = None) -> float:
    """Gasto de todos os configs no período (`AAAAMM`, o corrente por padrão)."""
    total = session.scalar(
        select(func.coalesce(func.sum(UsageEvent.cost), 0)).where(
            UsageEvent.period == (period or budget.current_period())
        )
    )
    return float(total or 0)


@dataclass(frozen=True)
class Forecast:
    daily_average_usd: float
    month_usd: float


def forecast(session: Session, spent: float, now: datetime) -> Forecast:
    """Gasto até agora mais a média diária dos últimos 7 dias pelo resto do mês (UTC).

    Instância com menos de 7 dias de consumo divide pelos dias que ela tem: dividir por 7
    mostraria uma previsão baixa justamente na primeira semana.
    """
    recent = session.scalar(
        select(func.coalesce(func.sum(UsageEvent.cost), 0)).where(
            UsageEvent.created_at >= now - timedelta(days=FORECAST_WINDOW_DAYS),
            UsageEvent.created_at <= now,
        )
    )
    first_event_at = session.scalar(select(func.min(UsageEvent.created_at)))
    days_with_usage = (now - first_event_at) / timedelta(days=1) if first_event_at else 1.0
    daily_average = float(recent or 0) / min(max(days_with_usage, 1.0), FORECAST_WINDOW_DAYS)
    days_in_month = calendar.monthrange(now.year, now.month)[1]
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    days_left = days_in_month - (now - month_start) / timedelta(days=1)
    return Forecast(daily_average, spent + daily_average * days_left)


def level_for(spent: float, limit_usd: float) -> tuple[float, budget.Level]:
    """Percentual gasto e nível: aviso em 80%, estouro em 100%."""
    percent = spent / limit_usd * 100
    if percent >= 100:
        return percent, "exceeded"
    return percent, "warning" if percent >= WARNING_PERCENT else "ok"


def published_models(session: Session) -> tuple[str, ...]:
    """Modelos principais e reserva das versões vigentes, sem as arquivadas."""
    payloads = session.scalars(
        select(AgentConfigVersion.payload)
        .join(AgentConfig, AgentConfig.current_version_id == AgentConfigVersion.id)
        .where(AgentConfig.archived_at.is_(None))
    )
    return budget.budget_model_ids(*(ConfigPayload.model_validate(payload) for payload in payloads))


def published_models_without_price(session: Session) -> list[str]:
    """Modelos sem preço em uso: com o bloqueio ligado, os agentes deles param."""
    return list(missing_prices(published_models(session)))


def models_in_use(session: Session) -> set[str]:
    """Publicados ou com consumo no mês, que inclui juiz, classificador e resumo."""
    consumed = session.scalars(
        select(UsageEvent.model_id).where(UsageEvent.period == budget.current_period()).distinct()
    )
    return {*published_models(session), *consumed}


@dataclass(frozen=True)
class _HardStop:
    """Limite que barra e o gasto do mês, lidos juntos."""

    limit_usd: float
    spent_usd: float


# (instante da leitura, teto com bloqueio ou None)
_cache: tuple[float, _HardStop | None] | None = None


def forget() -> None:
    """Teto alterado: o próximo run lê de novo."""
    global _cache
    _cache = None


def hard_stop_state(session: Session) -> _HardStop | None:
    """Teto e gasto do mês; None sem teto ou com o bloqueio desligado."""
    row = session.get(InstanceBudget, BUDGET_ID)
    if row is None or not row.hard_stop:
        return None
    return _HardStop(float(row.monthly_usd), month_spend(session))


def _cached_hard_stop() -> _HardStop | None:
    """`hard_stop_state` com o mesmo cache de 30 s do orçamento por agente."""
    global _cache
    if _cache is not None and monotonic() - _cache[0] < budget.CACHE_S:
        return _cache[1]
    with Session(get_engine()) as session:
        state = hard_stop_state(session)
    _cache = (monotonic(), state)
    return state


def check_hard_stop(
    state: _HardStop | None, model_ids: tuple[str, ...], accrued_usd: float = 0.0
) -> None:
    """Levanta o bloqueio quando o gasto, com o que ainda não foi gravado, chegou ao teto."""
    if state is None:
        return
    budget.require_prices(model_ids)
    spent = state.spent_usd + accrued_usd
    if spent >= state.limit_usd:
        raise _block(
            INSTANCE_BUDGET_MESSAGE,
            CheckTrigger.INPUT_NOT_ALLOWED,
            budget.RULE_BUDGET,
            scope="instance",
            spent_usd=round(spent, 4),
            limit_usd=state.limit_usd,
        )


def check_cached_hard_stop(model_ids: tuple[str, ...] = ()) -> None:
    """O exame do hook, para chamada de modelo fora do run (simulador, ADR-0063)."""
    check_hard_stop(_cached_hard_stop(), model_ids)


class InstanceBudgetGuardrail(_Guardrail):
    """Pre-hook que barra o run quando a instância chegou ao teto do mês."""

    def __init__(self, log: BlockLog | None = None, *, model_ids: tuple[str, ...] = ()) -> None:
        super().__init__(INSTANCE_BUDGET_MESSAGE, log)
        self.model_ids = model_ids

    def _check(self, run_input: AnyInput) -> None:
        check_hard_stop(_cached_hard_stop(), self.model_ids)

    async def _acheck(self, run_input: AnyInput) -> None:
        check_hard_stop(await asyncio.to_thread(_cached_hard_stop), self.model_ids)


# aviso que nenhum destino recebeu: quando tentar de novo, por coluna do aviso
_retry_after: dict[str, datetime] = {}
RETRY_ALERT = timedelta(hours=1)


def _mark_notice(session: Session, column: str, period: str | None) -> bool:
    """Marca (ou, com None, desmarca) o aviso do mês; False quando ele já tinha saído."""
    field = getattr(InstanceBudget, column)
    updated = session.execute(
        update(InstanceBudget)
        .where(InstanceBudget.id == BUDGET_ID, field.is_distinct_from(period))
        .values({column: period})
    )
    session.commit()
    return bool(getattr(updated, "rowcount", 0))


def _notice_text(
    level: budget.Level, spent: float, limit_usd: float, month_usd: float, hard_stop: bool
) -> str:
    """Texto ao owner; no estouro, diz que o bloqueio vale para todos os agentes."""
    from app.alerts import _usd

    amounts = f"{_usd(spent)} de {_usd(limit_usd)}"
    if level == "warning":
        effect = (
            " Se chegar a 100%, os runs novos de todos os agentes ficam barrados."
            if hard_stop
            else ""
        )
        return (
            f"O teto de custo da instância chegou a {spent / limit_usd * 100:.0f}% no mês: "
            f"{amounts}. Previsão para o mês: {_usd(month_usd)}.{effect}"
        )
    effect = (
        "O bloqueio vale para todos os agentes: os runs novos ficam barrados até o mês virar "
        "ou o teto subir."
        if hard_stop
        else "O bloqueio está desligado: os agentes continuam atendendo."
    )
    return f"O teto de custo da instância estourou: {amounts} no mês. {effect}"


def check_instance_budget(session: Session, now: datetime) -> str | None:
    """Rodada do poller: um aviso em 80% e um em 100% por mês. Devolve o evento mandado.

    Sai pelos eventos do orçamento por agente: o destino que já os assina recebe também o
    teto da instância, sem o owner precisar voltar à página Alertas.
    """
    from app.alerts import BUDGET_EXCEEDED, BUDGET_WARNING, broadcast, destinations_for

    row = session.get(InstanceBudget, BUDGET_ID)
    if row is None:
        return None
    limit_usd, hard_stop = float(row.monthly_usd), row.hard_stop
    period = budget.current_period(now)
    spent = month_spend(session, period)
    percent, level = level_for(spent, limit_usd)
    if level == "ok":
        return None
    event, column = (
        (BUDGET_WARNING, "warned_period")
        if level == "warning"
        else (BUDGET_EXCEEDED, "exceeded_period")
    )
    if now < _retry_after.get(column, now) or not destinations_for(session, event):
        return None
    if not _mark_notice(session, column, period):
        return None
    month_usd = forecast(session, spent, now).month_usd
    delivered = broadcast(
        session,
        event,
        {
            "scope": "instance",
            "config_id": None,
            "config_name": None,
            "period": period,
            "spent_usd": round(spent, 4),
            "limit_usd": limit_usd,
            "forecast_usd": round(month_usd, 4),
            "percent": round(percent, 1),
            "hard_stop": hard_stop,
        },
        _notice_text(level, spent, limit_usd, month_usd, hard_stop),
    )
    if delivered == 0:
        # sem isto, uma falha de rede calava o aviso até o mês virar
        _mark_notice(session, column, None)
        _retry_after[column] = now + RETRY_ALERT
        return None
    _retry_after.pop(column, None)
    return event
