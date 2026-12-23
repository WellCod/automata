"""Teto de custo do link de teste (ADR-0059).

A soma sai do banco em toda mensagem e antes de cada agente, time ou etapa que começa. Uma
resposta que já está no meio termina a chamada em andamento: com até `links.MAX_RUNNING`
respostas simultâneas, é isso que o link pode passar do teto.
"""

import asyncio
from uuid import UUID

from agno.exceptions import CheckTrigger
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.budget import require_prices
from app.db import get_engine
from app.guardrails.input import AnyInput, BlockLog, _block, _Guardrail
from app.models.share import ShareLink
from app.models.usage import UsageEvent
from app.spend_scope import current_share_link

RULE_SHARE = "share_limit"
SHARE_LIMIT_MESSAGE = (
    "Este link de teste chegou ao limite de uso. Peça um novo a quem enviou o endereço."
)


def spent(session: Session, link_id: UUID) -> float:
    """Tudo o que as conversas do link gastaram, com membros, etapas e uso lateral."""
    total = session.scalar(
        select(func.coalesce(func.sum(UsageEvent.cost), 0)).where(
            UsageEvent.share_link_id == link_id
        )
    )
    return float(total or 0)


class ShareBudgetGuardrail(_Guardrail):
    """Pre-hook que barra a etapa que começaria depois de o link chegar ao teto."""

    def __init__(self, log: BlockLog | None = None, *, model_ids: tuple[str, ...] = ()) -> None:
        super().__init__(SHARE_LIMIT_MESSAGE, log)
        self.model_ids = model_ids

    def _check(self, run_input: AnyInput) -> None:
        link_id = current_share_link.get()
        if link_id is None:
            return
        # sem preço o gasto entraria como zero, e o teto nunca seria atingido
        require_prices(self.model_ids)
        with Session(get_engine()) as session:
            link = session.get(ShareLink, link_id)
            over_limit = link is None or spent(session, link_id) >= float(link.max_cost_usd)
        if over_limit:
            raise _block(self.blocked_message, CheckTrigger.INPUT_NOT_ALLOWED, RULE_SHARE)

    async def _acheck(self, run_input: AnyInput) -> None:
        if current_share_link.get() is None:
            return
        # to_thread copia o contexto: o link do run chega ao exame
        await asyncio.to_thread(self._check, run_input)
