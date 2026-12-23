"""Teto mensal por usuário final e por remetente (ADR-0065).

A integração e o canal têm um valor só para todas as pessoas. O exame é antes do run,
junto dos outros tetos, e sem cache: a pessoa costuma mandar várias mensagens seguidas, e
as duas leituras saem de índice. Como nos outros, runs simultâneos podem passar um pouco,
e o bloqueio vale do seguinte em diante.
"""

import asyncio

from agno.exceptions import CheckTrigger
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.budget import RULE_BUDGET, current_period, require_prices
from app.db import get_engine
from app.guardrails.input import AnyInput, BlockLog, _block, _Guardrail
from app.integration_sessions import split_integration_subject
from app.models.channel import Channel
from app.models.integration import Integration
from app.models.usage import UsageEvent
from app.spend_scope import Person, current_person, person_key

# sem valores: quem lê é o cliente final, e o teto é assunto de quem administra
PERSON_BUDGET_MESSAGE = (
    "Você atingiu o limite de uso deste mês. Tente de novo no mês que vem ou fale com quem "
    "oferece este atendimento."
)


def month_spend(session: Session, key: str, period: str | None = None) -> float:
    """Gasto da pessoa no mês, com membros, etapas e uso lateral."""
    total = session.scalar(
        select(func.coalesce(func.sum(UsageEvent.cost), 0)).where(
            UsageEvent.person_key == key, UsageEvent.period == (period or current_period())
        )
    )
    return float(total or 0)


def _limit_and_spend(person: Person) -> tuple[float, float] | None:
    """Teto em vigor e gasto do mês; None quando a integração ou o canal não tem teto."""
    model = Integration if person.scope == "integration" else Channel
    with Session(get_engine()) as session:
        limit_usd = session.scalar(
            select(model.person_monthly_usd).where(model.id == person.scope_id)
        )
        if limit_usd is None:
            return None
        return float(limit_usd), month_spend(session, person.key)


class PersonBudgetGuardrail(_Guardrail):
    """Pre-hook que barra a pessoa que chegou ao teto da integração ou do canal."""

    def __init__(self, log: BlockLog | None = None, *, model_ids: tuple[str, ...] = ()) -> None:
        super().__init__(PERSON_BUDGET_MESSAGE, log)
        self.model_ids = model_ids

    def _check(self, run_input: AnyInput) -> None:
        person = current_person.get()
        found = _limit_and_spend(person) if person is not None else None
        if found is None:
            return
        require_prices(self.model_ids)
        limit_usd, spent_usd = found
        if spent_usd >= limit_usd:
            raise _block(
                self.blocked_message,
                CheckTrigger.INPUT_NOT_ALLOWED,
                RULE_BUDGET,
                scope="person",
            )

    async def _acheck(self, run_input: AnyInput) -> None:
        # to_thread copia o contexto: a pessoa do run chega ao exame
        await asyncio.to_thread(self._check, run_input)


def person_keys(session: Session, user_id: str) -> list[str]:
    """Chaves de um titular: a do usuário final da integração ou uma por canal do remetente."""
    end_user = split_integration_subject(user_id)
    if end_user is not None:
        actor, person_id = end_user
        return [person_key("integration", actor.removeprefix("integration:"), person_id)]
    kind = user_id.partition(":")[0]
    channel_ids = session.scalars(select(Channel.id).where(Channel.kind == kind))
    return [person_key("channel", channel_id, user_id) for channel_id in channel_ids]
