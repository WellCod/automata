"""Consumo de run interrompido e de run pausado e retomado.

Cancelamento e queda da conexão gravavam o run sem consumo, e o run retomado depois da
aprovação gravava de novo os tokens gastos antes da pausa.
"""

import asyncio
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import pytest
from agno.db.in_memory import InMemoryDb
from agno.metrics import MessageMetrics
from agno.models.response import ModelResponse
from agno.tools.function import Function

import app.agents.tracking as tracking
from app.agents.factory import ResolvedVersion, agent_from
from app.agents.run_usage import metrics_since
from app.agents.tracking import RunRecord, TrackedAgent
from app.pricing import estimate_cost
from app.schemas.config import ConfigPayload
from tests.fake_models import ReplayModel

MODEL = "claude-haiku-4-5"
CALL = MessageMetrics(input_tokens=1000, output_tokens=100, total_tokens=1100)


@pytest.fixture
def recorded_runs(monkeypatch: pytest.MonkeyPatch) -> list[RunRecord]:
    records: list[RunRecord] = []
    monkeypatch.setattr(tracking, "persist", records.append)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-teste")
    monkeypatch.delenv("DEMO_REPLAY", raising=False)
    return records


@dataclass
class ToolThenHang(ReplayModel):
    """Chama a tool com consumo conhecido e trava na segunda chamada."""

    hang: bool = True

    def _first(self, messages: list[Any]) -> ModelResponse | None:
        if any(m.role == "tool" for m in messages):
            return None
        call = {"id": "c1", "type": "function", "function": {"name": "buscar", "arguments": "{}"}}
        return ModelResponse(role="assistant", tool_calls=[call], response_usage=CALL)

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        first = self._first(kwargs["messages"])
        if first is not None:
            return first
        if self.hang:
            await asyncio.sleep(60)
        return ModelResponse(role="assistant", content="pronto", response_usage=CALL)

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> Any:
        first = self._first(kwargs["messages"])
        if first is not None:
            yield first
            return
        yield ModelResponse(role="assistant", content="palavra " * 50)
        await asyncio.sleep(60)


def _agent(model: ReplayModel, *, confirmation: bool = False) -> TrackedAgent:
    payload = ConfigPayload.model_validate({"model_id": MODEL})
    agent = agent_from(uuid4(), ResolvedVersion("a", "Use", payload), tracked=True)
    assert isinstance(agent, TrackedAgent)
    agent.model = model
    agent.db = InMemoryDb()

    async def buscar() -> str:
        """Busca o pedido."""
        return "pedido em trânsito"

    tool = Function.from_callable(buscar)
    tool.requires_confirmation = confirmation
    agent.tools = [tool]
    return agent


async def _until(records: list[RunRecord]) -> RunRecord:
    for _ in range(100):
        if records:
            return records[0]
        await asyncio.sleep(0.05)
    raise AssertionError("nada gravado")


async def test_cancelado_sem_stream_grava_id_e_consumo(recorded_runs: list[RunRecord]) -> None:
    agent = _agent(ToolThenHang(id=MODEL))
    task = asyncio.create_task(agent.arun("onde está o pedido?", session_id="s1"))
    await asyncio.sleep(1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    record = await _until(recorded_runs)
    assert record.status == "cancelled"
    assert record.run_id and record.session_id == "s1"
    # a primeira chamada inteira, mais a estimativa da que estava em andamento
    assert record.input_tokens > 1000 and record.output_tokens >= 100
    assert record.cost and record.cost >= (estimate_cost(MODEL, 1000, 100) or 0)


async def test_conexao_fechada_no_meio_do_stream_grava_consumo(
    recorded_runs: list[RunRecord],
) -> None:
    agent = _agent(ToolThenHang(id=MODEL))
    stream = agent.arun("onde está o pedido?", session_id="s1", stream=True)
    async for event in stream:
        if "palavra" in str(getattr(event, "content", "")):
            break
    await stream.aclose()
    record = await _until(recorded_runs)
    assert record.status == "cancelled"
    # 400 caracteres já entregues valem cerca de 100 tokens de saída
    assert record.input_tokens > 1000 and record.output_tokens >= 190
    assert record.cost


async def test_run_retomado_grava_so_o_que_gastou_depois_da_pausa(
    recorded_runs: list[RunRecord],
) -> None:
    agent = _agent(ToolThenHang(id=MODEL, hang=False), confirmation=True)
    paused = await agent.arun("onde está o pedido?", session_id="s1")
    assert paused.is_paused
    for requirement in paused.requirements or []:
        requirement.confirm()
    done = await agent.acontinue_run(run_response=paused, session_id="s1")
    assert done.content == "pronto"
    before, after = recorded_runs
    assert before.total_tokens == after.total_tokens == 1100
    assert after.cost == pytest.approx(before.cost)


def test_diferenca_por_modelo_mantem_a_reserva_nova() -> None:
    before = {
        "input_tokens": 100,
        "output_tokens": 10,
        "total_tokens": 110,
        "details": {"model": [{"id": "a", "provider": "Anthropic", "input_tokens": 100}]},
    }
    after = {
        "input_tokens": 300,
        "output_tokens": 30,
        "total_tokens": 330,
        "details": {
            "model": [
                {"id": "a", "provider": "Anthropic", "input_tokens": 100},
                {"id": "b", "provider": "OpenAI", "input_tokens": 200, "output_tokens": 20},
            ]
        },
    }
    delta = metrics_since(after, before)
    assert delta["total_tokens"] == 220
    assert [entry["id"] for entry in delta["details"]["model"]] == ["b"]
    # contador reiniciado pelo Agno: vale o que veio
    assert metrics_since(before, after)["total_tokens"] == 110
