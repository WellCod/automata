"""O run do time grava o consumo do líder e dos membros (ADR-0011).

O Agno soma as métricas dos membros só na sessão, não no run do time. Antes do coletor
de consumo, o `usage_event` de um time com um líder de 20 tokens e um membro de 1.000
gravava 20: custo, orçamento e analytics de time contavam só o líder.
"""

from typing import Any
from uuid import uuid4

import pytest
from agno.db.in_memory import InMemoryDb
from agno.metrics import MessageMetrics

import app.agents.tracking as tracking
from app.agents.factory import ResolvedTeam, ResolvedVersion, team_from
from app.agents.tracking import RunRecord
from app.pricing import estimate_cost
from app.schemas.config import ConfigPayload
from tests.fake_models import DelegatingModel, FixedReplyModel

LEADER_MODEL = "claude-sonnet-4-6"
MEMBER_MODEL = "claude-haiku-4-5"
LEADER_TOKENS_PER_CALL = 10
MEMBER_TOKENS = 1000


class MeteredLeader(DelegatingModel):
    """Líder dos testes de time, gastando um número fixo de tokens de saída a cada chamada."""

    def _respond(self, messages: list[Any], tools: list[Any]) -> Any:
        response = super()._respond(messages, tools)
        response.response_usage = MessageMetrics(
            output_tokens=LEADER_TOKENS_PER_CALL, total_tokens=LEADER_TOKENS_PER_CALL
        )
        return response


@pytest.fixture
def recorded_runs(monkeypatch: pytest.MonkeyPatch, subject_lock_free: None) -> list[RunRecord]:
    """Os registros que iriam para o banco, sem banco."""
    records: list[RunRecord] = []
    monkeypatch.setattr(tracking, "persist", records.append)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-teste")
    monkeypatch.delenv("DEMO_REPLAY", raising=False)
    return records


def _team_with_one_member(
    *, budget_limit: float | None = None, member_fallback: str | None = None
) -> Any:
    """Time montado pela factory, com os modelos trocados por falsos de consumo conhecido."""
    member_id = uuid4()
    leader_payload = ConfigPayload.model_validate(
        {"model_id": LEADER_MODEL, "team": {"members": [{"agent_id": str(member_id)}]}}
    )
    member_payload = ConfigPayload.model_validate(
        {
            "model_id": MEMBER_MODEL,
            "run": {"fallback_models": [member_fallback] if member_fallback else []},
        }
    )
    team = team_from(
        uuid4(),
        ResolvedTeam(
            leader=ResolvedVersion(
                "Atendimento", "Use para atendimento", leader_payload, budget_limit_usd=budget_limit
            ),
            members=[(member_id, ResolvedVersion("Cadastro", "Busca clientes", member_payload))],
        ),
    )
    team.model = MeteredLeader(id=LEADER_MODEL, member_id=str(member_id))
    team.members[0].model = FixedReplyModel(  # type: ignore[union-attr]
        id=MEMBER_MODEL, reply="cliente 42 encontrado", tokens=MEMBER_TOKENS
    )
    # em produção o AgentOS injeta o banco; no stream a saída final vem da sessão gravada
    team.db = InMemoryDb()
    return team


def _expected_cost() -> float:
    # o líder chama o modelo duas vezes: para delegar e para responder com o resultado
    leader_cost = estimate_cost(LEADER_MODEL, 0, 2 * LEADER_TOKENS_PER_CALL)
    member_cost = estimate_cost(MEMBER_MODEL, 0, MEMBER_TOKENS)
    assert leader_cost is not None and member_cost is not None
    return leader_cost + member_cost


async def test_run_do_time_soma_o_consumo_do_membro(recorded_runs: list[RunRecord]) -> None:
    team = _team_with_one_member()
    await team.arun("busque o cliente 42")

    [record] = recorded_runs
    assert record.total_tokens == 2 * LEADER_TOKENS_PER_CALL + MEMBER_TOKENS
    assert record.output_tokens == 2 * LEADER_TOKENS_PER_CALL + MEMBER_TOKENS
    # cada parte pelo preço do próprio modelo
    assert record.cost == pytest.approx(_expected_cost())
    _assert_member_share(record, team)


def _assert_member_share(record: RunRecord, team: Any) -> None:
    """A parte do membro aparece separada e já está dentro do total do run (ADR-0065)."""
    assert record.member_usage is not None
    (share,) = record.member_usage
    assert share["agent_id"] == str(team.members[0].id)
    assert (share["name"], share["runs"], share["total_tokens"]) == ("Cadastro", 1, MEMBER_TOKENS)
    assert share["cost"] == pytest.approx(estimate_cost(MEMBER_MODEL, 0, MEMBER_TOKENS))


async def test_run_do_time_em_stream_tambem_soma_o_membro(
    recorded_runs: list[RunRecord],
) -> None:
    team = _team_with_one_member()
    async for _ in team.arun("busque o cliente 42", stream=True, stream_events=True):
        pass

    [record] = recorded_runs
    assert record.total_tokens == 2 * LEADER_TOKENS_PER_CALL + MEMBER_TOKENS
    assert record.cost == pytest.approx(_expected_cost())
    _assert_member_share(record, team)


async def test_coletor_comeca_vazio_no_run_seguinte(recorded_runs: list[RunRecord]) -> None:
    """O mesmo time rodando duas vezes não carrega o consumo do run anterior.

    Uma sessão por run: na mesma sessão, o líder falso veria no histórico o resultado
    da delegação anterior e responderia sem delegar.
    """
    team = _team_with_one_member()
    await team.arun("busque o cliente 42", session_id=str(uuid4()))
    await team.arun("busque o cliente 42", session_id=str(uuid4()))

    first, second = recorded_runs
    assert first.total_tokens == second.total_tokens == 2 * LEADER_TOKENS_PER_CALL + MEMBER_TOKENS


@pytest.mark.parametrize("missing_model", [MEMBER_MODEL, "claude-opus-4-7"])
async def test_teto_do_time_exige_preco_do_membro_e_da_reserva(
    recorded_runs: list[RunRecord], monkeypatch: pytest.MonkeyPatch, missing_model: str
) -> None:
    from app import budget, pricing

    original = pricing.prices()
    monkeypatch.setattr(
        pricing,
        "prices",
        lambda: {
            model_id: price for model_id, price in original.items() if model_id != missing_model
        },
    )
    monkeypatch.setattr(budget, "cached_spend", lambda _config_id: 0.0)
    team = _team_with_one_member(budget_limit=1.0, member_fallback="claude-opus-4-7")
    await team.arun("consulte o cadastro fictício")

    [record] = recorded_runs
    assert record.status == "blocked"
    assert record.blocked_by == budget.RULE_BUDGET
    assert record.block_detail is not None
    assert record.block_detail["models_without_price"] == (missing_model,)
    assert record.total_tokens == 0
