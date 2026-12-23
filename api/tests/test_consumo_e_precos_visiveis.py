"""Parte de cada membro nas execuções e tabela de preços em uso (ADR-0065)."""

import json
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agents.member_usage import merge_shares
from app.db import get_engine
from app.models.run import AgentRun
from app.models.usage import UsageEvent
from tests.test_alerts import _agent, client, db_url  # noqa: F401


def test_execucoes_do_time_mostram_a_parte_de_cada_membro(client: TestClient) -> None:  # noqa: F811
    config_id = _agent(client, "com membros")
    share = {
        "agent_id": str(uuid4()),
        "name": "Cadastro",
        "runs": 2,
        "input_tokens": 10,
        "output_tokens": 20,
        "total_tokens": 30,
        "cost": 0.002,
    }
    with Session(get_engine()) as session:
        session.add(
            AgentRun(
                agent_config_id=UUID(config_id),
                user_id="u",
                run_id="com-membro",
                status="success",
                member_usage=[share],
            )
        )
        session.add(
            AgentRun(
                agent_config_id=UUID(config_id), user_id="u", run_id="sem-membro", status="success"
            )
        )
        session.commit()
    page = client.get(f"/api/v1/configs/{config_id}/runs").raise_for_status().json()
    shares = {run["run_id"]: run["member_usage"] for run in page["items"]}
    assert shares == {"com-membro": [share], "sem-membro": []}


@pytest.mark.parametrize(
    ("detail", "reason"),
    [
        ({"scope": "person"}, "limite por pessoa"),
        ({"scope": "workflow", "step": "Triagem"}, "orçamento do workflow"),
        ({"spent_usd": 2.0, "limit_usd": 1.0}, None),
    ],
)
def test_bloqueio_diz_qual_orcamento_barrou(detail: dict[str, object], reason: str | None) -> None:
    from app.routers.runs import rule_reason

    assert rule_reason(detail) == reason


def test_retomada_soma_a_parte_do_mesmo_membro() -> None:
    def share(name: str, tokens: int, cost: float | None) -> dict[str, object]:
        return {
            "agent_id": name,
            "name": name,
            "runs": 1,
            "input_tokens": 0,
            "output_tokens": tokens,
            "total_tokens": tokens,
            "cost": cost,
        }

    merged = merge_shares([share("a", 10, 0.1)], [share("a", 5, 0.2), share("b", 1, None)])
    by_name = {row["name"]: row for row in merged or []}
    assert (by_name["a"]["runs"], by_name["a"]["total_tokens"]) == (2, 15)
    assert by_name["a"]["cost"] == pytest.approx(0.3)
    assert by_name["b"]["cost"] is None


def test_tabela_de_precos_mostra_origem_e_modelo_em_uso_sem_preco(
    client: TestClient,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import budget, pricing
    from app.settings import get_settings

    config_id = _agent(client, "usa haiku")
    extras = [
        {"id": "extra-com-preco", "provider": "openai", "input_price": 2, "output_price": 8},
        {"id": "extra-sem-preco", "provider": "openai"},
    ]
    monkeypatch.setenv("EXTRA_MODELS", json.dumps(extras))
    monkeypatch.setenv("MODEL_PRICES", '{"gpt-4o": {"input": 1, "output": 4}}')
    get_settings.cache_clear()
    pricing._overrides.cache_clear()
    with Session(get_engine()) as session:
        # juiz ou classificador: não está em nenhum payload, mas gastou neste mês
        session.add(
            UsageEvent(
                agent_config_id=UUID(config_id),
                user_id="u",
                model_id="extra-sem-preco",
                period=budget.current_period(),
            )
        )
        session.commit()
    rows = client.get("/api/v1/models/price-table").raise_for_status().json()
    monkeypatch.undo()
    get_settings.cache_clear()
    pricing._overrides.cache_clear()

    table = {row.pop("model_id"): row for row in rows}
    assert table["claude-haiku-4-5"] == {
        "input": 1.0,
        "output": 5.0,
        "source": "table",
        "priced": True,
        "in_use": True,
    }
    assert (table["gpt-4o"]["input"], table["gpt-4o"]["source"]) == (1.0, "model_prices")
    assert table["extra-com-preco"]["source"] == "extra_models"
    assert table["extra-com-preco"]["in_use"] is False
    assert table["extra-sem-preco"] == {
        "input": None,
        "output": None,
        "source": None,
        "priced": False,
        "in_use": True,
    }
