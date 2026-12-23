"""Teto mensal por usuário final e orçamento do workflow (ADR-0065)."""

import json
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.test_workflows import (
    _agent,
    _decide,
    _items,
    _publish,
    _review_workflow,
    _run,
    _runs,
    _step,
    _workflow_run,
)
from tests.test_workflows import client as client

# o próximo run, por barato que seja, passa do teto de um centavo
ALMOST_A_CENT = 0.0099999


def _spend(config_id: str, cost: float, **columns: Any) -> None:
    from app.db import get_engine
    from app.repositories.usage import UsageRepository

    with Session(get_engine()) as session:
        UsageRepository(session).record_event(
            agent_config_id=UUID(config_id),
            user_id="consumo-ficticio",
            model_id="claude-haiku-4-5",
            input_tokens=1,
            output_tokens=1,
            total_tokens=2,
            cost=cost,
            **columns,
        )
        session.commit()


def _budget(client: TestClient, config_id: str, limit_usd: float) -> dict[str, Any]:
    resp = client.put(
        f"/api/v1/configs/{config_id}/budget", json={"monthly_usd": limit_usd, "hard_stop": True}
    )
    assert resp.status_code == 200, resp.text
    result: dict[str, Any] = resp.json()
    return result


# --- workflow ---


def test_gasto_das_etapas_soma_no_workflow_e_no_agente(client: TestClient) -> None:
    agent = _agent(client, "etapa medida", "claude-haiku-4-5")
    workflow = _publish(
        client, "workflow", "fluxo medido", {"workflow": {"steps": [_step("a", agent)]}}
    )
    _run(client, workflow, "oi")
    spent = client.get(f"/api/v1/configs/{workflow}/budget").json()["spent_usd"]
    assert spent > 0
    assert client.get(f"/api/v1/configs/{agent}/budget").json()["spent_usd"] == spent


def test_workflow_estourado_nem_comeca(client: TestClient) -> None:
    from app.workflow_budget import WORKFLOW_BUDGET_MESSAGE

    agent = _agent(client, "etapa que não roda", "claude-haiku-4-5")
    workflow = _publish(
        client, "workflow", "fluxo estourado", {"workflow": {"steps": [_step("a", agent)]}}
    )
    _spend(agent, 2, workflow_config_id=UUID(workflow))
    assert _budget(client, workflow, 1)["level"] == "exceeded"

    assert _run(client, workflow, "oi")["content"] == WORKFLOW_BUDGET_MESSAGE
    run = _workflow_run(workflow)
    assert (run.status, run.blocked_by) == ("blocked", "budget_exceeded")
    assert run.block_detail["scope"] == "workflow" and run.block_detail["step"] is None
    assert _runs(client, agent) == 0

    stream = client.post(f"/workflows/{workflow}/runs", data={"message": "oi", "stream": "true"})
    assert WORKFLOW_BUDGET_MESSAGE in stream.text
    assert "spent_usd" not in stream.text and _runs(client, agent) == 0


def _container(kind: str, first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    if kind == "condition":
        rule = {"kind": "always", "source": "input", "value": ""}
        return {
            "type": "condition",
            "name": "desvio",
            "rule": rule,
            "steps": [first, second],
            "else_steps": [],
        }
    return {"type": "loop", "name": "voltas", "max_iterations": 3, "steps": [first]}


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("kind", ["sequence", "condition", "loop"])
def test_estouro_no_meio_para_o_fluxo(client: TestClient, kind: str, stream: bool) -> None:
    from app.workflow_budget import WORKFLOW_BUDGET_MESSAGE

    label = f"{kind} {stream}"
    first_agent = _agent(client, f"primeira {label}", "claude-haiku-4-5")
    second_agent = _agent(client, f"segunda {label}", "claude-sonnet-4-6")
    # "se falhar, segue" não vale para o orçamento do fluxo
    first = _step("primeira", first_agent, on_error="continue")
    second = _step("segunda", second_agent, on_error="continue")
    steps = [first, second] if kind == "sequence" else [_container(kind, first, second)]
    workflow = _publish(client, "workflow", f"fluxo {label}", {"workflow": {"steps": steps}})
    _spend(first_agent, ALMOST_A_CENT, workflow_config_id=UUID(workflow))
    _budget(client, workflow, 0.01)

    resp = client.post(
        f"/workflows/{workflow}/runs", data={"message": "oi", "stream": str(stream).lower()}
    )
    assert WORKFLOW_BUDGET_MESSAGE in resp.text
    run = _workflow_run(workflow)
    assert (run.status, run.blocked_by) == ("blocked", "budget_exceeded")
    assert run.block_detail["step"] == ("primeira" if kind == "loop" else "segunda")
    assert _runs(client, first_agent) == 1 and _runs(client, second_agent) == 0


def test_etapa_depois_do_paralelo_ve_o_gasto_dos_ramos(client: TestClient) -> None:
    branch = _agent(client, "ramo", "claude-haiku-4-5")
    last = _agent(client, "fim do paralelo", "claude-sonnet-4-6")
    parallel = {
        "type": "parallel",
        "name": "ao mesmo tempo",
        "branches": [_step("ramo 1", branch), _step("ramo 2", branch)],
    }
    workflow = _publish(
        client,
        "workflow",
        "fluxo com paralelo",
        {"workflow": {"steps": [parallel, _step("fim", last)]}},
    )
    _spend(branch, ALMOST_A_CENT, workflow_config_id=UUID(workflow))
    _budget(client, workflow, 0.01)
    _run(client, workflow, "oi")
    assert _workflow_run(workflow).block_detail["step"] == "fim"
    assert _runs(client, branch) == 2 and _runs(client, last) == 0


def test_retomada_confere_a_etapa_seguinte(client: TestClient) -> None:
    from app.workflow_budget import WORKFLOW_BUDGET_MESSAGE

    workflow, step_agent = _review_workflow(client, "retomada sem saldo", {"when": "after"})
    out = _run(client, workflow, "quero reembolso")
    assert out["status"] == "PAUSED"
    _spend(step_agent, 5, workflow_config_id=UUID(workflow))
    _budget(client, workflow, 1)
    done = _decide(client, workflow, out, confirmed=True)
    assert done["content"] == WORKFLOW_BUDGET_MESSAGE
    run = _workflow_run(workflow)
    assert run.status == "blocked" and run.block_detail["step"] == "resposta"


# --- pessoa ---


def test_retomada_pelo_revisor_conta_na_pessoa_da_integracao(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.usage import UsageEvent
    from app.spend_scope import person_key

    workflow, _ = _review_workflow(client, "retomada de cliente", {"when": "after"})
    integration = _integration(None)
    out = client.post(
        f"/workflows/{workflow}/runs",
        data={
            "message": "quero reembolso",
            "stream": "false",
            "user_id": f"integration:{integration}",
            "factory_input": json.dumps({"end_user": "ana-ficticia"}),
        },
    ).json()
    assert out["status"] == "PAUSED"

    def count() -> int:
        key = person_key("integration", integration, "ana-ficticia")
        with Session(get_engine()) as session:
            return (
                session.scalar(
                    select(func.count(UsageEvent.id)).where(UsageEvent.person_key == key)
                )
                or 0
            )

    before = count()
    assert before > 0
    _decide(client, workflow, out, confirmed=True)
    assert count() > before


def _integration(limit_usd: float | None) -> str:
    from app.db import get_engine
    from app.models.integration import Integration

    integration_id = uuid4()
    with Session(get_engine()) as session:
        session.add(
            Integration(
                id=integration_id,
                name="loja de exemplo",
                created_by="owner",
                person_monthly_usd=Decimal(str(limit_usd)) if limit_usd is not None else None,
            )
        )
        session.commit()
    return str(integration_id)


def _ask(client: TestClient, agent: str, integration: str, end_user: str | None) -> str:
    resp = client.post(
        f"/agents/{agent}/runs",
        data={
            "message": "oi",
            "stream": "false",
            "user_id": f"integration:{integration}",
            "factory_input": json.dumps({"end_user": end_user}),
        },
    )
    assert resp.status_code == 200, resp.text
    return str(resp.json()["content"])


def _person_total(integration: str, end_user: str | None) -> float:
    from app.db import get_engine
    from app.person_budget import month_spend
    from app.spend_scope import person_key

    with Session(get_engine()) as session:
        return month_spend(session, person_key("integration", integration, end_user))


def test_pessoa_no_teto_nao_barra_as_outras(client: TestClient) -> None:
    from app.person_budget import PERSON_BUDGET_MESSAGE
    from app.spend_scope import person_key

    agent = _agent(client, "teto por pessoa", "claude-haiku-4-5")
    integration = _integration(1)
    _spend(agent, 1, person_key=person_key("integration", integration, "ana-ficticia"))

    assert _ask(client, agent, integration, "ana-ficticia") == PERSON_BUDGET_MESSAGE
    assert not any(char.isdigit() for char in PERSON_BUDGET_MESSAGE)
    [run] = _items(client, agent)
    assert (run["status"], run["blocked_by"]) == ("blocked", "budget_exceeded")
    assert run["block_reason"] == "limite por pessoa"

    assert _ask(client, agent, integration, "bruno-ficticio") == "triagem concluída"
    assert _person_total(integration, "bruno-ficticio") > 0
    # o mesmo nome em outra integração é outra pessoa
    assert _ask(client, agent, _integration(1), "ana-ficticia") == "triagem concluída"


def test_sem_identificacao_divide_um_teto_so(client: TestClient) -> None:
    """Omitir o `end_user` não pode ser um jeito de escapar do teto."""
    from app.person_budget import PERSON_BUDGET_MESSAGE
    from app.spend_scope import person_key

    agent = _agent(client, "sem identificação", "claude-haiku-4-5")
    integration = _integration(0.01)
    _spend(agent, ALMOST_A_CENT, person_key=person_key("integration", integration, None))
    assert _ask(client, agent, integration, None) == "triagem concluída"
    assert _ask(client, agent, integration, None) == PERSON_BUDGET_MESSAGE


def test_sem_teto_so_mede_e_usuario_do_painel_nao_tem_chave(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.usage import UsageEvent

    agent = _agent(client, "sem teto por pessoa", "claude-haiku-4-5")
    integration = _integration(None)
    assert _ask(client, agent, integration, "ana-ficticia") == "triagem concluída"
    assert _person_total(integration, "ana-ficticia") > 0
    client.post(
        f"/agents/{agent}/runs", data={"message": "oi", "stream": "false", "user_id": "editor"}
    ).raise_for_status()
    with Session(get_engine()) as session:
        keyed = session.scalar(
            select(func.count(UsageEvent.person_key)).where(
                UsageEvent.agent_config_id == UUID(agent)
            )
        )
        total = session.scalar(
            select(func.count()).where(UsageEvent.agent_config_id == UUID(agent))
        )
    assert (keyed, total) == (1, 2)


def test_uso_lateral_entra_na_conta_da_pessoa(client: TestClient) -> None:
    from app.side_usage import Caller, record_side_cost
    from app.spend_scope import current_person, person_in

    agent = _agent(client, "uso lateral", "claude-haiku-4-5")
    integration = _integration(1)
    token = current_person.set(person_in("integration", integration, "ana-ficticia"))
    try:
        record_side_cost(Caller(UUID(agent), "x"), "cohere:rerank", 0.5, provider="cohere")
    finally:
        current_person.reset(token)
    assert _person_total(integration, "ana-ficticia") == 0.5


def test_exclusao_do_titular_mantem_o_teto_do_mes_e_esquece_os_anteriores(
    client: TestClient,
) -> None:
    from app.data_subjects import erase
    from app.db import get_engine
    from app.models.usage import UsageEvent
    from app.spend_scope import person_key

    agent = _agent(client, "titular com teto", "claude-haiku-4-5")
    integration = _integration(1)
    key = person_key("integration", integration, "ana-ficticia")
    _spend(agent, 1, person_key=key)
    _spend(agent, 1, person_key=key, period="202001")
    erase(f"integration:{integration}:ana-ficticia")
    assert _person_total(integration, "ana-ficticia") == 1
    with Session(get_engine()) as session:
        periods = session.scalars(select(UsageEvent.period).where(UsageEvent.person_key == key))
        assert "202001" not in periods.all()
