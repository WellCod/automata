"""Consumo do run nos casos em que o Agno não entrega o número certo.

- Run retomado depois de uma pausa: as métricas do Agno continuam somando de onde
  pararam, e o que veio antes da pausa já foi gravado (`metrics_since`).
- Run interrompido (cancelado, conexão fechada, exceção): a saída com as métricas nunca
  chega. O consumo sai das mensagens do run, que o Agno mantém no `RunContext`
  (`InterruptedUsage`).
"""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from agno.run import RunContext

# aproximação para a chamada que não terminou, porque o provedor só informa o uso no fim
CHARS_PER_TOKEN = 4
_TOKEN_FIELDS = ("input_tokens", "output_tokens", "total_tokens")


def metrics_dict(metrics: Any) -> dict[str, Any]:
    """Cópia das métricas do Agno em dict: o objeto original segue sendo somado no run."""
    if metrics is None:
        return {}
    return deepcopy(metrics if isinstance(metrics, dict) else metrics.to_dict())


def _tokens(entry: dict[str, Any], name: str) -> int:
    return int(entry.get(name) or 0)


def _subtract(after: dict[str, Any], before: dict[str, Any]) -> dict[str, Any]:
    difference = dict(after)
    for name in _TOKEN_FIELDS:
        difference[name] = max(0, _tokens(after, name) - _tokens(before, name))
    if after.get("cost") is not None:
        difference["cost"] = max(0.0, float(after["cost"]) - float(before.get("cost") or 0))
    return difference


def metrics_since(after: Any, before: dict[str, Any]) -> dict[str, Any]:
    """O que o run gastou depois de `before`, no total e por modelo."""
    current = metrics_dict(after)
    # total menor que o anterior: o Agno recomeçou a contagem, e tudo é novo
    if not before or _tokens(current, "total_tokens") < _tokens(before, "total_tokens"):
        return current
    difference = _subtract(current, before)
    # a duração do Agno inclui a espera pela decisão: quem grava usa o próprio relógio
    difference.pop("duration", None)
    details: dict[str, list[dict[str, Any]]] = {}
    for role, entries in (current.get("details") or {}).items():
        previous_entries = {
            (entry.get("provider"), entry.get("id")): entry
            for entry in (before.get("details") or {}).get(role) or []
        }
        remaining = [
            _subtract(entry, previous_entries.get((entry.get("provider"), entry.get("id")), {}))
            for entry in entries
        ]
        details[role] = [entry for entry in remaining if any(entry[name] for name in _TOKEN_FIELDS)]
    difference["details"] = {role: entries for role, entries in details.items() if entries}
    return difference


def _chars(message: Any) -> int:
    return len(str(getattr(message, "content", None) or "")) + len(
        str(getattr(message, "tool_calls", None) or "")
    )


def _metered(message: Any) -> bool:
    """Se é uma resposta do modelo que terminou e informou o uso."""
    if getattr(message, "role", None) != "assistant":
        return False
    metrics = getattr(message, "metrics", None)
    return bool(getattr(metrics, "input_tokens", 0) or getattr(metrics, "output_tokens", 0))


def _entry(
    model_id: str | None, provider: str | None, input_tokens: int, output_tokens: int
) -> dict[str, Any] | None:
    """Consumo de um modelo no formato de `details` do Agno; None quando não houve."""
    if not input_tokens and not output_tokens:
        return None
    return {
        "id": model_id,
        "provider": provider,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }


@dataclass
class InterruptedUsage:
    """Contextos dos runs do agente, ou do líder e dos membros, para contar ao interromper."""

    # contexto do run e o modelo que respondia
    runs: list[tuple[RunContext, Any]] = field(default_factory=list)
    # caracteres entregues no stream por run, para estimar a resposta que não terminou
    streamed_chars: dict[str, int] = field(default_factory=dict)
    # contexto do líder num time retomado: as mensagens incluem as de antes da pausa
    resumed_context: RunContext | None = None

    def hook(self) -> Callable[..., None]:
        """Pre hook que guarda o contexto; o Agno passa os argumentos pelo nome."""

        def remember_run(run_context: RunContext, agent: Any = None, team: Any = None) -> None:
            self.runs.append((run_context, getattr(agent or team, "model", None)))

        return remember_run

    def saw(self, event: Any) -> None:
        """Conta o texto de um evento do stream."""
        content = getattr(event, "content", None)
        run_id = getattr(event, "run_id", None)
        if run_id and isinstance(content, str) and "RunContent" in str(event.event):
            self.streamed_chars[run_id] = self.streamed_chars.get(run_id, 0) + len(content)

    def clear(self) -> None:
        self.runs.clear()
        self.streamed_chars.clear()
        self.resumed_context = None

    def metrics(
        self,
        *,
        estimate_pending: bool,
        resumed_run: Any = None,
        before: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Uso somado no formato das métricas do Agno; vazio quando nada foi gasto.

        `estimate_pending` acrescenta a chamada em andamento, que o provedor cobra mesmo
        sem ninguém ouvindo. Em erro do provedor ela não foi cobrada e fica de fora.
        `resumed_run` é a saída do agente retomado e `before`, o que já foi gravado.
        """
        entries = [
            entry
            for run_context, model in self.runs
            if (entry := self._run_entry(run_context, model, estimate_pending, before or {}))
        ]
        if resumed_run is not None:
            entry = self._resumed_entry(resumed_run, estimate_pending, before or {})
            entries += [entry] if entry else []
        if not entries:
            return {}
        totals: dict[str, Any] = {
            name: sum(entry[name] for entry in entries) for name in _TOKEN_FIELDS
        }
        return {**totals, "details": {"model": entries}}

    def _run_entry(
        self,
        run_context: RunContext,
        model: Any,
        estimate_pending: bool,
        before: dict[str, Any],
    ) -> dict[str, Any] | None:
        messages = [
            message
            for message in run_context.messages or []
            if not getattr(message, "from_history", False)
        ]
        answers = [message for message in messages if _metered(message)]
        input_tokens = sum(int(message.metrics.input_tokens or 0) for message in answers)
        output_tokens = sum(int(message.metrics.output_tokens or 0) for message in answers)
        if run_context is self.resumed_context:
            input_tokens = max(0, input_tokens - _tokens(before, "input_tokens"))
            output_tokens = max(0, output_tokens - _tokens(before, "output_tokens"))
        if estimate_pending and messages and not _metered(messages[-1]):
            # o histórico vai junto na chamada, então entra na estimativa da entrada
            sent = [
                message
                for message in run_context.messages or []
                if _metered(message) or getattr(message, "role", None) != "assistant"
            ]
            answered_chars = sum(len(str(message.content or "")) for message in answers)
            delivered = self.streamed_chars.get(run_context.run_id, 0) - answered_chars
            input_tokens += sum(_chars(message) for message in sent) // CHARS_PER_TOKEN
            output_tokens += max(0, delivered) // CHARS_PER_TOKEN
        return _entry(
            getattr(model, "id", None),
            model.get_provider() if model is not None else None,
            input_tokens,
            output_tokens,
        )

    def _resumed_entry(
        self, run: Any, estimate_pending: bool, before: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Consumo do agente retomado, pelas métricas que o Agno soma a cada chamada.

        Na retomada o Agno não põe as mensagens no `RunContext` do agente. Sem elas, só
        há sinal de chamada em andamento quando o texto entregue passa do que as
        chamadas terminadas informaram.
        """
        since_pause = metrics_since(run.metrics, before)
        input_tokens = _tokens(since_pause, "input_tokens")
        output_tokens = _tokens(since_pause, "output_tokens")
        delivered = self.streamed_chars.get(run.run_id, 0) // CHARS_PER_TOKEN
        if estimate_pending and delivered > output_tokens:
            sent_chars = sum(_chars(message) for message in run.messages or [])
            input_tokens += sent_chars // CHARS_PER_TOKEN
            output_tokens = delivered
        return _entry(run.model, run.model_provider, input_tokens, output_tokens)
