"""Orçamento mensal por quem chama (ADR-0031).

Quem chama é o `user_id` do run, o mesmo do `usage_event`: o id do usuário do
painel ou `integration:<id>` do token. O gasto do mês soma todos os agentes. Com
bloqueio ligado, um pre-hook barra o run como `budget_exceeded` (`scope: caller`)
antes de chamar o modelo; o aviso sai pelos destinos de alerta da instância.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from time import monotonic

from agno.exceptions import CheckTrigger, InputCheckError
from agno.run import RunContext
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.budget import CACHE_S, RULE_BUDGET, current_period, require_prices
from app.db import get_engine
from app.guardrails.input import AnyInput, BlockLog, _block, _Guardrail
from app.models.caller_budget import CallerBudget
from app.models.usage import UsageEvent

logger = logging.getLogger(__name__)

CALLER_BUDGET_MESSAGE = (
    "O orçamento de uso deste mês para o seu acesso acabou. Fale com quem administra "
    "a instância para aumentar o limite."
)
CALLER_WARNING = "caller_budget.warning"
CALLER_EXCEEDED = "caller_budget.exceeded"

_spend: dict[str, tuple[float, float]] = {}
_budgets: dict[str, tuple[float, CallerBudget | None]] = {}


def _keys(subject: str) -> list[str]:
    """O id e o pseudônimo que a exclusão do titular deixa no lugar dele (Fase 43)."""
    from app.data_subjects import pseudonym

    if subject.startswith("apagado:"):
        return [subject]
    return [subject, pseudonym(subject)]


def month_spend(session: Session, subject: str, period: str | None = None) -> float:
    """Gasto de quem chama no mês, em todos os agentes, com o pseudônimo somado."""
    total = session.scalar(
        select(func.coalesce(func.sum(UsageEvent.cost), 0)).where(
            UsageEvent.user_id.in_(_keys(subject)),
            UsageEvent.period == (period or current_period()),
        )
    )
    return float(total or 0)


def month_spends(session: Session, subjects: list[str], period: str) -> dict[str, float]:
    """Gasto do mês de vários titulares numa consulta, com o pseudônimo somado (Fase 44)."""
    subject_by_key = {key: subject for subject in subjects for key in _keys(subject)}
    if not subject_by_key:
        return {}
    spend_by_subject = dict.fromkeys(subjects, 0.0)
    rows = session.execute(
        select(UsageEvent.user_id, func.coalesce(func.sum(UsageEvent.cost), 0))
        .where(UsageEvent.user_id.in_(list(subject_by_key)), UsageEvent.period == period)
        .group_by(UsageEvent.user_id)
    )
    for key, total in rows:
        spend_by_subject[subject_by_key[key]] += float(total or 0)
    return spend_by_subject


def _cached_budget(subject: str) -> CallerBudget | None:
    """Orçamento pelo id ou pelo pseudônimo, com cache de CACHE_S segundos."""
    cached = _budgets.get(subject)
    if cached is not None and monotonic() - cached[0] < CACHE_S:
        return cached[1]
    with Session(get_engine()) as session:
        budget = None
        for key in _keys(subject):
            budget = session.get(CallerBudget, key)
            if budget is not None:
                break
        # fora da sessão, o objeto em cache segue legível depois que ela fecha
        if budget is not None:
            session.expunge(budget)
    _budgets[subject] = (monotonic(), budget)
    return budget


def _cached_spend(subject: str) -> float:
    """Gasto do mês de quem chama, com cache de CACHE_S segundos."""
    cached = _spend.get(subject)
    if cached is not None and monotonic() - cached[0] < CACHE_S:
        return cached[1]
    with Session(get_engine()) as session:
        spent = month_spend(session, subject)
    _spend[subject] = (monotonic(), spent)
    return spent


def forget(subject: str) -> None:
    """Orçamento alterado: o próximo run lê de novo."""
    _budgets.pop(subject, None)
    _spend.pop(subject, None)


@dataclass(frozen=True)
class CallerState:
    spent_usd: float
    limit_usd: float
    percent: float
    level: str  # ok, warning, exceeded


def state_for(budget: CallerBudget, spent: float) -> CallerState:
    """Nível do orçamento de quem chama; limite zero conta como estourado."""
    limit_usd = float(budget.monthly_usd)
    percent = spent / limit_usd * 100 if limit_usd > 0 else 100.0
    level = "exceeded" if percent >= 100 else "warning" if percent >= budget.warn_percent else "ok"
    return CallerState(spent, limit_usd, percent, level)


class CallerBudgetGuardrail(_Guardrail):
    """Pre-hook antes dos guardrails, junto do orçamento do agente (ADR-0021)."""

    def __init__(self, log: BlockLog | None = None, *, model_ids: tuple[str, ...] = ()) -> None:
        super().__init__(CALLER_BUDGET_MESSAGE, log)
        self.model_ids = model_ids

    def verdict(self, subject: str | None) -> None:
        if not subject:
            return
        budget = _cached_budget(subject)
        if budget is None or not budget.hard_stop:
            return
        require_prices(self.model_ids)
        spent = _cached_spend(subject)
        if spent >= float(budget.monthly_usd):
            raise _block(
                self.blocked_message,
                CheckTrigger.INPUT_NOT_ALLOWED,
                RULE_BUDGET,
                scope="caller",
                spent_usd=round(spent, 4),
                limit_usd=float(budget.monthly_usd),
            )

    def _guarded(self, subject: str | None) -> None:
        """Confere e, se barrar, anota o bloqueio no registro do run antes de relançar."""
        try:
            self.verdict(subject)
        except InputCheckError as exc:
            self._note(exc)
            raise

    def check(self, run_input: AnyInput, run_context: RunContext | None = None) -> None:
        self._guarded(run_context.user_id if run_context else None)

    async def async_check(self, run_input: AnyInput, run_context: RunContext | None = None) -> None:
        subject = run_context.user_id if run_context else None
        await asyncio.to_thread(self._guarded, subject)


def check_subject(subject: str, model_ids: tuple[str, ...] = ()) -> None:
    """O mesmo exame do hook, para chamada de modelo fora do run (simulador, ADR-0063)."""
    CallerBudgetGuardrail(model_ids=model_ids).verdict(subject)


def _claim(session: Session, subject: str, column: str, period: str) -> bool:
    """Marca o aviso do mês na própria linha; False quando ele já saiu."""
    field = getattr(CallerBudget, column)
    updated = session.execute(
        update(CallerBudget)
        .where(CallerBudget.subject == subject, (field.is_(None)) | (field != period))
        .values({column: period})
    )
    session.commit()
    return bool(getattr(updated, "rowcount", 0))


# aviso que nenhum destino recebeu: quando tentar de novo, por pessoa e tipo de aviso
_retry_after: dict[tuple[str, str], datetime] = {}
RETRY_ALERT = timedelta(hours=1)


def _release(session: Session, subject: str, column: str) -> None:
    session.execute(
        update(CallerBudget).where(CallerBudget.subject == subject).values({column: None})
    )
    session.commit()


def check_caller_budgets(session: Session, now: datetime) -> list[tuple[str, str]]:
    """Rodada do poller de avisos (ADR-0021): um aviso e um estouro por mês."""
    from app.alerts import broadcast, destinations_for

    period = current_period(now)
    sent: list[tuple[str, str]] = []
    if not destinations_for(session, CALLER_WARNING) and not destinations_for(
        session, CALLER_EXCEEDED
    ):
        return sent
    budgets = session.scalars(select(CallerBudget)).all()
    spends = month_spends(session, [b.subject for b in budgets], period)
    for budget in budgets:
        state = state_for(budget, spends.get(budget.subject, 0.0))
        event = {"warning": CALLER_WARNING, "exceeded": CALLER_EXCEEDED}.get(state.level)
        if event is None or not destinations_for(session, event):
            continue
        column = "warned_period" if event == CALLER_WARNING else "exceeded_period"
        key = (budget.subject, column)
        if now < _retry_after.get(key, now) or not _claim(session, budget.subject, column, period):
            continue
        verb = "passou do" if event == CALLER_EXCEEDED else "chegou a"
        delivered = broadcast(
            session,
            event,
            {
                "subject": budget.subject,
                "period": period,
                "spent_usd": round(state.spent_usd, 4),
                "limit_usd": state.limit_usd,
                "percent": round(state.percent, 1),
                "hard_stop": budget.hard_stop,
            },
            f"O gasto de {budget.subject} {verb} {round(state.percent)}% do orçamento do mês "
            f"(US$ {state.spent_usd:.2f} de US$ {state.limit_usd:.2f}).",
        )
        if delivered == 0:
            # sem isto, uma falha de rede calava o aviso até o mês virar
            _release(session, budget.subject, column)
            _retry_after[key] = now + RETRY_ALERT
            continue
        _retry_after.pop(key, None)
        sent.append((budget.subject, event))
    return sent
