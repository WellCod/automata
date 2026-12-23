"""Teto mensal por usuário final e por remetente (ADR-0065).

A integração e o canal têm um valor só para todas as pessoas. O exame é antes do run,
junto dos outros tetos, e sem cache: a pessoa costuma mandar várias mensagens seguidas, e
as duas leituras saem de índice. Como nos outros, runs simultâneos podem passar um pouco,
e o bloqueio vale do seguinte em diante.
"""

import asyncio
from uuid import UUID

from agno.exceptions import CheckTrigger
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.budget import RULE_BUDGET, current_period, require_prices
from app.db import get_engine
from app.guardrails.input import AnyInput, BlockLog, _block, _Guardrail
from app.integration_sessions import split_integration_subject
from app.models.channel import Channel, ChannelConversation, ChannelMessage
from app.models.integration import Integration
from app.models.run import AgentRun
from app.models.usage import UsageEvent
from app.spend_scope import Person, current_person, person_in, person_key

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
        self.check_current()

    def check_current(self) -> None:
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


def check_person() -> None:
    """O mesmo exame do hook, para a chamada paga antes do run (transcrição, ADR-0061)."""
    PersonBudgetGuardrail().check_current()


def person_of_paused_run(run_id: str) -> Person | None:
    """De quem é o run que outra pessoa retoma: o gasto segue de quem pediu, não do revisor.

    No canal o run tem o id da mensagem, que diz o remetente. Na integração só o consumo
    já gravado guarda a pessoa: sem gasto antes da pausa, o de depois fica sem dono.
    """
    with Session(get_engine()) as session:
        try:
            message = session.get(ChannelMessage, UUID(run_id))
        except ValueError:
            message = None
        if message is not None:
            conversation = session.get(ChannelConversation, message.conversation_id)
            sender = (message.meta or {}).get("sender") or (conversation and conversation.user_id)
            return person_in("channel", message.channel_id, str(sender)) if sender else None
        caller = session.scalar(select(AgentRun.user_id).where(AgentRun.run_id == run_id).limit(1))
        if caller is None or not caller.startswith("integration:"):
            return None
        step_run_ids = select(AgentRun.run_id).where(AgentRun.parent_run_id == run_id)
        key = session.scalar(
            select(UsageEvent.person_key)
            .where(
                or_(UsageEvent.run_id == run_id, UsageEvent.run_id.in_(step_run_ids)),
                UsageEvent.person_key.is_not(None),
            )
            .limit(1)
        )
        if key is None:
            return None
        return Person("integration", UUID(caller.removeprefix("integration:")), key)


def person_keys(session: Session, user_id: str) -> list[str]:
    """Chaves de um titular: a do usuário final da integração ou uma por canal do remetente."""
    end_user = split_integration_subject(user_id)
    if end_user is not None:
        actor, person_id = end_user
        return [person_key("integration", actor.removeprefix("integration:"), person_id)]
    kind = user_id.partition(":")[0]
    channel_ids = session.scalars(select(Channel.id).where(Channel.kind == kind))
    return [person_key("channel", channel_id, user_id) for channel_id in channel_ids]
