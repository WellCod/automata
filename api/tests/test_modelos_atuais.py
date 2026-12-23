"""Modelos atuais da Anthropic e da OpenAI: montagem, preço por faixa e desligamento (ADR-0068)."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from agno.metrics import MessageMetrics, ModelMetrics, RunMetrics
from agno.models.anthropic import Claude
from agno.models.openai import OpenAIResponses
from anthropic.types import Message as AnthropicMessage
from fastapi.testclient import TestClient

from app.agents import shutdowns
from app.agents.capabilities import get_capabilities
from app.agents.models_map import provider_of, resolve_model
from app.agents.run_cost import spent
from app.billing_source import billing_source
from app.pricing import billing_costs, estimate_cost, run_cost
from app.schemas.config import CapabilityFlags
from app.settings import get_settings

CLAUDE_MODELS = ["claude-fable-5-2", "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"]
GPT_MODELS = ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"]
HAIKU = "claude-haiku-5-5"


@pytest.fixture(autouse=True)
def _provider_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in ("DEMO_REPLAY", "MODEL_PRICES", "ANTHROPIC_BASE_URL", "OPENAI_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    # endereço válido: montar o app cria o engine, sem conectar
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@localhost/db")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-teste")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-teste")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.parametrize("model_id", [*CLAUDE_MODELS, *GPT_MODELS])
def test_modelo_atual_tem_capabilities_e_preco(model_id: str) -> None:
    capabilities = get_capabilities(model_id)
    assert capabilities.structured_output and capabilities.vision
    assert capabilities.extended_thinking is (model_id in CLAUDE_MODELS)
    assert estimate_cost(model_id, 1_000, 1_000)
    assert shutdowns.shutdown_of(model_id) is None


@pytest.mark.parametrize("model_id", CLAUDE_MODELS)
@pytest.mark.parametrize("shows_thinking", [True, False])
def test_claude_descarta_o_raciocinio_de_historico_mudado(
    model_id: str, shows_thinking: bool
) -> None:
    """A janela de turnos e a compactação mudam o histórico; sem isto a Anthropic devolve 400."""
    model = resolve_model(model_id, CapabilityFlags(extended_thinking=shows_thinking))
    assert isinstance(model, Claude)
    params = model.get_request_params()
    assert params["thinking"]["type"] == "adaptive"
    assert params["thinking"]["block_binding"] == {"prefix_mismatch_behavior": "drop_block"}
    assert (params["thinking"].get("display") == "summarized") is shows_thinking
    assert "thinking-binding-controls-2026-08-01" in params["betas"]
    # o raciocínio conta no limite de saída
    assert params["max_tokens"] == 16_000


@pytest.mark.parametrize("model_id", GPT_MODELS)
def test_openai_usa_a_responses_api_sem_guardar_a_conversa(model_id: str) -> None:
    model = resolve_model(model_id)
    assert isinstance(model, OpenAIResponses)
    params = model.get_request_params(messages=[])
    assert params["store"] is False
    assert "reasoning.encrypted_content" in params["include"]
    assert provider_of(model_id) == "openai"
    assert billing_source(model.get_provider()) == "openai"


def test_modelo_antigo_continua_montando_como_antes() -> None:
    params = resolve_model("claude-haiku-4-5").get_request_params()  # type: ignore[attr-defined]
    assert "thinking" not in params and "betas" not in params


# --- preço por faixa ---


@pytest.mark.parametrize(
    ("model_id", "limit", "short", "long"),
    [
        (HAIKU, 100_000, (0.10, 0.50), (0.50, 2.50)),
        ("gpt-6.3-astra", 272_000, (8, 40), (16, 60)),
        ("gpt-6.2-sol", 272_000, (2, 10), (4, 15)),
        ("gpt-6.1-terra", 272_000, (1, 5), (2, 7.5)),
        ("gpt-6-luna", 272_000, (0.10, 0.50), (0.20, 0.75)),
    ],
)
def test_prompt_longo_custa_pela_faixa_de_cima(
    model_id: str, limit: int, short: tuple[float, float], long: tuple[float, float]
) -> None:
    def expected(prompt: int, price: tuple[float, float]) -> Any:
        return pytest.approx((prompt * price[0] + 1_000 * price[1]) / 1_000_000)

    assert estimate_cost(model_id, limit, 1_000) == expected(limit, short)
    assert estimate_cost(model_id, limit + 1, 1_000) == expected(limit + 1, long)


def test_preco_do_contrato_nao_ganha_faixa(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODEL_PRICES", '{"claude-haiku-5-5": {"input": 1, "output": 1}}')
    get_settings.cache_clear()
    assert estimate_cost(HAIKU, 1_000_000, 0) == pytest.approx(1.0)


@pytest.mark.parametrize("model_id", [HAIKU, "gpt-6-luna"])
def test_cada_chamada_sai_com_o_custo_da_propria_faixa(model_id: str) -> None:
    """Dez chamadas curtas somam mais que o limite, e nenhuma delas é longa."""
    usage: Any
    if model_id == HAIKU:
        usage = _anthropic_reply("end_turn").usage.model_copy(
            update={"input_tokens": 60_000, "output_tokens": 100}
        )
    else:
        usage = SimpleNamespace(
            input_tokens=60_000,
            output_tokens=100,
            total_tokens=60_100,
            input_tokens_details=None,
            output_tokens_details=None,
        )
    metrics = resolve_model(model_id)._get_metrics(usage)  # type: ignore[attr-defined]
    assert metrics.cost == pytest.approx(estimate_cost(model_id, 60_000, 100))


def test_run_com_reserva_soma_o_custo_de_cada_modelo() -> None:
    """Só o Haiku informa custo por chamada: o total não pode ficar só com a parte dele."""
    metrics = RunMetrics(
        total_tokens=300,
        cost=0.02,
        details={
            "model": [
                ModelMetrics(id=HAIKU, provider="Anthropic", input_tokens=200_000, cost=0.02),
                ModelMetrics(id="gpt-4o", provider="OpenAI", input_tokens=1_000_000),
            ]
        },
    )
    assert run_cost(metrics, HAIKU) == pytest.approx(2.52)
    assert billing_costs(metrics, HAIKU, 2.52) == {"anthropic": [0.02], "openai": [2.5]}


def test_teto_do_run_soma_chamada_por_chamada() -> None:
    calls = [
        SimpleNamespace(
            role="assistant", metrics=MessageMetrics(input_tokens=60_000, output_tokens=0)
        )
        for _ in range(2)
    ]
    assert spent(calls, HAIKU) == pytest.approx(0.012)


# --- recusa do provedor ---


def _anthropic_reply(stop_reason: str, *content: dict[str, Any]) -> AnthropicMessage:
    return AnthropicMessage.model_validate(
        {
            "id": "msg",
            "type": "message",
            "role": "assistant",
            "model": HAIKU,
            "content": list(content),
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 1},
        }
    )


def test_recusa_do_provedor_nao_vira_resposta_vazia() -> None:
    from anthropic.lib.streaming import MessageStopEvent

    model: Any = resolve_model(HAIKU)
    refused = _anthropic_reply("refusal")
    assert "recusou" in model._parse_provider_response(refused).content
    stop = MessageStopEvent(type="message_stop", message=refused)
    assert "recusou" in model._parse_provider_response_delta(stop).content
    # texto que já saiu no stream não é repetido nem trocado
    partial = _anthropic_reply("refusal", {"type": "text", "text": "Começo", "citations": None})
    assert model._parse_provider_response(partial).content == "Começo"
    stop = MessageStopEvent(type="message_stop", message=partial)
    assert not model._parse_provider_response_delta(stop).content


# --- desligamento ---


def test_datas_de_desligamento_da_openai() -> None:
    today = date(2026, 12, 23)
    assert shutdowns.is_retired("o3", today) and shutdowns.is_retired("o3-mini", today)
    assert not shutdowns.is_retired("gpt-4o", today)
    assert shutdowns.is_retired("gpt-4o", date(2027, 1, 14))
    for model_id, shutdown in shutdowns.SHUTDOWNS.items():
        assert shutdowns.shutdown_of(shutdown.successor) is None, model_id


def test_extra_models_com_o_mesmo_id_nao_e_dado_como_desligado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Azure mantém prazo próprio: a data da OpenAI não vale para o endpoint do cliente."""
    monkeypatch.setenv("EXTRA_MODELS", '[{"id": "gpt-4o", "provider": "openai"}]')
    assert shutdowns.shutdown_of("gpt-4o") is None


def test_rota_dos_desligamentos() -> None:
    from app.main import create_app

    client = TestClient(create_app(auto_provision_dbs=False, enable_auth=False))
    rows = client.get("/api/v1/models/shutdowns").json()
    assert rows["o3"] == {"shutdown_on": "2026-12-11", "successor": "gpt-6.2-sol", "retired": True}
    assert set(rows) == {"o3", "o3-mini", "gpt-4o", "gpt-4o-mini"}


@pytest.mark.parametrize(
    ("in_use", "status", "expected"),
    [
        ({"claude-opus-5-6"}, "ok", "Nenhum modelo"),
        ({"gpt-4o"}, "attention", "gpt-4o sai em 14/01/2027"),
        ({"gpt-4o", "o3"}, "failing", "o3 saiu em 11/12/2026"),
    ],
)
def test_saude_avisa_do_modelo_que_o_provedor_desliga(
    monkeypatch: pytest.MonkeyPatch, in_use: set[str], status: str, expected: str
) -> None:
    from app import instance_health

    monkeypatch.setattr(instance_health, "published_models", lambda _session: in_use)
    part = instance_health._models(None, datetime(2026, 12, 23, tzinfo=UTC))  # type: ignore[arg-type]
    assert part.status == status
    assert expected in part.message
