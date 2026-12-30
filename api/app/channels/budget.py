"""Teto mensal do canal do site (ADR-0060).

O chat fica aberto ao público, então o teto é do canal inteiro, e não só de cada pessoa.
São duas barreiras: o exame antes de cada agente, time ou etapa, pela soma do banco, e uma
reserva por resposta. A reserva existe porque o gasto só é gravado no fim do run: sem ela,
várias respostas simultâneas veriam o mesmo saldo inteiro.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

from agno.exceptions import CheckTrigger
from sqlalchemy import Float, and_, func, or_, select
from sqlalchemy.orm import Session

from app.budget import current_period, require_prices
from app.db import get_engine
from app.guardrails.input import AnyInput, BlockLog, _block, _Guardrail
from app.models.channel import Channel, ChannelMessage
from app.models.usage import UsageEvent
from app.schemas.widget import WebSettings
from app.spend_scope import current_person

RULE_CHANNEL = "channel_limit"
CHANNEL_LIMIT_MESSAGE = (
    "Este atendimento automático chegou ao limite de uso deste mês. "
    "Fale com a empresa por outro canal."
)
# cada resposta reserva no máximo esta parte do saldo ainda livre
RESERVED_FRACTION = 8
RESERVED = "reserved_usd"
# a resposta cancelada segue no modelo até a chamada acabar. Passado o maior prazo de resposta
# (o do workflow, 5 min, com folga), o processo dela caiu e o saldo volta
CANCELLED_HOLDS = timedelta(minutes=6)
# teto zero desligaria o limite do run
_SMALLEST_USD = 0.0001


def monthly_limit(channel: Channel | None) -> float | None:
    """Teto do canal; None no WhatsApp e no Slack, que não têm um."""
    if channel is None or not channel.web_settings:
        return None
    return WebSettings.model_validate(channel.web_settings).monthly_usd


def month_spend(session: Session, channel_id: UUID) -> float:
    """Gasto do canal no mês, com membros, etapas e uso lateral."""
    total = session.scalar(
        select(func.coalesce(func.sum(UsageEvent.cost), 0)).where(
            UsageEvent.channel_id == channel_id, UsageEvent.period == current_period()
        )
    )
    return float(total or 0)


def reserve(channel_id: UUID, message_id: UUID) -> float | None:
    """Quanto esta resposta pode gastar, anotado na mensagem enquanto ela é processada.

    O canal fica travado durante a conta: duas respostas não reservam o mesmo saldo, nem em
    réplicas diferentes. A reserva some sozinha quando a mensagem sai de `processing`; a
    cancelada segura a dela até o run terminar, porque o gasto só é gravado no fim.
    """
    held_since = (datetime.now(UTC) - CANCELLED_HOLDS).timestamp()
    with Session(get_engine()) as session:
        # não bloqueia a gravação de mensagens novas, que só referenciam a linha do canal
        channel = session.get(Channel, channel_id, with_for_update={"key_share": True})
        limit_usd = monthly_limit(channel)
        if limit_usd is None:
            return None
        reserved = session.scalar(
            select(
                func.coalesce(func.sum(ChannelMessage.meta[RESERVED].astext.cast(Float)), 0)
            ).where(
                ChannelMessage.channel_id == channel_id,
                or_(
                    ChannelMessage.status == "processing",
                    and_(
                        ChannelMessage.status == "cancel_requested",
                        ChannelMessage.meta["processing_since"].astext.cast(Float) > held_since,
                    ),
                ),
                ChannelMessage.id != message_id,
            )
        )
        free_usd = limit_usd - month_spend(session, channel_id) - float(reserved or 0)
        share_usd = max(free_usd / RESERVED_FRACTION, _SMALLEST_USD)
        message = session.get(ChannelMessage, message_id, with_for_update=True)
        if message is not None:
            message.meta = {**(message.meta or {}), RESERVED: share_usd}
        session.commit()
        return share_usd


class ChannelBudgetGuardrail(_Guardrail):
    """Pre-hook que barra o que começaria depois de o canal chegar ao teto do mês."""

    def __init__(self, log: BlockLog | None = None, *, model_ids: tuple[str, ...] = ()) -> None:
        super().__init__(CHANNEL_LIMIT_MESSAGE, log)
        self.model_ids = model_ids

    def _check(self, run_input: AnyInput) -> None:
        person = current_person.get()
        if person is None or person.scope != "channel":
            return
        with Session(get_engine()) as session:
            limit_usd = monthly_limit(session.get(Channel, person.scope_id))
            if limit_usd is None:
                return
            over_limit = month_spend(session, person.scope_id) >= limit_usd
        # sem preço o gasto entraria como zero, e o teto nunca seria atingido
        require_prices(self.model_ids)
        if over_limit:
            raise _block(self.blocked_message, CheckTrigger.INPUT_NOT_ALLOWED, RULE_CHANNEL)

    async def _acheck(self, run_input: AnyInput) -> None:
        person = current_person.get()
        if person is None or person.scope != "channel":
            return
        # to_thread copia o contexto: o canal do run chega ao exame
        await asyncio.to_thread(self._check, run_input)
