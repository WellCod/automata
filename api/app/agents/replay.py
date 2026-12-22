"""Modelo de replay para modo demo — responde de fixtures, sem chamar a API do provedor.

O roteiro (`fixtures/roteiro.json`) casa a pergunta com a resposta certa e, quando ela
precisa, com a ferramenta do agente: a busca, a aprovação e o resultado são de verdade, só
o texto do modelo é gravado. Pergunta fora do roteiro recebe a próxima resposta do ciclo.
"""

import itertools
import json
import re
import threading
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import uuid4

from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

_FIXTURES_DIR = Path(__file__).parent.parent.parent / "fixtures"
# ciclo de respostas por modelo, compartilhado pelo processo: a demo repete a sequência
_COUNTERS: dict[str, Iterator[str]] = {}
_LOCK = threading.Lock()

# a etapa de workflow recebe a saída das anteriores, que cita os assuntos do roteiro sem
# ser pergunta; as do roteiro são curtas
_MAX_QUESTION_CHARS = 200


class ScriptedTurn(BaseModel):
    """Uma pergunta do roteiro, com o texto gravado e a ferramenta que ele pressupõe."""

    model_config = ConfigDict(extra="forbid")

    # exemplo para o DEMO.md e para os testes; quem casa é o `match`
    question: str
    # cada item é uma alternativa: todos os começos de palavra dela precisam aparecer
    match: list[list[str]] = Field(min_length=1)
    # vazio: vale para o agente que tiver a ferramenta
    model_id: str | None = None
    tool: str | None = None
    tool_args: dict[str, Any] = Field(default_factory=dict)
    answer: str | None = None
    # índice da resposta no arquivo do modelo, em vez de repetir o texto aqui
    recorded_answer: int | None = None
    # ferramenta recusada, com erro ou sem resultado: a resposta não pode afirmar que deu certo
    failed_answer: str | None = None

    @model_validator(mode="after")
    def resposta_completa(self) -> ScriptedTurn:
        """Uma fonte de resposta só; com ferramenta, também a resposta de quando ela falha."""
        if (self.answer is None) == (self.recorded_answer is None):
            raise ValueError("informe answer ou recorded_answer")
        if self.recorded_answer is not None and self.model_id is None:
            raise ValueError("recorded_answer precisa de model_id")
        if self.tool is not None and self.failed_answer is None:
            raise ValueError("turno com ferramenta precisa de failed_answer")
        return self

    def matches(self, normalized_question: str) -> bool:
        return any(
            all(re.search(rf"\b{re.escape(start)}", normalized_question) for start in alternative)
            for alternative in self.match
        )


def _load_fixture(model_id: str) -> list[str]:
    """Respostas gravadas do modelo; sem arquivo próprio, as do `default.json`."""
    path = _FIXTURES_DIR / f"{model_id}.json"
    if not path.exists():
        path = _FIXTURES_DIR / "default.json"
    return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


@lru_cache(maxsize=1)
def load_script() -> tuple[ScriptedTurn, ...]:
    """Roteiro da demo, na ordem do arquivo: vale o primeiro turno que casar."""
    turns = json.loads((_FIXTURES_DIR / "roteiro.json").read_text(encoding="utf-8"))
    return tuple(ScriptedTurn.model_validate(turn) for turn in turns)


def _next_response(model_id: str) -> str:
    """Próxima resposta gravada do modelo, voltando ao começo depois da última."""
    with _LOCK:
        if model_id not in _COUNTERS:
            _COUNTERS[model_id] = itertools.cycle(_load_fixture(model_id))
        return next(_COUNTERS[model_id])


def _tool_names(tools: list[Any] | None) -> set[str]:
    """Nomes das ferramentas oferecidas nesta chamada, no formato que o Agno manda ao modelo."""
    return {
        str((tool.get("function") or {}).get("name"))
        for tool in tools or []
        if isinstance(tool, dict)
    }


def _current_turn(messages: list[Message]) -> tuple[str, list[Message]]:
    """Última mensagem do usuário e as que vieram depois dela."""
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].role == "user":
            content = messages[index].content
            return content if isinstance(content, str) else "", messages[index + 1 :]
    return "", []


def _tool_worked(result: Message) -> bool:
    """A ferramenta rodou e trouxe algo: recusa humana, erro e busca vazia não contam."""
    if result.tool_call_error:
        return False
    try:
        content = json.loads(str(result.content))
    except ValueError:
        return True
    return not (isinstance(content, dict) and content.get("trechos") == [])


def _scripted_response(
    model_id: str, messages: list[Message], tools: list[Any] | None
) -> ModelResponse | None:
    """Resposta do roteiro para a pergunta atual; None quando ela está fora dele."""
    from app.guardrails.input import normalize

    question, later_messages = _current_turn(messages)
    if not question or len(question) > _MAX_QUESTION_CHARS:
        return None
    normalized_question = normalize(question)
    available_tools = _tool_names(tools)
    results = {message.tool_name: message for message in later_messages if message.role == "tool"}
    for turn in load_script():
        if turn.model_id not in (None, model_id) or not turn.matches(normalized_question):
            continue
        if turn.tool is None:
            return ModelResponse(content=_answer(turn), role="assistant")
        result = results.get(turn.tool)
        if result is not None:
            answer = _answer(turn) if _tool_worked(result) else turn.failed_answer
            return ModelResponse(content=answer, role="assistant")
        if turn.tool in available_tools:
            return ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        # único por chamada: a aprovação casa a decisão pelo id
                        "id": f"demo_{uuid4().hex}",
                        "type": "function",
                        "function": {
                            "name": turn.tool,
                            "arguments": json.dumps(turn.tool_args, ensure_ascii=False),
                        },
                    }
                ],
            )
    return None


def _answer(turn: ScriptedTurn) -> str:
    if turn.answer is not None:
        return turn.answer
    assert turn.model_id is not None and turn.recorded_answer is not None
    return _load_fixture(turn.model_id)[turn.recorded_answer]


@dataclass
class ReplayModel(Model):
    """Substituto do modelo real no modo demo — retorna respostas pré-gravadas."""

    id: str = "replay"
    name: str = "Replay"
    provider: str = "Demo"

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        messages = kwargs.get("messages") or (args[0] if args else [])
        scripted = _scripted_response(self.id, messages, kwargs.get("tools"))
        return scripted or ModelResponse(content=_next_response(self.id), role="assistant")

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self.invoke(*args, **kwargs)

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield self.invoke(*args, **kwargs)

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        raise NotImplementedError

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        raise NotImplementedError
