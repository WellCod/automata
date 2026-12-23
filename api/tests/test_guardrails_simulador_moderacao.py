"""Moderação no simulador (ADR-0063): só a pedido, e a queda do provedor aparece."""

from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from app.guardrails.simulator import SimulatedRule, simulate
from app.schemas.config import ConfigPayload, GuardrailSettings


class _FakeModeration:
    """Cliente da OpenAI no lugar do que o Agno importa; conta as chamadas."""

    calls: list[Any] = []
    result: Any = None

    def __init__(self, **kwargs: Any) -> None:
        self.moderations = self

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs["input"])
        if self.result is None:
            raise RuntimeError("fora do ar")
        return SimpleNamespace(results=[self.result])


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> type[_FakeModeration]:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-teste")
    monkeypatch.setattr("openai.AsyncOpenAI", _FakeModeration)
    monkeypatch.setattr(_FakeModeration, "calls", [])
    monkeypatch.setattr(_FakeModeration, "result", None)
    return _FakeModeration


def _verdict(flagged: bool) -> SimpleNamespace:
    categories = SimpleNamespace(model_dump=lambda: {"violence": flagged, "hate": False})
    scores = SimpleNamespace(model_dump=lambda: {"violence": 0.9, "hate": 0.0})
    return SimpleNamespace(flagged=flagged, categories=categories, category_scores=scores)


async def _moderation(external_checks: bool, **settings: Any) -> SimulatedRule:
    guardrails = GuardrailSettings(moderation=True, **settings)
    payload = ConfigPayload(model_id="claude-haiku-4-5", guardrails=guardrails)
    rules = await simulate(
        payload, uuid4(), "editora", "input", "texto", external_checks=external_checks
    )
    [rule] = [rule for rule in rules if rule.rule == "moderation"]
    return rule


async def test_sem_pedido_o_texto_nao_sai_da_instancia(provider: type[_FakeModeration]) -> None:
    rule = await _moderation(external_checks=False)
    assert (rule.mode, rule.outcome) == ("enforced", "not_run")
    assert provider.calls == []


@pytest.mark.parametrize(("flagged", "outcome"), [(True, "blocked"), (False, "passed")])
async def test_resultado_da_moderacao(
    provider: type[_FakeModeration],
    monkeypatch: pytest.MonkeyPatch,
    flagged: bool,
    outcome: str,
) -> None:
    monkeypatch.setattr(provider, "result", _verdict(flagged))
    rule = await _moderation(external_checks=True)
    assert rule.outcome == outcome
    if flagged:
        assert "violence" in (rule.detail or "") and "hate" not in (rule.detail or "")
    assert len(provider.calls) == 1


async def test_regra_em_observacao_diz_o_que_faria(
    provider: type[_FakeModeration], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(provider, "result", _verdict(True))
    rule = await _moderation(external_checks=True, observe=["moderation"])
    assert (rule.mode, rule.outcome) == ("observed", "blocked")


@pytest.mark.parametrize(("on_failure", "text"), [("allow", "deixaria"), ("block", "bloquearia")])
async def test_provedor_fora_do_ar_nao_aparece_como_aprovado(
    provider: type[_FakeModeration], on_failure: str, text: str
) -> None:
    rule = await _moderation(external_checks=True, moderation_on_failure=on_failure)
    assert rule.outcome == "unavailable" and text in (rule.detail or "")
