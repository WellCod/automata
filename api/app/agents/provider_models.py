"""Modelos atuais da Anthropic e da OpenAI, com o que o Agno não faz por eles (ADR-0068).

- O custo sai por chamada. O preço muda com o tamanho do prompt, e o Agno só entrega os
  tokens somados do run: dez chamadas curtas pareceriam uma longa.
- A recusa do Claude vem como resposta 200 sem texto, e a pessoa veria uma resposta vazia.
"""

from dataclasses import dataclass
from typing import Any

from agno.metrics import MessageMetrics
from agno.models.anthropic import Claude
from agno.models.openai import OpenAIResponses
from agno.models.response import ModelResponse

from app.pricing import estimate_cost

# O raciocínio assinado só vale na conversa que o produziu. A janela de turnos, a
# compactação e a memória no prompt mudam o que veio antes, e contas novas da Anthropic
# recebem 400. Com `drop_block` o provedor descarta só o raciocínio antigo e responde
_THINKING_BINDING_BETA = "thinking-binding-controls-2026-08-01"
_THINKING_BINDING = {"prefix_mismatch_behavior": "drop_block"}

# nestes modelos o raciocínio conta no limite de saída, e o padrão do Agno (8192) cortaria a
# resposta. Acima de ~21 mil o SDK recusa a chamada sem stream
_MAX_OUTPUT_TOKENS = 16_000

REFUSAL_MESSAGE = "O modelo recusou este pedido pelas regras de segurança do provedor."


def _refused_without_text(message: Any) -> bool:
    return getattr(message, "stop_reason", None) == "refusal" and not any(
        block.type == "text" and block.text for block in message.content
    )


@dataclass
class CurrentClaude(Claude):
    """Claude que sempre pensa no modo adaptativo."""

    def _get_metrics(self, response_usage: Any) -> MessageMetrics:
        metrics = super()._get_metrics(response_usage)
        metrics.cost = estimate_cost(self.id, metrics.input_tokens, metrics.output_tokens)
        return metrics

    def _parse_provider_response(self, response: Any, *args: Any, **kwargs: Any) -> ModelResponse:
        model_response = super()._parse_provider_response(response, *args, **kwargs)
        if _refused_without_text(response):
            model_response.content = REFUSAL_MESSAGE
        return model_response

    def _parse_provider_response_delta(
        self, response: Any, *args: Any, **kwargs: Any
    ) -> ModelResponse:
        model_response = super()._parse_provider_response_delta(response, *args, **kwargs)
        # só o evento final traz a mensagem inteira com o motivo da parada
        if response.type == "message_stop" and _refused_without_text(
            getattr(response, "message", None)
        ):
            model_response.content = REFUSAL_MESSAGE
        return model_response


@dataclass
class CurrentOpenAI(OpenAIResponses):
    """Modelos GPT-6 pela Responses API, exigida para raciocinar e chamar ferramenta."""

    def _get_metrics(self, response_usage: Any) -> MessageMetrics:
        metrics = super()._get_metrics(response_usage)
        metrics.cost = estimate_cost(self.id, metrics.input_tokens, metrics.output_tokens)
        return metrics


def current_claude(model_id: str, *, show_thinking: bool, **settings: Any) -> CurrentClaude:
    """O modelo pensa de qualquer jeito; `show_thinking` decide se o resumo volta na resposta."""
    thinking: dict[str, Any] = {"type": "adaptive", "block_binding": dict(_THINKING_BINDING)}
    if show_thinking:
        thinking["display"] = "summarized"
    return CurrentClaude(
        id=model_id,
        thinking=thinking,
        betas=[_THINKING_BINDING_BETA],
        max_tokens=_MAX_OUTPUT_TOKENS,
        **settings,
    )


def current_openai(model_id: str, **settings: Any) -> CurrentOpenAI:
    """Sem `store=False` a OpenAI guardaria a conversa, e o apagar do Automata não chega lá."""
    return CurrentOpenAI(id=model_id, store=False, **settings)
