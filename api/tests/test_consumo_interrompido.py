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

import app.agents.run_cost as run_cost
import app.agents.tracking as tracking
from app.agents.factory import ResolvedTeam, ResolvedVersion, agent_from, team_from
from app.agents.run_usage import metrics_since
from app.agents.tracking import RunRecord, TrackedAgent, TrackedTeam
from app.pricing import estimate_cost
from app.schemas.config import ConfigPayload
from tests.fake_models import ReplayModel

MODEL = "claude-haiku-4-5"
CALL = MessageMetrics(input_tokens=1000, output_tokens=100, total_tokens=1100)


@pytest.fixture
def recorded_runs(monkeypatch: pytest.MonkeyPatch, subject_lock_free: None) -> list[RunRecord]:
    records: list[RunRecord] = []
    monkeypatch.setattr(tracking, "persist", records.append)
    # sem banco aqui: a recusa de run pausado tem teste próprio, em test_aprovacoes_e_times
    monkeypatch.setattr(tracking, "refuse_undecided", lambda *_: None)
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


@dataclass
class TwoTools(ReplayModel):
    """Chama `buscar`, depois `conferir`, e só então responde; `hang` trava a resposta."""

    hang: bool = True
    fail: bool = False

    def _respond(self, messages: list[Any]) -> ModelResponse:
        answered = sum(1 for message in messages if message.role == "tool")
        if answered == 2:
            if self.fail:
                raise RuntimeError("provedor fora do ar")
            return ModelResponse(role="assistant", content="pronto", response_usage=CALL)
        function = {"name": ["buscar", "conferir"][answered], "arguments": "{}"}
        call = {"id": f"c{answered}", "type": "function", "function": function}
        return ModelResponse(role="assistant", tool_calls=[call], response_usage=CALL)

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._respond(kwargs["messages"])

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> Any:
        response = self._respond(kwargs["messages"])
        if response.content and self.hang:
            yield ModelResponse(role="assistant", content="palavra " * 100)
            await asyncio.sleep(60)
        yield response


def _two_tools(executed: list[str]) -> list[Function]:
    """`buscar` pede confirmação e `conferir` roda direto."""

    async def buscar() -> str:
        """Busca o pedido."""
        executed.append("buscar")
        return "pedido em trânsito"

    async def conferir() -> str:
        """Confere o pedido."""
        executed.append("conferir")
        return "conferido"

    tools = [Function.from_callable(buscar), Function.from_callable(conferir)]
    tools[0].requires_confirmation = True
    return tools


def _team() -> TrackedTeam:
    member = ResolvedVersion("m", "m", ConfigPayload.model_validate({"model_id": MODEL}))
    leader_payload = {"model_id": MODEL, "team": {"members": [{"agent_id": str(uuid4())}]}}
    leader = ResolvedVersion("l", "l", ConfigPayload.model_validate(leader_payload))
    return team_from(uuid4(), ResolvedTeam(leader=leader, members=[(uuid4(), member)]))


def _agent(model: ReplayModel, *, confirmation: bool = False, **settings: Any) -> TrackedAgent:
    payload = ConfigPayload.model_validate({"model_id": MODEL, **settings})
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


@pytest.mark.parametrize("kind", ["agent", "team"])
async def test_conexao_fechada_depois_da_retomada_grava_o_que_veio_depois_da_pausa(
    recorded_runs: list[RunRecord], monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """A retomada não passa pelo pre hook: o run saía com consumo zero."""
    monkeypatch.setattr(tracking, "claim_approvals", lambda _run, _config, given, _stored: given)
    component: TrackedAgent | TrackedTeam = (
        _team() if kind == "team" else _agent(TwoTools(id=MODEL))
    )
    component.model = TwoTools(id=MODEL)
    component.db = InMemoryDb()
    component.tools = _two_tools([])
    paused: Any = None
    stream = component.arun("onde está?", session_id="s1", stream=True, yield_run_output=True)
    async for event in stream:
        paused = event
    assert recorded_runs[0].total_tokens == 1100
    recorded_runs.clear()
    for requirement in paused.requirements:
        requirement.confirm()
    stream = component.acontinue_run(
        run_response=paused, requirements=paused.requirements, session_id="s1", stream=True
    )
    async for event in stream:
        if "palavra" in str(getattr(event, "content", "")):
            break
    await stream.aclose()
    record = await _until(recorded_runs)
    assert record.status == "cancelled"
    # a chamada de depois da pausa e a estimativa da que travou, sem a de antes da pausa
    assert 1000 < record.input_tokens < 2000
    assert record.output_tokens >= 190
    assert record.cost


async def test_run_com_erro_retomado_pelo_id_nao_conta_de_novo(
    recorded_runs: list[RunRecord],
) -> None:
    model = TwoTools(id=MODEL, hang=False, fail=True)
    agent = _agent(model)
    executed: list[str] = []
    agent.tools = _two_tools(executed)
    agent.tools[0].requires_confirmation = False
    failed = await agent.arun("onde está o pedido?", session_id="s1")
    assert [run.total_tokens for run in recorded_runs] == [2200]
    model.fail = False
    done = await agent.acontinue_run(run_id=failed.run_id, session_id="s1")
    assert done.content == "pronto"
    assert executed == ["buscar", "conferir"]
    assert [run.total_tokens for run in recorded_runs] == [2200, 1100]


async def test_teto_de_custo_vale_depois_da_retomada(recorded_runs: list[RunRecord]) -> None:
    """O Agno não põe as mensagens no contexto da retomada: o gasto lido era zero."""
    agent = _agent(TwoTools(id=MODEL, hang=False), run={"max_cost_usd": 0.01})
    executed: list[str] = []
    agent.tools = _two_tools(executed)
    paused = await agent.arun("onde está o pedido?", session_id="s1")
    # uma chamada cabe no teto; a segunda, já na retomada, passa dele
    one_call = estimate_cost(MODEL, 1000, 100) or 0
    for hook in agent.tool_hooks or []:
        for cell in hook.__closure__ or ():
            # o gancho guarda o método `check`, ligado ao teto do agente
            cap = getattr(cell.cell_contents, "__self__", None)
            if isinstance(cap, run_cost.CostCap):
                cap.limit_usd = one_call * 1.5
    for requirement in paused.requirements or []:
        requirement.confirm()
    await agent.acontinue_run(run_response=paused, session_id="s1")
    assert executed == ["buscar"]
    assert recorded_runs[-1].stop_reason == run_cost.STOP_RUN_COST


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
