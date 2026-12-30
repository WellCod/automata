"""Teto de custo por run (ADR-0031).

Antes de cada tool, o gancho soma os tokens das mensagens do assistente no run e
precifica pela tabela do modelo do agente. Passou do teto, a tool não roda e o
`StopAgentRun` encerra o laço do modelo sem erro. O Agno não chama o modelo de novo
depois disso, então o tracking põe a mensagem do teto no lugar da resposta vazia.

O `CostCap` é de cada agente. O `ResponseCap` é da resposta inteira de um time: o saldo do
link de teste e do chat do site é um só, e o líder e os membros gastam dele.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from inspect import isawaitable
from typing import Any

from agno.exceptions import StopAgentRun
from agno.run import RunContext

from app.guardrails.input import BlockLog
from app.pricing import cost_or_estimate, run_cost

STOP_RUN_COST = "run_cost_limit"
COST_LIMIT_MESSAGE = (
    "Parei antes de terminar: esta conversa chegou ao limite de custo por resposta. "
    "Tente de novo com um pedido mais curto ou mais específico."
)


def spent(messages: list[Any] | None, model_id: str) -> float:
    """Custo das chamadas ao modelo já feitas no run, cada uma na faixa de preço dela."""
    total = 0.0
    for message in messages or []:
        # o histórico da conversa vem com as métricas dos runs antigos, já cobrados
        if getattr(message, "role", None) != "assistant" or getattr(message, "from_history", False):
            continue
        metrics = getattr(message, "metrics", None)
        call_cost = cost_or_estimate(
            getattr(metrics, "cost", None),
            model_id,
            int(getattr(metrics, "input_tokens", 0) or 0),
            int(getattr(metrics, "output_tokens", 0) or 0),
        )
        total += call_cost or 0.0
    return total


def _stop(log: BlockLog, cost: float, limit_usd: float) -> StopAgentRun:
    """Registra o motivo da parada e devolve a exceção que encerra o laço do modelo."""
    log.stop_reason = STOP_RUN_COST
    return StopAgentRun(
        f"teto de custo do run: US$ {cost:.4f} de US$ {limit_usd:.2f}",
        agent_message="Limite de custo do run atingido: encerre sem chamar mais tools.",
    )


def _tool_hooks(check: Callable[[RunContext | None, Any], None]) -> list[Callable[..., Any]]:
    """Ganchos síncrono e assíncrono que conferem o teto antes de a tool rodar.

    O Agno passa os argumentos pelo nome da assinatura.
    """

    def cap_sync(
        function_call: Callable[..., Any],
        arguments: Any,
        run_context: RunContext | None = None,
        agent: Any = None,
    ) -> Any:
        check(run_context, agent)
        return function_call(**arguments)

    async def cap_async(
        function_call: Callable[..., Any],
        arguments: Any,
        run_context: RunContext | None = None,
        agent: Any = None,
    ) -> Any:
        check(run_context, agent)
        result = function_call(**arguments)
        return await result if isawaitable(result) else result

    # o assíncrono por fora, como no exame de tool: a cadeia síncrona descarta o async
    return [cap_async, cap_sync]


@dataclass
class CostCap:
    """Teto de custo de um run, aplicado como `tool_hooks` do agente ou do líder do time."""

    limit_usd: float
    model_id: str
    log: BlockLog

    def check(self, run_context: RunContext | None, agent: Any = None) -> None:
        """Para o run com `StopAgentRun` quando o gasto já chegou ao teto."""
        messages = run_context.messages if run_context else None
        resumed_run = getattr(agent, "automata_resumed_run", None)
        if messages is None and resumed_run is not None:
            # na retomada do agente o Agno não põe as mensagens no contexto; as métricas
            # da saída somam o run inteiro, inclusive o que veio antes da pausa
            cost = run_cost(resumed_run.metrics, self.model_id) or 0.0
        else:
            cost = spent(messages, self.model_id)
        if cost >= self.limit_usd:
            raise _stop(self.log, cost, self.limit_usd)

    def hooks(self) -> list[Callable[..., Any]]:
        return _tool_hooks(self.check)


@dataclass
class ResponseCap:
    """Teto da resposta de um time, somando o líder e todos os membros.

    Sem ele, cada um podia gastar o saldo inteiro. A conferência é antes de cada tool, e
    delegar a um membro também é uma tool do líder: passa do teto só o que cada chamada ao
    modelo já em andamento custar.
    """

    limit_usd: float
    log: BlockLog
    # contexto de cada run do time e o modelo dele; o Agno enche as mensagens durante o run
    runs: list[tuple[RunContext, str]] = field(default_factory=list)

    def pre_hook(self, model_id: str) -> Callable[..., None]:
        """Pre hook que inclui na conta o run do líder ou do membro que começa."""

        # o Agno passa ao gancho os argumentos pelo nome: o parâmetro tem que ser `run_context`
        def count_run(run_context: RunContext) -> None:
            self.runs.append((run_context, model_id))

        return count_run

    def check(self, _run_context: RunContext | None = None, _agent: Any = None) -> None:
        cost = sum(spent(run_context.messages, model_id) for run_context, model_id in self.runs)
        if cost >= self.limit_usd:
            raise _stop(self.log, cost, self.limit_usd)

    def hooks(self) -> list[Callable[..., Any]]:
        return _tool_hooks(self.check)
