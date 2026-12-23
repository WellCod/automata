"""Preço por modelo e custo estimado pelos tokens (ADR-0021).

O Agno só preenche `metrics.cost` quando o provedor informa o valor na resposta;
Anthropic e OpenAI devolvem tokens, não custo. Sem a tabela, o custo de um run
real ficava vazio, e com ele o analytics e o orçamento.

Preços de referência em dólar por milhão de tokens, da lista pública de cada
provedor em 2026-12. `MODEL_PRICES` sobrescreve modelo a modelo, para contrato
com desconto ou preço que mudou:

    MODEL_PRICES='{"claude-sonnet-5-6": {"input": 1.8, "output": 9}}'
"""

import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from math import isfinite
from typing import Any

from pydantic import ValidationError

from app.billing_source import BillingCosts, billing_source
from app.settings import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LongPromptPrice:
    """Preço da chamada inteira quando o prompt passa do limite do provedor (ADR-0068)."""

    above_tokens: int
    input: float
    output: float


@dataclass(frozen=True)
class ModelPrice:
    # dólar por milhão de tokens
    input: float
    output: float
    long_prompt: LongPromptPrice | None = None

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        """Custo de uma chamada, na faixa do tamanho do prompt dela."""
        rate = self.long_prompt
        if rate is None or input_tokens <= rate.above_tokens:
            return (input_tokens * self.input + output_tokens * self.output) / 1_000_000
        return (input_tokens * rate.input + output_tokens * rate.output) / 1_000_000


_GPT_6_LONG_PROMPT = 272_000


_PRICES: dict[str, ModelPrice] = {
    "claude-fable-5-2": ModelPrice(input=8.0, output=40.0),
    "claude-opus-5-6": ModelPrice(input=4.0, output=20.0),
    "claude-sonnet-5-6": ModelPrice(input=2.0, output=10.0),
    "claude-haiku-5-5": ModelPrice(0.10, 0.50, LongPromptPrice(100_000, 0.50, 2.50)),
    "gpt-6.3-astra": ModelPrice(8.0, 40.0, LongPromptPrice(_GPT_6_LONG_PROMPT, 16.0, 60.0)),
    "gpt-6.2-sol": ModelPrice(2.0, 10.0, LongPromptPrice(_GPT_6_LONG_PROMPT, 4.0, 15.0)),
    "gpt-6.1-terra": ModelPrice(1.0, 5.0, LongPromptPrice(_GPT_6_LONG_PROMPT, 2.0, 7.5)),
    "gpt-6-luna": ModelPrice(0.10, 0.50, LongPromptPrice(_GPT_6_LONG_PROMPT, 0.20, 0.75)),
    "claude-opus-4-7": ModelPrice(input=5.0, output=25.0),
    "claude-sonnet-4-6": ModelPrice(input=3.0, output=15.0),
    "claude-haiku-4-5": ModelPrice(input=1.0, output=5.0),
    "gpt-4o": ModelPrice(input=2.5, output=10.0),
    "gpt-4o-mini": ModelPrice(input=0.15, output=0.6),
    "o3": ModelPrice(input=2.0, output=8.0),
    "o3-mini": ModelPrice(input=1.1, output=4.4),
}


@lru_cache(maxsize=1)
def _overrides(raw: str) -> dict[str, ModelPrice]:
    """Preços do `MODEL_PRICES`, em cache pelo texto cru da variável."""
    if not raw.strip():
        return {}
    try:
        prices_by_model = json.loads(raw)
        return {
            model: ModelPrice(input=float(price["input"]), output=float(price["output"]))
            for model, price in prices_by_model.items()
        }
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        # preço errado não pode derrubar o run: vale a tabela e fica o aviso
        logger.warning("MODEL_PRICES inválido; usando a tabela", extra={"error": str(exc)})
        return {}


def _raw_overrides() -> str:
    try:
        return get_settings().model_prices
    except ValidationError:
        # sem banco e chaves configurados (teste de unidade, script): só a tabela
        return ""


def prices() -> dict[str, ModelPrice]:
    """Tabela fixa, modelos extras com preço e por fim o `MODEL_PRICES`: o último ganha."""
    from app.agents.extra_models import extra_models

    extras = {
        model.id: ModelPrice(input=model.input_price, output=model.output_price)
        for model in extra_models().values()
        if model.input_price is not None and model.output_price is not None
    }
    return {**_PRICES, **extras, **_overrides(_raw_overrides())}


def price_source(model_id: str) -> str | None:
    """De onde vem o preço em uso: `table`, `extra_models` ou `model_prices`."""
    from app.agents.extra_models import extra_models

    if model_id in _overrides(_raw_overrides()):
        return "model_prices"
    extra = extra_models().get(model_id)
    if extra is not None and extra.input_price is not None and extra.output_price is not None:
        return "extra_models"
    return "table" if model_id in _PRICES else None


def missing_prices(model_ids: tuple[str, ...]) -> tuple[str, ...]:
    table = prices()
    return tuple(
        model_id
        for model_id in dict.fromkeys(model_ids)
        if (price := table.get(model_id)) is None
        or not all(isfinite(value) and value >= 0 for value in (price.input, price.output))
    )


def estimate_cost(model_id: str | None, input_tokens: int, output_tokens: int) -> float | None:
    """Custo pelos tokens; None para modelo sem preço (não inventa um valor).

    Com preço por faixa, os tokens contam como uma chamada só. Total somado de várias pode
    cair na faixa de cima: o orçamento erra para mais, nunca para menos.
    """
    if model_id is None:
        return None
    price = prices().get(model_id)
    if price is None:
        return None
    return price.cost(input_tokens, output_tokens)


def _field(entry: Any, name: str) -> Any:
    """Campo da métrica, venha como objeto do Agno ou como dict."""
    return entry.get(name) if isinstance(entry, dict) else getattr(entry, name, None)


def run_cost(metrics: Any, default_model_id: str | None) -> float | None:
    """Custo do run somado por modelo (ADR-0027).

    Com modelo reserva, parte do consumo pode ser de outro modelo: cada entrada de
    `RunMetrics.details` é precificada pelo próprio id. Sem detalhe, vale o total no
    modelo configurado, como antes. O detalhe vem primeiro porque o custo do total só soma
    as chamadas que já vieram com valor: a de um modelo sem ele ficaria de fora.
    """
    if metrics is None:
        return None
    reported = _field(metrics, "cost")
    details = _field(metrics, "details") or {}
    entries = [entry for group in details.values() for entry in group or []]
    if not entries:
        if reported is not None:
            return float(reported)
        return estimate_cost(
            default_model_id,
            int(_field(metrics, "input_tokens") or 0),
            int(_field(metrics, "output_tokens") or 0),
        )
    total: float | None = None
    for entry in entries:
        cost = _field(entry, "cost")
        if cost is None:
            cost = estimate_cost(
                _field(entry, "id") or default_model_id,
                int(_field(entry, "input_tokens") or 0),
                int(_field(entry, "output_tokens") or 0),
            )
        if cost is not None:
            total = (total or 0.0) + float(cost)
    return total


def billing_costs(metrics: Any, default_model_id: str, total_cost: float | None) -> BillingCosts:
    """Separa as métricas do Agno por origem, inclusive quando há fallback."""
    if not _field(metrics, "total_tokens"):
        return {}
    details = _field(metrics, "details") or {}
    entries = [entry for group in details.values() for entry in group or []]
    if not entries:
        return {"unknown": [total_cost]}
    costs: BillingCosts = {}
    for entry in entries:
        source = billing_source(_field(entry, "provider") or "")
        cost = cost_or_estimate(
            _field(entry, "cost"),
            _field(entry, "id") or default_model_id,
            int(_field(entry, "input_tokens") or 0),
            int(_field(entry, "output_tokens") or 0),
        )
        costs.setdefault(source, []).append(cost)
    if len(costs) == 1 and _field(metrics, "cost") is not None and len(entries) == 1:
        return {next(iter(costs)): [total_cost]}
    return costs


def answered_by(metrics: Any, default_model_id: str) -> str:
    """Modelo que deu a resposta: o último principal usado no run, que é a reserva se ela entrou."""
    details = (_field(metrics, "details") if metrics is not None else None) or {}
    main_model_calls = details.get("model") or []
    model_id = _field(main_model_calls[-1], "id") if main_model_calls else None
    return str(model_id) if model_id else default_model_id


def cost_or_estimate(
    reported: float | None, model_id: str | None, input_tokens: int, output_tokens: int
) -> float | None:
    """O custo informado pelo provedor vale; sem ele, a estimativa pela tabela."""
    if reported is not None:
        return reported
    return estimate_cost(model_id, input_tokens, output_tokens)
