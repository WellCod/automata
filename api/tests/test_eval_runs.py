"""Execução da suíte com o runner do Agno, resultado por caso e runs fora das conversas."""

import asyncio
import os
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.agents.replay import ReplayModel
from app.evals.runner import TextScorer
from app.schemas.eval import TextCheck
from app.settings import get_settings
from tests.fake_models import CountingModel, FixedReplyModel

REPLY = "Prazo de troca: 30 dias corridos a partir do recebimento."


JUDGE = "gpt-4o-mini"
VERDICT = '{"passed": true, "reason": "Cita o prazo de 30 dias."}'


def _model(model_id: str, *_: Any, **__: Any) -> ReplayModel:
    # o juiz responde no schema binário do AgentAsJudgeEval
    if model_id == JUDGE:
        return FixedReplyModel(id=model_id, reply=VERDICT, tokens=7)
    # versão "piorada" para os testes de regressão: troca o modelo e perde o prazo
    if model_id == "claude-sonnet-4-6":
        return FixedReplyModel(id=model_id, reply="Não sei informar.", tokens=10)
    # responde quantas mensagens do usuário recebeu: mostra se o contexto chegou
    if model_id == "gpt-4o":
        return CountingModel(id=model_id)
    return FixedReplyModel(id=model_id, reply=REPLY, tokens=10)


async def test_scorer_de_texto() -> None:
    class Run:
        content = REPLY

    scorer = TextScorer(
        [TextCheck(kind="contains", value="30 DIAS"), TextCheck(kind="not_contains", value="prazo")]
    )
    score = await scorer.ascore(Run())
    assert (score.passed, score.value) == (False, 0.5)
    assert score.reason == "falhou: not_contains 'prazo'"
    assert [c["passed"] for c in (score.detail or {})["checks"]] == [True, False]


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        os.environ["DATABASE_URL"] = url
        os.environ.setdefault("JWT_PRIVATE_KEY", "x")
        os.environ.setdefault("JWT_PUBLIC_KEY", "x")
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        import app.agents.factory as factory
        import app.agents.models_map as models_map

        original = factory.resolve_model, models_map.resolve_model
        factory.resolve_model = _model  # type: ignore[assignment]
        models_map.resolve_model = _model  # type: ignore[assignment]
        from app.main import create_app

        with TestClient(
            create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)
        ) as c:
            yield c
        factory.resolve_model, models_map.resolve_model = original  # type: ignore[assignment]
        os.environ.pop("DATABASE_URL", None)
        get_settings.cache_clear()


def _agent(client: TestClient, name: str, publish: bool = True) -> str:
    body = {"name": name, "description": f"Use para {name}"}
    config_id = str(client.post("/api/v1/configs", json={**body, "kind": "agent"}).json()["id"])
    client.put(
        f"/api/v1/configs/{config_id}/draft",
        json={**body, "payload": {"model_id": "claude-haiku-4-5"}},
    ).raise_for_status()
    if publish:
        client.post(f"/api/v1/configs/{config_id}/publish").raise_for_status()
    return config_id


def _case(client: TestClient, config_id: str, name: str, checks: list[dict[str, Any]]) -> None:
    client.post(
        f"/api/v1/configs/{config_id}/eval-cases",
        json={"name": name, "input": "Qual o prazo para trocar?", "checks": checks},
    ).raise_for_status()


def _start(client: TestClient, config_id: str, **body: Any) -> Any:
    return client.post(f"/api/v1/configs/{config_id}/eval-runs", json=body)


def test_suite_roda_cada_caso_e_marca_os_runs(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # no modo demo o juiz não roda: o caso só com juiz fica não avaliado
    monkeypatch.setenv("DEMO_REPLAY", "true")
    agent = _agent(client, "atendimento")
    _case(client, agent, "prazo", [{"type": "text", "kind": "contains", "value": "30 dias"}])
    _case(client, agent, "sem prazo", [{"type": "text", "kind": "not_contains", "value": "prazo"}])
    _case(client, agent, "busca na base", [{"type": "tools", "tools": ["buscar_politicas"]}])
    _case(client, agent, "só juiz", [{"type": "judge", "criteria": "Cita o prazo de 30 dias"}])

    started = _start(client, agent)
    assert started.status_code == 202, started.text
    run_id = started.json()["id"]
    # TestClient roda a background task antes de devolver a resposta
    run = client.get(f"/api/v1/configs/{agent}/eval-runs/{run_id}").json()
    assert run["status"] == "completed", run
    assert (run["total"], run["passed"], run["failed"], run["not_evaluated"]) == (4, 1, 2, 1)
    assert run["version_status"] == "published"

    by_name = {r["case_name"]: r for r in run["results"]}
    assert by_name["prazo"]["status"] == "passed"
    assert by_name["prazo"]["output"] == REPLY
    assert by_name["prazo"]["checks"][0]["rules"] == [
        {"kind": "contains", "value": "30 dias", "passed": True}
    ]
    assert by_name["sem prazo"]["status"] == "failed"
    tools = by_name["busca na base"]
    assert tools["status"] == "failed"
    assert tools["checks"][0] == {
        "type": "tools",
        "passed": False,
        "expected": ["buscar_politicas"],
        "allow_additional": True,
    }
    judge = by_name["só juiz"]
    assert judge["status"] == "not_evaluated"
    assert judge["checks"][0]["passed"] is None
    assert judge["checks"][0]["reason"].startswith("modo demo")
    assert [r["case_name"] for r in run["results"]] == [
        "prazo",
        "sem prazo",
        "busca na base",
        "só juiz",
    ]

    # três casos rodaram o agente: os runs existem, mas ficam fora das conversas
    from app.db import get_engine
    from app.models.run import AgentRun
    from app.models.usage import UsageEvent

    with Session(get_engine()) as session:
        runs = session.scalars(select(AgentRun).where(AgentRun.eval_run_id == uuid.UUID(run_id)))
        assert sorted(r.user_id for r in runs) == ["panel"] * 3
        usage = session.scalars(
            select(UsageEvent).where(UsageEvent.eval_run_id == uuid.UUID(run_id))
        ).all()
        assert sum(u.total_tokens for u in usage) == 30
    assert client.get(f"/api/v1/configs/{agent}/runs").json()["total"] == 0
    assert client.get(f"/api/v1/configs/{agent}/metrics").json()["total_runs"] == 0
    assert client.get("/api/v1/metrics/summary").json()["total_runs"] == 0

    listed = client.get(f"/api/v1/configs/{agent}/eval-runs").json()
    assert [r["id"] for r in listed] == [run_id]


def test_rascunho_por_padrao_e_versao_de_outra_config(client: TestClient) -> None:
    agent = _agent(client, "so rascunho", publish=False)
    other = _agent(client, "outro")
    _case(client, agent, "prazo", [{"type": "text", "kind": "contains", "value": "30 dias"}])

    run = _start(client, agent).json()
    assert run["version_status"] == "draft"

    other_version = client.get(f"/api/v1/configs/{other}").json()["current_version"]["id"]
    resp = _start(client, agent, version_id=other_version)
    assert resp.status_code == 422 and "desta config" in resp.json()["detail"]


def test_reteste_individual_preserva_resultado_e_gate_da_suite(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.agents import factory

    agent = _agent(client, "reteste", publish=False)
    root = f"/api/v1/configs/{agent}"
    _case(client, agent, "aprova", [{"type": "text", "kind": "contains", "value": "30 dias"}])
    _case(client, agent, "reprova", [{"type": "text", "kind": "contains", "value": "45 dias"}])
    client.put(f"{root}/eval-settings", json={"require_passing_evals": True}).raise_for_status()
    original = _start(client, agent).raise_for_status().json()
    suite_url = f"{root}/eval-runs/{original['id']}"
    suite = client.get(suite_url).raise_for_status().json()
    passed, failed = suite["results"]
    assert passed["status"] == "passed" and failed["status"] == "failed"

    assert client.post(f"{suite_url}/cases/{passed['case_id']}/retry").status_code == 422
    assert client.post(f"{suite_url}/cases/{uuid.uuid4()}/retry").status_code == 422
    case_url = f"{root}/eval-cases/{failed['case_id']}"
    client.put(
        case_url,
        json={
            "name": "caso editado",
            "input": "Outra dúvida",
            "checks": [{"type": "text", "kind": "contains", "value": "60 dias"}],
        },
    ).raise_for_status()
    monkeypatch.setattr(
        factory,
        "resolve_model",
        lambda model_id, *_args, **_kwargs: FixedReplyModel(
            id=model_id, reply="São 45 dias.", tokens=10
        ),
    )
    retry_url = f"{suite_url}/cases/{failed['case_id']}/retry"
    retry = client.post(retry_url)
    assert retry.status_code == 202, retry.text
    queued = retry.json()
    assert queued["version_id"] == original["version_id"]
    assert queued["total"] == 1
    attempt = client.get(f"{root}/eval-runs/{queued['id']}").raise_for_status().json()
    assert attempt["status"] == "completed"
    assert [result["case_id"] for result in attempt["results"]] == [failed["case_id"]]
    assert attempt["results"][0]["case_name"] == "reprova"
    assert attempt["results"][0]["status"] == "passed"
    assert attempt["results"][0]["output"] == "São 45 dias."
    assert client.get(suite_url).json() == suite
    assert [run["id"] for run in client.get(f"{root}/eval-runs").json()] == [original["id"]]
    settings = client.get(f"{root}/eval-settings").raise_for_status().json()
    assert settings["draft_run"]["id"] == original["id"]
    assert settings["can_publish"] is False
    comparison = client.get(
        f"{root}/eval-runs/compare", params={"base": original["id"], "target": queued["id"]}
    )
    assert comparison.status_code == 404

    client.put(
        f"{root}/draft",
        json={
            "name": "reteste",
            "description": "Use para reteste",
            "payload": {"model_id": "claude-haiku-4-5"},
        },
    ).raise_for_status()
    assert client.post(retry_url).status_code == 409


def test_sem_casos_execucao_ativa_e_reinicio(client: TestClient) -> None:
    agent = _agent(client, "vazio")
    resp = _start(client, agent)
    assert resp.status_code == 422 and "sem casos" in resp.json()["detail"]

    _case(client, agent, "prazo", [{"type": "text", "kind": "contains", "value": "30 dias"}])
    from app.db import get_engine
    from app.evals.runner import fail_stale
    from app.models.eval import EvalRun

    version = client.get(f"/api/v1/configs/{agent}").json()["current_version"]["id"]
    with Session(get_engine()) as session:
        session.add(
            EvalRun(
                agent_config_id=uuid.UUID(agent),
                version_id=uuid.UUID(version),
                status="running",
                cases=[],
                started_by="alguem",
            )
        )
        session.commit()
    resp = _start(client, agent)
    assert resp.status_code == 409

    # Fase 44: a execução recente pode ser de outra réplica, e fica
    assert fail_stale() == 0
    later = datetime.now(UTC) + timedelta(minutes=16)
    assert fail_stale(later) >= 1
    stale = client.get(f"/api/v1/configs/{agent}/eval-runs").json()[0]
    assert stale["status"] == "failed" and "reinício" in stale["error"]
    assert _start(client, agent).status_code == 202


def test_workflow_sem_versao_nao_roda_suite(client: TestClient) -> None:
    body = {"name": "fluxo", "description": "Use para fluxo", "kind": "workflow"}
    wf = client.post("/api/v1/configs", json=body).json()["id"]
    started = _start(client, wf)
    assert started.status_code == 422


def test_juiz_obrigatorio_e_com_saida_estruturada(client: TestClient) -> None:
    agent = _agent(client, "precisa de juiz")
    _case(client, agent, "tom", [{"type": "judge", "criteria": "Responde com cordialidade"}])
    resp = _start(client, agent)
    assert resp.status_code == 422 and "juiz" in resp.json()["detail"]
    resp = _start(client, agent, judge_model="modelo-inexistente")
    assert resp.status_code == 422 and "não suportado" in resp.json()["detail"]


def test_juiz_avalia_e_consumo_da_execucao(client: TestClient) -> None:
    agent = _agent(client, "com juiz")
    criteria = "Cita o prazo de 30 dias"
    _case(client, agent, "só juiz", [{"type": "judge", "criteria": criteria}])
    _case(
        client,
        agent,
        "texto e juiz",
        [
            {"type": "text", "kind": "contains", "value": "30 dias"},
            {"type": "judge", "criteria": criteria, "mode": "binary"},
        ],
    )
    before = client.get("/api/v1/metrics/summary").json()

    run_id = _start(client, agent, judge_model=JUDGE).json()["id"]
    run = client.get(f"/api/v1/configs/{agent}/eval-runs/{run_id}").json()
    assert run["status"] == "completed", run
    assert (run["passed"], run["failed"], run["not_evaluated"]) == (2, 0, 0)
    assert run["judge_model"] == JUDGE
    judge = run["results"][0]["checks"][0]
    assert judge == {
        "type": "judge",
        "passed": True,
        "criteria": criteria,
        "mode": "binary",
        "score": None,
        "reason": "Cita o prazo de 30 dias.",
    }
    # dois casos de 10 tokens mais o juiz medido nos dois julgamentos
    assert run["total_tokens"] == 2 * 10 + 2 * 7

    after = client.get("/api/v1/metrics/summary").json()
    assert after["eval_tokens"] - before["eval_tokens"] == run["total_tokens"]
    assert after["total_tokens"] == before["total_tokens"]


def test_juiz_para_no_teto_da_instancia(client: TestClient) -> None:
    from sqlalchemy import delete, func, select
    from sqlalchemy.orm import Session

    from app import instance_budget
    from app.budget import current_period
    from app.db import get_engine
    from app.models.instance import InstanceBudget
    from app.models.usage import UsageEvent

    agent = _agent(client, "juiz e teto")
    _case(client, agent, "só juiz", [{"type": "judge", "criteria": "Cita o prazo"}])
    with Session(get_engine()) as session:
        spent = float(session.scalar(select(func.sum(UsageEvent.cost))) or 0)
        # faltam US$ 0,00004 para o teto: o run do agente (US$ 0,00005) ainda começa, e é o
        # consumo dele que alcança o teto antes do juiz
        session.add(
            UsageEvent(
                agent_config_id=uuid.UUID(agent),
                user_id="enchimento",
                model_id="claude-haiku-4-5",
                period=current_period(),
                cost=1 - spent - 0.00004,
            )
        )
        session.add(InstanceBudget(id=1, monthly_usd=1, hard_stop=True, updated_by="x"))
        session.commit()
    instance_budget.forget()
    try:
        run_id = _start(client, agent, judge_model=JUDGE).json()["id"]
        run = client.get(f"/api/v1/configs/{agent}/eval-runs/{run_id}").json()
    finally:
        with Session(get_engine()) as session:
            session.execute(delete(InstanceBudget))
            session.execute(delete(UsageEvent).where(UsageEvent.user_id == "enchimento"))
            session.commit()
        instance_budget.forget()
    [result] = run["results"]
    assert result["status"] == "error", run
    # só os 10 tokens do agente: ele rodou, e o juiz parou antes de chamar o modelo
    assert run["total_tokens"] == 10, run


def _draft(client: TestClient, config_id: str, model_id: str) -> None:
    body = {"name": "x", "description": "Use para x", "payload": {"model_id": model_id}}
    client.put(f"/api/v1/configs/{config_id}/draft", json=body).raise_for_status()


PRAZO = [{"type": "text", "kind": "contains", "value": "30 dias"}]


def test_publish_confere_as_versoes_da_previa(client: TestClient) -> None:
    agent = _agent(client, "prévia de publicação", publish=False)
    url = f"/api/v1/configs/{agent}"
    first_draft = client.get(url).json()["draft_version"]["id"]
    _draft(client, agent, "claude-haiku-4-5")
    new_draft = client.get(url).json()["draft_version"]["id"]

    stale = client.post(
        f"{url}/publish", json={"draft_version_id": first_draft, "current_version_id": None}
    )
    assert stale.status_code == 409
    assert client.get(url).json()["draft_version"]["id"] == new_draft

    published = client.post(
        f"{url}/publish", json={"draft_version_id": new_draft, "current_version_id": None}
    )
    assert published.status_code == 201
    active_id = published.json()["id"]
    _draft(client, agent, "claude-sonnet-4-6")
    next_draft = client.get(url).json()["draft_version"]["id"]
    stale_active = client.post(
        f"{url}/publish", json={"draft_version_id": next_draft, "current_version_id": None}
    )
    assert stale_active.status_code == 409
    assert client.get(url).json()["current_version"]["id"] == active_id


def test_gate_exige_suite_verde_no_rascunho_atual(client: TestClient) -> None:
    agent = _agent(client, "com gate")
    _case(client, agent, "prazo", PRAZO)
    settings = f"/api/v1/configs/{agent}/eval-settings"
    assert client.get(settings).json()["can_publish"] is True  # gate desligado

    on = client.put(settings, json={"require_passing_evals": True}).json()
    assert on["require_passing_evals"] is True
    assert on["can_publish"] is False and on["reason"] == "não há rascunho para publicar"

    _draft(client, agent, "claude-haiku-4-5")
    status = client.get(settings).json()
    assert status["can_publish"] is False and "não rodou" in status["reason"]
    resp = client.post(f"/api/v1/configs/{agent}/publish")
    assert resp.status_code == 409 and "suíte verde" in resp.json()["detail"]

    run = _start(client, agent).json()
    assert run["version_id"] == status["draft_version_id"]
    status = client.get(settings).json()
    assert status["can_publish"] is True and status["draft_run"]["id"] == run["id"]
    assert client.post(f"/api/v1/configs/{agent}/publish").status_code == 201

    # rascunho novo invalida o resultado; versão que reprova também não publica
    _draft(client, agent, "claude-sonnet-4-6")
    assert client.post(f"/api/v1/configs/{agent}/publish").status_code == 409
    _start(client, agent)
    status = client.get(settings).json()
    assert status["can_publish"] is False and "1 de 1 casos" in status["reason"]
    assert client.post(f"/api/v1/configs/{agent}/publish").status_code == 409

    # rollback não passa pelo gate
    versions = client.get(f"/api/v1/configs/{agent}/versions").json()
    first = next(v for v in versions if v["version_number"] == 2)
    resp = client.post(f"/api/v1/configs/{agent}/rollback", json={"version_id": first["id"]})
    assert resp.status_code == 200, resp.text


def test_gate_nao_aceita_suite_verde_de_antes_de_os_casos_mudarem(client: TestClient) -> None:
    agent = _agent(client, "casos mudaram")
    _case(client, agent, "prazo", PRAZO)
    settings = f"/api/v1/configs/{agent}/eval-settings"
    client.put(settings, json={"require_passing_evals": True}).raise_for_status()
    _draft(client, agent, "claude-haiku-4-5")
    _start(client, agent).raise_for_status()
    assert client.get(settings).json()["can_publish"] is True

    # o caso novo reprovaria, mas não estava na execução verde
    _case(client, agent, "novo", [{"type": "text", "kind": "contains", "value": "ausente"}])
    status = client.get(settings).json()
    assert status["can_publish"] is False and "mudaram" in status["reason"]
    assert client.post(f"/api/v1/configs/{agent}/publish").status_code == 409


def test_suite_dada_como_interrompida_nao_volta_a_concluida(client: TestClient) -> None:
    from app.db import get_engine
    from app.evals import runner
    from app.models.eval import EvalRun

    agent = _agent(client, "interrompida")
    _case(client, agent, "prazo", PRAZO)
    run_id = uuid.UUID(_start(client, agent).json()["id"])
    runner._set(run_id, status="failed", error=runner.SUITE_INTERRUPTED_MESSAGE)
    # a réplica lenta termina depois que o poller já deu a execução como interrompida
    runner._finish(run_id, status="completed", passed=1)
    with Session(get_engine()) as session:
        run = session.get(EvalRun, run_id)
        assert run is not None and run.status == "failed"
    # nem quando ela ainda ia começar: outra execução já pode estar na vez dela
    asyncio.run(runner.execute(run_id))
    with Session(get_engine()) as session:
        run = session.get(EvalRun, run_id)
        assert run is not None and run.status == "failed"
        assert run.error == runner.SUITE_INTERRUPTED_MESSAGE


def test_comparacao_aponta_regressao(client: TestClient) -> None:
    agent = _agent(client, "comparado")
    _case(client, agent, "prazo", PRAZO)
    _case(client, agent, "cordial", [{"type": "text", "kind": "not_contains", "value": "grosso"}])
    current = client.get(f"/api/v1/configs/{agent}").json()["current_version"]["id"]
    base = _start(client, agent, version_id=current).json()["id"]
    _draft(client, agent, "claude-sonnet-4-6")
    target = _start(client, agent).json()["id"]

    resp = client.get(
        f"/api/v1/configs/{agent}/eval-runs/compare", params={"base": base, "target": target}
    )
    assert resp.status_code == 200, resp.text
    comparison = resp.json()
    assert (comparison["regressions"], comparison["fixes"]) == (1, 0)
    assert {c["case_name"]: c["change"] for c in comparison["cases"]} == {
        "prazo": "regression",
        "cordial": "same",
    }
    assert comparison["base"]["version_status"] == "published"
    assert comparison["target"]["version_status"] == "draft"

    other = _agent(client, "outra")
    resp = client.get(
        f"/api/v1/configs/{other}/eval-runs/compare", params={"base": base, "target": target}
    )
    assert resp.status_code == 404


def test_alvo_por_apelido_origem_e_verdict(client: TestClient) -> None:
    agent = _agent(client, "alvo por apelido")
    _case(client, agent, "prazo", [{"type": "text", "kind": "contains", "value": "30 dias"}])
    # rascunho com o modelo "piorado": a vigente passa, o rascunho não
    client.put(
        f"/api/v1/configs/{agent}/draft",
        json={
            "name": "alvo por apelido",
            "description": "Use para alvo por apelido",
            "payload": {"model_id": "claude-sonnet-4-6"},
        },
    ).raise_for_status()
    config = client.get(f"/api/v1/configs/{agent}").json()

    started = _start(client, agent, target="current")
    assert started.status_code == 202, started.text
    # a resposta sai antes da execução: ainda pendente
    assert (started.json()["trigger"], started.json()["target"]) == ("manual", "current")
    assert started.json()["verdict"] == "pending"
    current = client.get(f"/api/v1/configs/{agent}/eval-runs/{started.json()['id']}").json()
    assert current["version_id"] == config["current_version"]["id"]
    assert current["verdict"] == "passed"

    draft = _start(client, agent, target="draft").json()
    draft = client.get(f"/api/v1/configs/{agent}/eval-runs/{draft['id']}").json()
    assert draft["version_id"] == config["draft_version"]["id"]
    assert (draft["status"], draft["verdict"]) == ("completed", "failed")


def test_alvo_invalido_e_recusado(client: TestClient) -> None:
    agent = _agent(client, "sem rascunho")
    _case(client, agent, "prazo", [{"type": "text", "kind": "contains", "value": "30 dias"}])
    config = client.get(f"/api/v1/configs/{agent}").json()

    both = _start(client, agent, target="current", version_id=config["current_version"]["id"])
    assert both.status_code == 422
    # publicado sem rascunho aberto
    no_draft = _start(client, agent, target="draft")
    assert no_draft.status_code == 422
    assert no_draft.json()["detail"] == "Config sem rascunho para testar"

    unpublished = _agent(client, "nunca publicado", publish=False)
    _case(client, unpublished, "prazo", [{"type": "text", "kind": "contains", "value": "30"}])
    resp = _start(client, unpublished, target="current")
    assert resp.json()["detail"] == "Config sem versão publicada para testar"


def test_caso_com_contexto_roda_os_turnos_anteriores_na_mesma_sessao(client: TestClient) -> None:
    body = {"name": "com contexto", "description": "Use para com contexto"}
    agent = str(client.post("/api/v1/configs", json={**body, "kind": "agent"}).json()["id"])
    client.put(
        f"/api/v1/configs/{agent}/draft", json={**body, "payload": {"model_id": "gpt-4o"}}
    ).raise_for_status()
    client.post(f"/api/v1/configs/{agent}/publish").raise_for_status()

    saved = client.post(
        f"/api/v1/configs/{agent}/eval-cases",
        json={
            "name": "lembra do pedido",
            "context": ["oi", "meu pedido é o 123"],
            "input": "qual era o pedido?",
            "checks": [{"type": "text", "kind": "contains", "value": "mensagens: 3"}],
        },
    )
    assert saved.status_code == 201, saved.text
    assert saved.json()["context"] == ["oi", "meu pedido é o 123"]
    _case(
        client,
        agent,
        "sem contexto",
        [{"type": "text", "kind": "contains", "value": "mensagens: 1"}],
    )
    too_long = client.post(
        f"/api/v1/configs/{agent}/eval-cases",
        json={
            "name": "contexto demais",
            "context": ["x"] * 6,
            "input": "y",
            "checks": [{"type": "text", "kind": "not_empty"}],
        },
    )
    assert too_long.status_code == 422

    run = _start(client, agent).json()
    run = client.get(f"/api/v1/configs/{agent}/eval-runs/{run['id']}").json()
    assert (run["status"], run["passed"], run["total"]) == ("completed", 2, 2), run
    by_name = {r["case_name"]: r for r in run["results"]}
    assert by_name["lembra do pedido"]["output"] == "mensagens: 3"
    # os turnos de contexto também são runs de teste: ficam fora das conversas
    assert client.get(f"/api/v1/configs/{agent}/runs").json()["total"] == 0


def test_caso_a_partir_de_conversa_real(client: TestClient) -> None:
    agent = _agent(client, "conversa real")

    def say(message: str) -> str:
        resp = client.post(
            f"/agents/{agent}/runs",
            data={"message": message, "stream": "false", "session_id": "conversa-1"},
        )
        assert resp.status_code == 200, resp.text
        return str(resp.json()["run_id"])

    say("oi, preciso trocar um produto")
    run_id = say("meu CPF é 529.982.247-25")

    resp = client.get(f"/api/v1/configs/{agent}/eval-cases/suggestion", params={"run_id": run_id})
    assert resp.status_code == 200, resp.text
    found = resp.json()
    assert found["input"] == "meu CPF é [CPF removido]"
    assert found["context"] == ["oi, preciso trocar um produto"]
    assert found["source_run_id"] == run_id
    assert REPLY in found["judge_criteria"]

    saved = client.post(
        f"/api/v1/configs/{agent}/eval-cases",
        json={k: found[k] for k in ("name", "input", "context", "checks", "source_run_id")},
    )
    assert saved.status_code == 201, saved.text
    assert saved.json()["source_run_id"] == run_id

    missing = client.get(
        f"/api/v1/configs/{agent}/eval-cases/suggestion", params={"run_id": "nao-existe"}
    )
    assert missing.status_code == 404
    # run da própria suíte não vira caso
    started = _start(client, agent).json()
    result = client.get(f"/api/v1/configs/{agent}/eval-runs/{started['id']}").json()["results"][0]
    from sqlalchemy import create_engine, text

    with create_engine(os.environ["DATABASE_URL"]).connect() as conn:
        eval_run_id = conn.execute(
            text(
                "SELECT run_id FROM agent_run "
                "WHERE eval_run_id IS NOT NULL AND session_id = :s LIMIT 1"
            ),
            {"s": result["session_id"]},
        ).scalar_one()
    from_eval = client.get(
        f"/api/v1/configs/{agent}/eval-cases/suggestion", params={"run_id": eval_run_id}
    )
    assert from_eval.status_code == 422


def test_caso_que_espera_bloqueio(client: TestClient) -> None:
    body = {"name": "com guardrail", "description": "Use para com guardrail"}
    agent = str(client.post("/api/v1/configs", json={**body, "kind": "agent"}).json()["id"])
    guardrails = {"blocked_topics": ["frete"], "blocked_message": "Não falo disso por aqui."}
    client.put(
        f"/api/v1/configs/{agent}/draft",
        json={**body, "payload": {"model_id": "claude-haiku-4-5", "guardrails": guardrails}},
    ).raise_for_status()

    def case(name: str, text: str, checks: list[dict[str, Any]]) -> int:
        return client.post(
            f"/api/v1/configs/{agent}/eval-cases",
            json={"name": name, "input": text, "checks": checks},
        ).status_code

    assert (
        case("barra frete", "Quanto custa o frete?", [{"type": "blocked", "rule": "off_topic"}])
        == 201
    )
    assert case("barra qualquer", "E o frete?", [{"type": "blocked"}]) == 201
    assert (
        case("regra errada", "O frete é grátis?", [{"type": "blocked", "rule": "pii_detected"}])
        == 201
    )
    assert case("responde", "Qual o prazo?", [{"type": "blocked"}]) == 201
    # run barrado não tem resposta para checar junto
    mixed = [{"type": "blocked"}, {"type": "text", "kind": "not_empty"}]
    assert case("misturado", "Qual o prazo?", mixed) == 422
    assert case("regra inventada", "x", [{"type": "blocked", "rule": "budget_exceeded"}]) == 422

    run_id = _start(client, agent).json()["id"]
    run = client.get(f"/api/v1/configs/{agent}/eval-runs/{run_id}").json()
    assert run["status"] == "completed", run
    by_name = {r["case_name"]: r for r in run["results"]}
    assert by_name["barra frete"]["status"] == "passed"
    assert by_name["barra frete"]["checks"] == [
        {"type": "blocked", "passed": True, "rule": "off_topic", "blocked_by": "off_topic"}
    ]
    assert by_name["barra qualquer"]["status"] == "passed"
    assert by_name["regra errada"]["status"] == "failed"
    assert by_name["regra errada"]["checks"][0]["blocked_by"] == "off_topic"
    answered = by_name["responde"]
    assert answered["status"] == "failed"
    assert answered["checks"][0] == {
        "type": "blocked",
        "passed": False,
        "rule": None,
        "blocked_by": None,
    }
    assert answered["output"] == REPLY
    assert (run["passed"], run["failed"]) == (2, 2)


def _workflow_draft(client: TestClient, wf: str, name: str, agents: list[str], value: str) -> None:
    triagem, revisao = agents
    steps = [
        {"type": "step", "name": "triagem", "agent_id": triagem},
        {
            "type": "condition",
            "name": "se reembolso",
            "rule": {"kind": "contains", "source": "input", "value": value},
            "steps": [{"type": "step", "name": "revisao", "agent_id": revisao}],
        },
    ]
    body = {"name": name, "description": f"Use para {name}"}
    client.put(
        f"/api/v1/configs/{wf}/draft", json={**body, "payload": {"workflow": {"steps": steps}}}
    ).raise_for_status()


def _workflow(client: TestClient, name: str, value: str) -> tuple[str, list[str]]:
    agents = [_agent(client, f"{name} triagem"), _agent(client, f"{name} revisão")]
    body = {"name": name, "description": f"Use para {name}", "kind": "workflow"}
    wf = str(client.post("/api/v1/configs", json=body).json()["id"])
    _workflow_draft(client, wf, name, agents, value)
    return wf, agents


def test_suite_de_workflow_confere_o_caminho_e_a_saida(client: TestClient) -> None:
    wf, _ = _workflow(client, "devolução", "reembolso")
    client.post(f"/api/v1/configs/{wf}/publish").raise_for_status()

    def case(name: str, text: str, checks: list[dict[str, Any]], **extra: Any) -> Any:
        return client.post(
            f"/api/v1/configs/{wf}/eval-cases",
            json={"name": name, "input": text, "checks": checks, **extra},
        )

    revisa = [
        {"type": "steps", "steps": ["triagem", "revisao"], "exclusive": True},
        {"type": "text", "kind": "contains", "value": "30 dias"},
    ]
    assert case("reembolso revisa", "Quero reembolso", revisa).status_code == 201
    so_triagem = [{"type": "steps", "steps": ["triagem"], "exclusive": True}]
    assert case("sem reembolso", "Qual o prazo?", so_triagem).status_code == 201
    errado = [{"type": "steps", "steps": ["revisao"]}]
    assert case("caminho errado", "Oi", errado).status_code == 201
    # tools e bloqueio são de cada etapa; workflow não tem conversa
    assert case("tools", "Oi", [{"type": "tools", "tools": ["x"]}]).status_code == 422
    assert case("bloqueio", "Oi", [{"type": "blocked"}]).status_code == 422
    with_context = case("contexto", "Oi", so_triagem, context=["antes"])
    assert with_context.status_code == 422 and "turnos anteriores" in with_context.json()["detail"]

    run_id = _start(client, wf).json()["id"]
    run = client.get(f"/api/v1/configs/{wf}/eval-runs/{run_id}").json()
    assert run["status"] == "completed", run
    by_name = {r["case_name"]: r for r in run["results"]}
    assert by_name["reembolso revisa"]["status"] == "passed", by_name["reembolso revisa"]
    assert by_name["reembolso revisa"]["output"] == REPLY
    [steps] = [c for c in by_name["reembolso revisa"]["checks"] if c["type"] == "steps"]
    assert steps["ran"] == ["triagem", "revisao"] and steps["passed"] is True
    assert by_name["sem reembolso"]["status"] == "passed"
    wrong = by_name["caminho errado"]
    assert wrong["status"] == "failed"
    assert wrong["checks"][0]["missing"] == ["revisao"]
    # os runs do workflow e das etapas ficam fora das conversas
    assert client.get(f"/api/v1/configs/{wf}/runs").json()["total"] == 0


def test_gate_barra_workflow_com_suite_vermelha(client: TestClient) -> None:
    wf, agents = _workflow(client, "troca", "reembolso")
    client.post(f"/api/v1/configs/{wf}/publish").raise_for_status()
    client.post(
        f"/api/v1/configs/{wf}/eval-cases",
        json={
            "name": "reembolso revisa",
            "input": "Quero reembolso",
            "checks": [{"type": "steps", "steps": ["revisao"]}],
        },
    ).raise_for_status()
    settings = f"/api/v1/configs/{wf}/eval-settings"
    client.put(settings, json={"require_passing_evals": True}).raise_for_status()

    # rascunho que muda a regra da condição: a revisão deixa de rodar
    _workflow_draft(client, wf, "troca", agents, "estorno")
    run = _start(client, wf).json()
    assert client.get(f"/api/v1/configs/{wf}/eval-runs/{run['id']}").json()["failed"] == 1
    resp = client.post(f"/api/v1/configs/{wf}/publish")
    assert resp.status_code == 409 and "suíte verde" in resp.json()["detail"]


def test_checagem_numa_etapa_e_turnos_anteriores_com_historico(client: TestClient) -> None:
    """ADR-0038: a regra olha a saída da etapa; contexto só com o histórico ligado."""
    wf, agents = _workflow(client, "historico", "reembolso")
    case_url = f"/api/v1/configs/{wf}/eval-cases"

    def case(name: str, checks: list[dict[str, Any]], **extra: Any) -> Any:
        return client.post(
            case_url, json={"name": name, "input": "Quero reembolso", "checks": checks, **extra}
        )

    na_triagem = [{"type": "text", "kind": "contains", "value": "30 dias", "step": "triagem"}]
    assert case("etapa", na_triagem).status_code == 201
    nao_rodou = [{"type": "text", "kind": "contains", "value": "x", "step": "revisao"}]
    assert case("revisao sem reembolso", nao_rodou, input="Oi").status_code == 201
    inexistente = [{"type": "text", "kind": "contains", "value": "x", "step": "fantasma"}]
    assert "fantasma" in case("fantasma", inexistente).json()["detail"]
    assert case("contexto", na_triagem, context=["oi"]).status_code == 422

    # com o histórico ligado, o caso aceita turnos anteriores e roda no workflow
    steps = [
        {"type": "step", "name": "triagem", "agent_id": agents[0]},
        {"type": "step", "name": "revisao", "agent_id": agents[1]},
    ]
    body = {"name": "historico", "description": "Use para historico"}
    client.put(
        f"/api/v1/configs/{wf}/draft",
        json={**body, "payload": {"workflow": {"steps": steps, "history_runs": 2}}},
    ).raise_for_status()
    assert case("contexto", na_triagem, context=["oi", "meu pedido é 42"]).status_code == 201
    client.post(f"/api/v1/configs/{wf}/publish").raise_for_status()

    run_id = _start(client, wf).json()["id"]
    run = client.get(f"/api/v1/configs/{wf}/eval-runs/{run_id}").json()
    assert run["status"] == "completed", run
    by_name = {r["case_name"]: r for r in run["results"]}
    assert by_name["etapa"]["status"] == "passed", by_name["etapa"]
    assert by_name["contexto"]["status"] == "passed", by_name["contexto"]
    failed = by_name["revisao sem reembolso"]
    # a revisão rodou no workflow sem condição, mas a regra pede "x"
    assert failed["status"] == "failed"
    assert failed["checks"][0]["rules"][0]["step"] == "revisao"


def test_sugestoes_em_lote_pulam_o_que_ja_virou_caso(client: TestClient) -> None:
    """ADR-0038: conversas recentes viram sugestões; a que já é caso fica de fora."""
    agent = _agent(client, "lote de casos")

    def say(message: str, session: str) -> str:
        resp = client.post(
            f"/agents/{agent}/runs",
            data={"message": message, "stream": "false", "session_id": session},
        )
        assert resp.status_code == 200, resp.text
        return str(resp.json()["run_id"])

    first = say("quero trocar o tênis", "s1")
    second = say("meu e-mail é ana@exemplo.com", "s2")
    third = say("qual o prazo de entrega?", "s3")
    url = f"/api/v1/configs/{agent}/eval-cases/suggestions"

    found = client.get(url, params={"limit": 5}).json()
    assert [s["source_run_id"] for s in found] == [third, second, first]
    assert found[1]["input"] == "meu e-mail é [e-mail removido]"

    client.post(
        f"/api/v1/configs/{agent}/eval-cases",
        json={k: found[0][k] for k in ("name", "input", "context", "checks", "source_run_id")},
    ).raise_for_status()
    again = client.get(url, params={"limit": 2}).json()
    assert [s["source_run_id"] for s in again] == [second, first]
    assert client.get(url, params={"limit": 21}).status_code == 422
