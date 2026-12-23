"""Orçamento mensal do workflow, conferido no início e antes de cada etapa (ADR-0065).

O workflow não chama modelo: o gasto é o das etapas, gravado no agente de cada uma com o
`workflow_config_id`. O pre-hook dos agentes não serve aqui, porque o fluxo tem de parar
mesmo com a etapa marcada como "se falhar, segue".
"""

import asyncio
from contextvars import ContextVar
from uuid import UUID

from agno.exceptions import InputCheckError
from sqlalchemy.orm import Session

from app.budget import RULE_BUDGET, BudgetGuardrail, month_spend
from app.db import get_engine
from app.guardrails.input import Block

WORKFLOW_BUDGET_MESSAGE = (
    "O orçamento deste fluxo para o mês acabou. Fale com quem administra o fluxo para "
    "aumentar o limite."
)


class WorkflowBudget:
    """Teto de um run do workflow. `block` guarda o motivo depois que ele estoura."""

    def __init__(self, config_id: UUID, limit_usd: float, model_ids: tuple[str, ...]) -> None:
        self.config_id = config_id
        self.limit_usd = limit_usd
        self.model_ids = model_ids
        self.block: Block | None = None

    def _examine(self, step_name: str | None) -> None:
        with Session(get_engine()) as session:
            # sem o cache dos outros tetos: a etapa anterior acabou de gastar, e é por isso
            # que se confere de novo
            spent_usd = month_spend(session, self.config_id)
        guardrail = BudgetGuardrail(self.config_id, self.limit_usd, model_ids=self.model_ids)
        try:
            guardrail.check_spend(spent_usd)
        except InputCheckError as exc:
            detail = {k: v for k, v in (exc.additional_data or {}).items() if k != "rule"}
            # sem preço cadastrado, a mensagem é a que diz o que falta configurar
            message = exc.message if "spent_usd" not in detail else WORKFLOW_BUDGET_MESSAGE
            self.block = Block(
                RULE_BUDGET, message, {"scope": "workflow", "step": step_name, **detail}
            )

    async def blocks(self, step_name: str | None = None) -> bool:
        """Se o fluxo tem de parar aqui; `step_name` vazio é o exame do início."""
        if self.block is None:
            await asyncio.to_thread(self._examine, step_name)
        return self.block is not None


# do run em andamento; os ramos paralelos copiam o contexto e dividem o mesmo objeto
current_workflow_budget: ContextVar[WorkflowBudget | None] = ContextVar(
    "current_workflow_budget", default=None
)
