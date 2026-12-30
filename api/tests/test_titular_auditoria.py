"""Achados da auditoria de 2026-12-28 nos pedidos do titular (Fase 67)."""

import asyncio
import json
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Event
from time import sleep
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import data_subjects
from app.db import get_engine
from app.models.data_subject import DataSubjectRequest
from app.models.run import AgentRun
from tests.fake_models import FixedReplyModel
from tests.test_integrations import _bearer, _publish
from tests.test_titular_por_token import (
    _owner,
    client,  # noqa: F401  (fixture do módulo)
)

WAIT_S = 20


@pytest.fixture(name="api")
def _api(client: TestClient) -> TestClient:  # noqa: F811
    return client


@dataclass
class GatedModel(FixedReplyModel):
    """Só responde depois de `release`, para a exclusão chegar com o run no meio."""

    entered: Any = None
    release: Any = None

    async def ainvoke(self, *args: Any, **kwargs: Any) -> Any:
        self.entered.set()
        while not self.release.is_set():
            await asyncio.sleep(0.05)
        return self._respond()

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> Any:
        yield await self.ainvoke()


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> tuple[Event, Event]:
    """Eventos de "o modelo foi chamado" e "pode responder" do modelo falso."""
    from app.agents import factory

    entered, release = Event(), Event()
    model = GatedModel(
        id="gpt-4o", reply="resposta tardia", tokens=5, entered=entered, release=release
    )
    monkeypatch.setattr(factory, "resolve_model", lambda *_args, **_kwargs: model)
    return entered, release


def _integration(api: TestClient, agent: str) -> tuple[dict[str, str], str]:
    """Cabeçalho do token de integração e o id de titular dela."""
    issued = api.post(
        "/api/v1/integrations",
        json={"name": f"i {uuid4().hex[:8]}", "agent_ids": [agent], "data_subjects": True},
        headers=_owner(),
    )
    issued.raise_for_status()
    return _bearer(issued.json()["token"]), f"integration:{issued.json()['id']}"


def _run(api: TestClient, agent: str, headers: dict[str, str], message: str, **fields: str) -> Any:
    data = {"message": message, "stream": "false", **fields}
    return api.post(f"/agents/{agent}/runs", headers=headers, data=data)


def _panel_person() -> tuple[str, dict[str, str]]:
    """Quem usa o painel, com o cabeçalho dela."""
    from app.auth import issue_token

    subject = f"pessoa-{uuid4().hex}"
    return subject, _bearer(issue_token(subject, ["agent_os:admin"]))


def _erase(request_user_id: str) -> str:
    """Registra e executa a exclusão; devolve a situação final do pedido."""
    with Session(get_engine()) as session:
        request_id = data_subjects.new_erase_request(session, request_user_id, "owner", "panel")
    data_subjects.run_erase(request_id, request_user_id)
    with Session(get_engine()) as session:
        request = session.get(DataSubjectRequest, request_id)
        assert request is not None
        return request.status


def _leftovers(subject: str) -> dict[str, int]:
    return {key: total for key, total in data_subjects.inventory(subject).items() if total}


def test_exportacao_e_recusada_com_exclusao_do_mesmo_titular_em_andamento(
    api: TestClient,
) -> None:
    person = f"pessoa-{uuid4().hex}"
    with Session(get_engine()) as session:
        request_id = data_subjects.new_erase_request(session, person, "owner", "panel")
    refused = api.post(f"/api/v1/data-subjects/{person}/export", headers=_owner())
    assert refused.status_code == 409
    data_subjects.run_erase(request_id, person)
    accepted = api.post(f"/api/v1/data-subjects/{person}/export", headers=_owner())
    assert accepted.status_code == 202


def test_exportacao_nao_mostra_o_id_de_quem_decidiu(api: TestClient) -> None:
    agent = _publish(api, "decisão de aprovação")
    person, approver = f"pessoa-{uuid4().hex}", str(uuid4())
    decided = {"step_name": "enviar", "decision": "approved", "at": datetime.now(UTC).isoformat()}
    with Session(get_engine()) as session:
        session.add(
            AgentRun(
                agent_config_id=UUID(agent),
                user_id=person,
                run_id=str(uuid4()),
                status="success",
                review_log=[{**decided, "by": approver}, {**decided, "by": person}],
            )
        )
        session.commit()
    exported = data_subjects.build_export(person)
    [run] = exported["agent_runs"]
    assert approver not in json.dumps(exported, default=str)
    assert [entry["mine"] for entry in run["review_log"]] == [False, True]
    assert run["review_log"][0]["step_name"] == "enviar"


def test_arquivo_antigo_sai_sem_o_id_de_quem_decidiu() -> None:
    import gzip

    approver = str(uuid4())
    old = {
        "user_id": "ana",
        "agent_runs": [{"run_id": "r1", "review_log": [{"decision": "approved", "by": approver}]}],
    }
    archive = data_subjects.sanitized_export_archive(json.dumps(old).encode())
    [run] = json.loads(gzip.decompress(archive))["agent_runs"]
    assert run["review_log"] == [{"decision": "approved", "mine": False}]


def test_conversa_apagada_no_agno_ainda_e_achada_pelo_usuario_final(api: TestClient) -> None:
    from app.data_subjects import agno_table

    agent = _publish(api, "sessão apagada no agno")
    headers, principal = _integration(api, agent)
    runs = {}
    for person in ("ana", "bruno"):
        answered = _run(
            api, agent, headers, f"olá de {person}", factory_input=json.dumps({"end_user": person})
        )
        answered.raise_for_status()
        runs[person] = answered.json()
    with get_engine().begin() as conn:
        for key in ("runs", "sessions"):
            table = agno_table(conn, key)
            assert table is not None
            conn.execute(
                table.delete().where(
                    table.c.session_id.in_([run["session_id"] for run in runs.values()])
                )
            )

    ana, bruno = f"{principal}:ana", f"{principal}:bruno"
    assert data_subjects.inventory(ana)["agent_runs"] == 1
    data_subjects.erase(ana)
    assert data_subjects.inventory(bruno)["agent_runs"] == 1
    with Session(get_engine()) as session:
        owners = {
            run.run_id: run.user_id
            for run in session.scalars(
                select(AgentRun).where(AgentRun.agent_config_id == UUID(agent))
            )
        }
    assert owners[runs["ana"]["run_id"]].startswith("apagado:")
    assert owners[runs["bruno"]["run_id"]] == principal


@pytest.mark.parametrize("stream", ["false", "true"])
@pytest.mark.parametrize("caller", ["panel", "end_user", "integration"])
def test_exclusao_espera_o_run_em_andamento_da_api(
    api: TestClient, gate: tuple[Event, Event], caller: str, stream: str
) -> None:
    entered, release = gate
    agent = _publish(api, f"run em andamento {caller} {stream}")
    fields = {"stream": stream}
    if caller == "panel":
        subject, headers = _panel_person()
    else:
        headers, subject = _integration(api, agent)
        if caller == "end_user":
            subject = f"{subject}:ana"
            fields["factory_input"] = json.dumps({"end_user": "ana"})
    with ThreadPoolExecutor(max_workers=2) as pool:
        running = pool.submit(_run, api, agent, headers, "conte um segredo", **fields)
        try:
            assert entered.wait(WAIT_S)
            erasing: Future[str] = pool.submit(_erase, subject)
            with pytest.raises(TimeoutError):
                erasing.result(timeout=1)
        finally:
            release.set()
        running.result(timeout=WAIT_S)
        assert erasing.result(timeout=WAIT_S) == "done"
    assert _leftovers(subject) == {}


def test_exclusao_cancela_o_run_em_andamento(api: TestClient, gate: tuple[Event, Event]) -> None:
    from agno.run.cancel import is_cancelled

    from app import run_guard

    entered, release = gate
    agent = _publish(api, "cancela o run")
    subject, headers = _panel_person()
    with ThreadPoolExecutor(max_workers=2) as pool:
        running = pool.submit(_run, api, agent, headers, "demorado")
        try:
            assert entered.wait(WAIT_S)
            erasing = pool.submit(_erase, subject)
            [active] = run_guard.active_runs(subject)
            for _ in range(WAIT_S * 20):
                if is_cancelled(active):
                    break
                sleep(0.05)
            assert is_cancelled(active)
        finally:
            release.set()
        running.result(timeout=WAIT_S)
        assert erasing.result(timeout=WAIT_S) == "done"
    assert _leftovers(subject) == {}


def test_run_novo_e_recusado_durante_a_exclusao(api: TestClient, gate: tuple[Event, Event]) -> None:
    entered, release = gate
    release.set()
    agent = _publish(api, "run durante a exclusão")
    subject, headers = _panel_person()
    with Session(get_engine()) as session:
        request_id = data_subjects.new_erase_request(session, subject, "owner", "panel")
    assert _run(api, agent, headers, "oi").status_code == 409
    streamed = _run(api, agent, headers, "oi", stream="true")
    assert "RunError" in streamed.text
    assert not entered.is_set()
    data_subjects.run_erase(request_id, subject)
    assert _leftovers(subject) == {}
    assert _run(api, agent, headers, "oi de novo").status_code == 200


@pytest.mark.parametrize("stream", ["false", "true"])
def test_exclusao_espera_o_workflow_com_a_etapa_no_meio(
    api: TestClient, gate: tuple[Event, Event], stream: str
) -> None:
    entered, release = gate
    step_agent = _publish(api, f"etapa {uuid4().hex[:6]}")
    config = {"name": f"fluxo {uuid4().hex[:6]}", "description": "fluxo de teste"}
    workflow = api.post(
        "/api/v1/configs", json={**config, "kind": "workflow"}, headers=_owner()
    ).json()["id"]
    steps = [{"type": "step", "name": "responder", "agent_id": step_agent}]
    draft = {**config, "payload": {"workflow": {"steps": steps}}}
    api.put(f"/api/v1/configs/{workflow}/draft", json=draft, headers=_owner()).raise_for_status()
    api.post(f"/api/v1/configs/{workflow}/publish", headers=_owner()).raise_for_status()
    subject, headers = _panel_person()
    with ThreadPoolExecutor(max_workers=2) as pool:
        running = pool.submit(
            api.post,
            f"/workflows/{workflow}/runs",
            headers=headers,
            data={"message": "conte", "stream": stream},
        )
        try:
            assert entered.wait(WAIT_S)
            erasing = pool.submit(_erase, subject)
            with pytest.raises(TimeoutError):
                erasing.result(timeout=1)
        finally:
            release.set()
        running.result(timeout=WAIT_S)
        assert erasing.result(timeout=WAIT_S) == "done"
    assert _leftovers(subject) == {}


async def test_exclusao_espera_a_gravacao_do_run_interrompido(
    api: TestClient, gate: tuple[Event, Event]
) -> None:
    """Quem fecha a página cancela a tarefa, e o Agno ainda grava o run em outra."""
    from app.agents.factory import agent_from, load_version
    from app.db import get_db

    entered, _ = gate
    config_id = UUID(_publish(api, "página fechada"))
    subject = f"pessoa-{uuid4().hex}"
    agent = agent_from(config_id, load_version(config_id, None), tracked=True)
    agent.db = get_db()
    running = asyncio.create_task(
        agent.arun("conte", user_id=subject, session_id=str(uuid4()), stream=False)
    )
    assert await asyncio.to_thread(entered.wait, WAIT_S)
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    assert await asyncio.to_thread(_erase, subject) == "done"
    # tempo para uma gravação que tivesse escapado da espera
    await asyncio.sleep(0.5)
    assert _leftovers(subject) == {}


def test_exclusao_espera_a_retomada_feita_por_outra_pessoa(api: TestClient) -> None:
    from app import run_guard

    agent = _publish(api, "retomada por outra pessoa")
    person, session_id = f"pessoa-{uuid4().hex}", str(uuid4())
    with Session(get_engine()) as session:
        session.add(
            AgentRun(
                agent_config_id=UUID(agent),
                user_id=person,
                run_id=str(uuid4()),
                session_id=session_id,
                status="paused",
            )
        )
        session.commit()
    held = run_guard.subjects_of("quem-aprova", session_id)
    assert run_guard._locks.acquire(held)
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            erasing = pool.submit(_erase, person)
            with pytest.raises(TimeoutError):
                erasing.result(timeout=1)
        finally:
            run_guard._locks.release(held)
        assert erasing.result(timeout=WAIT_S) == "done"


def test_trava_dos_runs_volta_depois_de_a_conexao_cair(api: TestClient) -> None:
    from sqlalchemy import text

    from app import run_guard

    first, second = {f"pessoa-{uuid4().hex}"}, {f"pessoa-{uuid4().hex}"}
    guard = run_guard._locks
    assert guard._conn is None
    assert guard.acquire(first)
    assert guard._conn is not None
    pid = guard._conn.scalar(text("SELECT pg_backend_pid()"))
    with get_engine().begin() as conn:
        conn.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
    assert guard.acquire(second)
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            erasing = pool.submit(_erase, *first)
            with pytest.raises(TimeoutError):
                erasing.result(timeout=1)
        finally:
            guard.release(first)
            guard.release(second)
        assert erasing.result(timeout=WAIT_S) == "done"
    # sem run nenhum, a conexão não fica aberta
    assert guard._conn is None


@pytest.fixture
def exports_stay_pending(monkeypatch: pytest.MonkeyPatch) -> None:
    """A montagem do arquivo não roda, como quando ela demora."""
    from app.routers import data_subjects as routes

    monkeypatch.setattr(routes, "run_export", lambda _request_id: None)


@pytest.mark.usefixtures("exports_stay_pending")
def test_exportacao_igual_em_andamento_e_devolvida(api: TestClient) -> None:
    headers, subject = _integration(api, _publish(api, "exportação repetida"))
    url = f"/api/v1/data-subjects/{subject}/export"
    first, second = (api.post(url, headers=headers).raise_for_status().json() for _ in range(2))
    assert first["id"] == second["id"]
    # outra pessoa da mesma integração tem o pedido dela
    other = api.post(f"/api/v1/data-subjects/{subject}:ana/export", headers=headers)
    assert other.raise_for_status().json()["id"] != first["id"]


@pytest.mark.usefixtures("exports_stay_pending")
def test_exportacoes_abertas_tem_limite_por_quem_pede(api: TestClient) -> None:
    from app.routers.data_subjects import MAX_OPEN_EXPORTS

    agent = _publish(api, "muitas exportações")
    headers, subject = _integration(api, agent)
    codes = [
        api.post(f"/api/v1/data-subjects/{subject}:p{number}/export", headers=headers).status_code
        for number in range(MAX_OPEN_EXPORTS + 1)
    ]
    assert codes == [202] * MAX_OPEN_EXPORTS + [429]
    # o limite é de quem pediu: outra integração segue
    other_headers, other = _integration(api, agent)
    url = f"/api/v1/data-subjects/{other}/export"
    assert api.post(url, headers=other_headers).status_code == 202


def test_rotas_do_titular_tem_limite_por_minuto(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.routers import data_subjects as routes

    monkeypatch.setattr(routes, "REQUESTS_PER_MINUTE", 2)
    headers, subject = _integration(api, _publish(api, "consulta repetida"))
    url = f"/api/v1/data-subjects/{subject}"
    codes = [api.get(url, headers=headers).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    body = {"user_ids": [subject]}
    assert (
        api.post("/api/v1/data-subjects/inventory", json=body, headers=headers).status_code == 429
    )
    assert api.post(f"{url}/export", headers=headers).status_code == 429
    _, person = _panel_person()
    codes = [api.get("/api/v1/me/data", headers=person).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
