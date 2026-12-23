"""Avaliação das respostas pelo painel e por token de integração (ADR-0054)."""

import json
import os
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.test_integrations import _bearer, _keys

MODEL = "claude-haiku-4-5"


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    private_key, public_key = _keys()
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        patch = pytest.MonkeyPatch()
        patch.setenv("DATABASE_URL", pg.get_connection_url().replace("psycopg2", "psycopg"))
        patch.setenv("JWT_PRIVATE_KEY", private_key)
        patch.setenv("JWT_PUBLIC_KEY", public_key)
        patch.setenv("DEMO_REPLAY", "true")
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        import app.agents.factory as factory
        from app.agents.replay import ReplayModel
        from app.main import create_app

        patch.setattr(factory, "resolve_model", lambda *a, **k: ReplayModel(id=MODEL))
        app = create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=False)
        with TestClient(app) as test_client:
            yield test_client
        patch.undo()
        get_settings.cache_clear()
        os.environ.pop("DATABASE_URL", None)


def _panel(user: str, role: str = "editor") -> dict[str, str]:
    from app.auth import issue_token
    from app.models.user import UserRole
    from app.schemas.user import ROLE_SCOPES

    return _bearer(issue_token(user, ROLE_SCOPES[UserRole(role)]))


OWNER = "dona"


def _owner() -> dict[str, str]:
    return _panel(OWNER, "owner")


def _agent(client: TestClient, guardrails: dict[str, Any] | None = None) -> str:
    name = f"agente {uuid4().hex[:8]}"
    body = {"name": name, "description": "Use para testes"}
    agent = str(client.post("/api/v1/configs", json=body, headers=_owner()).json()["id"])
    payload: dict[str, Any] = {"model_id": MODEL}
    if guardrails:
        payload["guardrails"] = guardrails
    client.put(
        f"/api/v1/configs/{agent}/draft", json={**body, "payload": payload}, headers=_owner()
    ).raise_for_status()
    client.post(f"/api/v1/configs/{agent}/publish", headers=_owner()).raise_for_status()
    return agent


def _integration(client: TestClient, agent: str) -> tuple[dict[str, str], str]:
    issued = client.post(
        "/api/v1/integrations",
        json={"name": f"site {uuid4().hex[:6]}", "agent_ids": [agent]},
        headers=_owner(),
    ).json()
    return _bearer(issued["token"]), f"integration:{issued['id']}"


def _run(
    client: TestClient, agent: str, headers: dict[str, str], end_user: str | None = None
) -> str:
    data = {"message": "Qual o prazo?", "stream": "false"}
    if end_user:
        data["factory_input"] = json.dumps({"end_user": end_user})
    response = client.post(f"/agents/{agent}/runs", data=data, headers=headers)
    assert response.status_code == 200, response.text
    return str(response.json()["run_id"])


def _rate(client: TestClient, run: str, headers: dict[str, str], **body: Any) -> Any:
    return client.post(
        f"/api/v1/runs/{run}/feedback", json={"rating": "good", **body}, headers=headers
    )


def _stored(run: str) -> list[Any]:
    from app.db import get_engine
    from app.models.feedback import RunFeedback

    with Session(get_engine(), expire_on_commit=False) as session:
        return list(session.scalars(select(RunFeedback).where(RunFeedback.run_id == run)))


def _listed(client: TestClient, agent: str, headers: dict[str, str], **params: Any) -> Any:
    response = client.get(f"/api/v1/configs/{agent}/runs", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_nova_avaliacao_troca_a_anterior_e_pode_ser_desfeita(client: TestClient) -> None:
    agent, ana = _agent(client), _panel("ana")
    run = _run(client, agent, ana)
    assert _rate(client, run, ana).status_code == 200
    changed = _rate(client, run, ana, rating="bad", reason="incorrect", comment="Prazo errado")
    assert changed.status_code == 200, changed.text
    [saved] = _stored(run)
    assert (saved.rating, saved.reason, saved.own, saved.source) == (
        "bad",
        "incorrect",
        True,
        "panel",
    )
    [item] = _listed(client, agent, ana, feedback="bad")["items"]
    assert item["feedback"][0]["comment"] == "Prazo errado"
    assert item["feedback"][0]["mine"] is True and item["can_rate"] is True
    assert _listed(client, agent, ana, feedback="good")["items"] == []

    # quem não vê a conversa sabe da nota, não do comentário
    [seen_by_other] = _listed(client, agent, _panel("bia"))["items"]
    assert seen_by_other["feedback"][0]["rating"] == "bad"
    assert seen_by_other["feedback"][0]["comment"] is None
    assert seen_by_other["can_rate"] is False

    assert client.delete(f"/api/v1/runs/{run}/feedback", headers=ana).status_code == 204
    assert _stored(run) == []


def test_avaliacoes_simultaneas_da_mesma_pessoa_viram_uma(client: TestClient) -> None:
    agent, ana = _agent(client), _panel("ana")
    run = _run(client, agent, ana)
    ratings = ["good", "bad"] * 4
    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(lambda r: _rate(client, run, ana, rating=r).status_code, ratings))
    assert codes == [200] * 8
    assert len(_stored(run)) == 1


def test_owner_avalia_sem_contar_como_a_pessoa_da_conversa(client: TestClient) -> None:
    agent = _agent(client)
    run = _run(client, agent, _panel("ana"))
    assert _rate(client, run, _owner(), rating="bad").status_code == 200
    assert _rate(client, run, _panel("ana")).status_code == 200
    assert {(row.rated_by, row.own) for row in _stored(run)} == {(OWNER, False), ("ana", True)}


def test_run_de_outra_pessoa_responde_como_inexistente(client: TestClient) -> None:
    agent = _agent(client)
    run = _run(client, agent, _panel("ana"))
    other = _rate(client, run, _panel("bia"))
    missing = _rate(client, str(uuid4()), _panel("bia"))
    assert other.status_code == missing.status_code == 404
    assert other.json() == missing.json()
    # viewer não roda agente nenhum e não tem o que avaliar
    assert _rate(client, run, _panel("vera", "viewer")).status_code == 403


def test_token_avalia_so_o_que_ele_disparou_e_para_aquela_pessoa(client: TestClient) -> None:
    agent = _agent(client)
    site, site_id = _integration(client, agent)
    other_site, _ = _integration(client, agent)
    run = _run(client, agent, site, end_user="cliente-1")
    header = "X-Automata-End-User"
    missing = _rate(client, str(uuid4()), site).json()
    for headers in (
        site,
        {**site, header: "cliente-2"},
        {**other_site, header: "cliente-1"},
        _panel("ana"),
    ):
        refused = _rate(client, run, headers)
        assert (refused.status_code, refused.json()) == (404, missing)
    assert _rate(client, run, {**site, header: "nao pode"}).status_code == 422
    assert _rate(client, run, {**site, header: "cliente-1"}).status_code == 200
    [saved] = _stored(run)
    assert (saved.rated_by, saved.source, saved.own) == (
        f"{site_id}:cliente-1",
        "integration",
        True,
    )

    # sem end_user na conversa, o cabeçalho inventado também não serve
    plain = _run(client, agent, site)
    assert _rate(client, plain, {**site, header: "cliente-1"}).status_code == 404
    assert _rate(client, plain, site).status_code == 200


def test_run_de_teste_e_etapa_interna_nao_recebem_avaliacao(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.config import AgentConfig
    from app.models.eval import EvalRun
    from app.models.run import AgentRun

    agent, ana = _agent(client), _panel("ana")
    test_run, step = _run(client, agent, ana), _run(client, agent, ana)
    with Session(get_engine()) as session:
        config = session.get_one(AgentConfig, UUID(agent))
        assert config.current_version_id is not None
        suite = EvalRun(
            agent_config_id=config.id,
            version_id=config.current_version_id,
            status="completed",
            cases=[],
            started_by="ana",
        )
        session.add(suite)
        session.flush()
        rows = {
            row.run_id: row
            for row in session.scalars(
                select(AgentRun).where(AgentRun.run_id.in_([test_run, step]))
            )
        }
        rows[test_run].eval_run_id = suite.id
        rows[step].parent_run_id = "run-do-workflow"
        session.commit()
    assert _rate(client, test_run, ana).status_code == 404
    assert _rate(client, step, ana).status_code == 404


def test_run_pausado_ainda_nao_tem_resposta_para_avaliar(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.run import AgentRun

    agent, ana = _agent(client), _panel("ana")
    run = _run(client, agent, ana)
    with Session(get_engine()) as session:
        session.scalars(select(AgentRun).where(AgentRun.run_id == run)).one().status = "paused"
        session.commit()
    assert _rate(client, run, ana).status_code == 409


def test_comentario_e_gravado_com_a_mascara_do_agente(client: TestClient) -> None:
    pattern = {"label": "matrícula", "prefix": "MAT-", "min_digits": 4, "max_digits": 4}
    agent, ana = _agent(client, {"pii": {"mode": "mask", "custom": [pattern]}}), _panel("ana")
    run = _run(client, agent, ana)
    text = "Meu CPF é 123.456.789-09 e a matrícula MAT-4321"
    assert _rate(client, run, ana, rating="bad", comment=text).status_code == 200
    [saved] = _stored(run)
    assert "123.456" not in saved.comment and "MAT-4321" not in saved.comment
    assert saved.comment.startswith("Meu CPF é")
    assert _rate(client, run, ana, comment="x" * 501).status_code == 422
    assert _rate(client, run, ana, rating="ótima").status_code == 422
    assert _rate(client, run, ana, rating="good", reason="incorrect").status_code == 422


def test_exportacao_e_exclusao_do_titular_alcancam_a_avaliacao(client: TestClient) -> None:
    from app.data_subjects import build_export, erase, inventory, subject_hash
    from app.db import get_engine
    from app.models.data_subject import DataSubjectRequest, DataSubjectRequestItem

    agent, titular = _agent(client), f"titular-{uuid4().hex[:6]}"
    run = _run(client, agent, _panel(titular))
    _rate(client, run, _panel(titular), rating="bad", comment="Não resolveu").raise_for_status()
    _rate(client, run, _owner(), rating="bad", comment="Revisar a base").raise_for_status()

    assert inventory(titular)["run_feedback"] == 2
    exported = build_export(titular)["run_feedback"]
    assert {(row["comment"], row["mine"]) for row in exported} == {
        ("Não resolveu", True),
        ("Revisar a base", False),
    }
    # o id de quem mais avaliou é de outra pessoa
    assert OWNER not in json.dumps(exported)

    with Session(get_engine()) as session:
        pending = DataSubjectRequest(
            kind="erase",
            items=[DataSubjectRequestItem(subject_hash=subject_hash(titular))],
            status="pending",
            requested_by=OWNER,
            source="panel",
        )
        session.add(pending)
        session.commit()
        assert _rate(client, run, _panel(titular)).status_code == 409
        session.delete(pending)
        session.commit()

    assert erase(titular)["run_feedback"] == 2
    rows = _stored(run)
    # as notas seguem contando, sem a pessoa e sem o texto
    assert [row.rating for row in rows] == ["bad", "bad"]
    assert all(row.comment is None for row in rows)
    assert {row.rated_by for row in rows} == {None, OWNER}
    # a conversa não existe mais: não há o que avaliar
    assert _rate(client, run, _owner()).status_code == 404


def test_exclusao_do_usuario_final_e_da_integracao_inteira(client: TestClient) -> None:
    from app.data_subjects import erase

    agent = _agent(client)
    site, site_id = _integration(client, agent)
    runs = {name: _run(client, agent, site, end_user=name) for name in ("um", "dois")}
    for name, run in runs.items():
        _rate(
            client, run, {**site, "X-Automata-End-User": name}, rating="bad", comment="ruim"
        ).raise_for_status()
    erase(f"{site_id}:um")
    assert (_stored(runs["um"])[0].rated_by, _stored(runs["um"])[0].comment) == (None, None)
    assert _stored(runs["dois"])[0].comment == "ruim"
    erase(site_id)
    assert (_stored(runs["dois"])[0].rated_by, _stored(runs["dois"])[0].comment) == (None, None)


def test_retencao_tira_pessoa_e_comentario_antigos(client: TestClient) -> None:
    from sqlalchemy import update

    from app.db import get_engine
    from app.models.feedback import RunFeedback
    from app.models.run import AgentRun
    from app.retention import purge

    agent, ana = _agent(client), _panel("ana")
    old_run, new_run = _run(client, agent, ana), _run(client, agent, ana)
    for run in (old_run, new_run):
        _rate(client, run, ana, rating="bad", comment="Faltou o valor").raise_for_status()
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        for model in (AgentRun, RunFeedback):
            session.execute(
                update(model)
                .where(model.run_id == old_run)
                .values(created_at=now - timedelta(days=40))
            )
        session.commit()
    assert purge(now, 30)["run_feedback"] == 1
    [old], [new] = _stored(old_run), _stored(new_run)
    assert (old.rated_by, old.comment, old.rating) == (None, None, "bad")
    assert (new.rated_by, new.comment) == ("ana", "Faltou o valor")


def test_resposta_ruim_vira_caso_sem_servir_de_referencia(client: TestClient) -> None:
    agent, ana = _agent(client), _panel("ana")
    run = _run(client, agent, ana)
    url = f"/api/v1/configs/{agent}/eval-cases/suggestion"
    before = client.get(url, params={"run_id": run}, headers=ana).json()
    assert "referência" in before["judge_criteria"]
    _rate(client, run, ana, rating="bad", reason="incorrect").raise_for_status()
    after = client.get(url, params={"run_id": run}, headers=ana).json()
    assert after["judge_criteria"] is None
    assert any("avaliada como ruim" in note for note in after["notes"])
    batch = client.get(f"/api/v1/configs/{agent}/eval-cases/suggestions", headers=ana).json()
    assert [case["judge_criteria"] for case in batch] == [None]
