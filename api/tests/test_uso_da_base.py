"""Lacunas da base e versão do documento usado em cada resposta (ADR-0054)."""

import gzip
import json
import os
import time
from collections.abc import Callable, Generator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Event
from typing import Any
from uuid import UUID, uuid4

import pytest
from agno.models.response import ModelResponse
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.agents.replay import ReplayModel
from app.settings import get_settings
from tests.test_avaliacao import MODEL, _owner, _panel
from tests.test_integrations import _keys

OUTSIDE = "Tem vaga no estacionamento da filial?"


@dataclass
class AskingModel(ReplayModel):
    """Busca na base com a mensagem recebida; o líder de time delega a mesma mensagem."""

    member_id: str = ""

    def _respond(self, messages: list[Any], tools: list[Any]) -> ModelResponse:
        last = messages[-1]
        names = [t["function"]["name"] for t in tools or [] if isinstance(t, dict)]
        search = next((name for name in names if name.startswith("buscar_")), None)
        if getattr(last, "role", None) == "tool" or not names:
            return ModelResponse(role="assistant", content="resposta final")
        question = str(last.content)
        if search is not None:
            call, arguments = search, {"pergunta": question}
        else:
            call = "delegate_task_to_member"
            arguments = {"member_id": self.member_id, "task": question}
        return ModelResponse(
            role="assistant",
            tool_calls=[
                {
                    "id": f"call_{uuid4().hex[:8]}",
                    "type": "function",
                    "function": {"name": call, "arguments": json.dumps(arguments)},
                }
            ],
        )

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._respond(kwargs.get("messages") or args[0], kwargs.get("tools") or [])

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> Any:
        yield self.invoke(*args, **kwargs)


asking = AskingModel(id=MODEL)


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
        from app.main import create_app

        patch.setattr(factory, "resolve_model", lambda *a, **k: asking)
        app = create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=False)
        with TestClient(app) as test_client:
            yield test_client
        patch.undo()
        get_settings.cache_clear()
        os.environ.pop("DATABASE_URL", None)


def _base(client: TestClient, *, empty: bool = False) -> tuple[str, str]:
    """Base com o documento de férias; devolve os ids da base e do documento."""
    slug = f"b{uuid4().hex[:8]}"
    created = client.post(
        "/api/v1/knowledge-bases",
        json={"name": f"Base {slug}", "slug": slug, "description": "RH"},
        headers=_owner(),
    )
    base = str(created.raise_for_status().json()["id"])
    if empty:
        return base, ""
    added = client.post(
        f"/api/v1/knowledge-bases/{base}/contents/text",
        json={"name": "Férias", "text": "Cada colaborador tem trinta dias de férias por ano."},
        headers=_owner(),
    )
    return base, str(added.raise_for_status().json()["id"])


def _config(client: TestClient, payload: dict[str, Any], kind: str = "agent") -> str:
    name = f"config {uuid4().hex[:8]}"
    body = {"name": name, "description": "Use para RH", "kind": kind}
    config = str(client.post("/api/v1/configs", json=body, headers=_owner()).json()["id"])
    body.pop("kind")
    client.put(
        f"/api/v1/configs/{config}/draft", json={**body, "payload": payload}, headers=_owner()
    ).raise_for_status()
    client.post(f"/api/v1/configs/{config}/publish", headers=_owner()).raise_for_status()
    return config


def _agent(client: TestClient, base: str, **payload: Any) -> str:
    return _config(client, {"model_id": MODEL, "knowledge": [{"base_id": base}], **payload})


def _ask(
    client: TestClient,
    config: str,
    question: str,
    user: str = "ana",
    kind: str = "agents",
    session_id: str | None = None,
) -> dict[str, Any]:
    response = client.post(
        f"/{kind}/{config}/runs",
        data={
            "message": question,
            "stream": "false",
            "session_id": session_id or str(uuid4()),
        },
        headers=_panel(user),
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _gaps(client: TestClient, base: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/knowledge-bases/{base}/gaps", headers=_panel("curadora"))
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()
    return items


def _eventually(check: Callable[[], bool]) -> None:
    """A lacuna é gravada depois da resposta, em outra thread."""
    deadline = time.monotonic() + 10
    while not check():
        assert time.monotonic() < deadline, "não aconteceu em 10 s"
        time.sleep(0.05)


def _settle(client: TestClient, base: str, config: str) -> None:
    """Espera uma lacuna de controle: tudo que veio antes dela já foi decidido."""
    marker = f"zebra {uuid4().hex[:4].translate(str.maketrans('0123456789', 'ghijklmnop'))}"
    _ask(client, config, marker, user="controle")
    _eventually(lambda: any(gap["question"] == marker for gap in _gaps(client, base)))
    [gap] = [gap for gap in _gaps(client, base) if gap["question"] == marker]
    client.delete(
        f"/api/v1/knowledge-bases/{base}/gaps/{gap['group_key']}", headers=_panel("curadora")
    ).raise_for_status()


def test_perguntas_parecidas_viram_um_grupo(client: TestClient) -> None:
    base, _ = _base(client)
    agent = _agent(client, base)
    _ask(client, agent, OUTSIDE)
    _ask(client, agent, "Vagas de ESTACIONAMENTO na filial, tem?", user="bia")
    _eventually(lambda: sum(gap["times"] for gap in _gaps(client, base)) == 2)
    [gap] = _gaps(client, base)
    assert (gap["conversations"], gap["times"]) == (2, 2)
    assert "estacionamento" in gap["question"].lower()
    dismissed = client.delete(
        f"/api/v1/knowledge-bases/{base}/gaps/{gap['group_key']}", headers=_panel("curadora")
    )
    assert dismissed.status_code == 204
    assert _gaps(client, base) == []


def test_pergunta_respondida_e_busca_de_teste_ficam_fora(client: TestClient) -> None:
    base, _ = _base(client)
    agent = _agent(client, base)
    _ask(client, agent, "Quantos dias de férias eu tenho?")
    client.post(
        f"/api/v1/knowledge-bases/{base}/search",
        json={"query": OUTSIDE, "max_results": 3},
        headers=_owner(),
    ).raise_for_status()
    client.post(
        f"/api/v1/configs/{agent}/eval-cases",
        json={
            "name": "estacionamento",
            "input": OUTSIDE,
            "checks": [{"type": "text", "kind": "contains", "value": "final"}],
        },
        headers=_owner(),
    ).raise_for_status()
    client.post(f"/api/v1/configs/{agent}/eval-runs", json={}, headers=_owner()).raise_for_status()
    _settle(client, base, agent)
    assert _gaps(client, base) == []


def test_base_vazia_e_lacuna_mas_erro_da_busca_nao(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agno.vectordb.pgvector import PgVector

    empty, _ = _base(client, empty=True)
    _ask(client, _agent(client, empty), OUTSIDE)
    _eventually(lambda: len(_gaps(client, empty)) == 1)

    base, _ = _base(client)
    agent = _agent(client, base)
    # o Agno engole a falha do banco e devolve lista vazia
    with monkeypatch.context() as patch:
        patch.setattr(PgVector, "hybrid_search", lambda *a, **k: [])
        _ask(client, agent, OUTSIDE)

    def broken(*_: Any, **__: Any) -> list[Any]:
        raise RuntimeError("fora do ar")

    with monkeypatch.context() as patch:
        patch.setattr(PgVector, "hybrid_search", broken)
        _ask(client, agent, OUTSIDE)
    _settle(client, base, agent)
    assert _gaps(client, base) == []


def test_pergunta_e_mascarada_com_os_padroes_do_agente(client: TestClient) -> None:
    base, _ = _base(client)
    custom = [{"label": "matrícula", "prefix": "MAT", "min_digits": 6, "max_digits": 6}]
    agent = _agent(client, base, guardrails={"pii": {"custom": custom}})
    _ask(client, agent, "Estacionamento para MAT123456, fale com ana@exemplo.com")
    _eventually(lambda: len(_gaps(client, base)) == 1)
    [gap] = _gaps(client, base)
    assert "123456" not in gap["question"] and "exemplo.com" not in gap["question"]


def test_gravar_a_lacuna_nao_atrasa_nem_derruba_a_resposta(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.agents import tracking

    base, _ = _base(client)
    agent = _agent(client, base)
    release, started = Event(), Event()

    def stuck(*_: Any) -> None:
        started.set()
        release.wait(10)
        raise RuntimeError("banco fora do ar")

    monkeypatch.setattr(tracking, "save_gaps", stuck)
    try:
        assert _ask(client, agent, OUTSIDE)["content"] == "resposta final"
        # a resposta chegou com a gravação ainda presa
        assert started.wait(5) and not release.is_set()
    finally:
        release.set()


def test_curadoria_exige_escrita_na_base(client: TestClient) -> None:
    base, _ = _base(client)
    url = f"/api/v1/knowledge-bases/{base}/gaps"
    viewer = _panel("visita", "viewer")
    assert client.get(url, headers=viewer).status_code == 403
    assert client.delete(f"{url}/{'0' * 64}", headers=viewer).status_code == 403
    assert (
        client.get(f"/api/v1/knowledge-bases/{uuid4()}/gaps", headers=_owner()).status_code == 404
    )


def test_lista_tem_teto_por_base(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.knowledge import gaps

    monkeypatch.setattr(gaps, "MAX_GAPS_PER_BASE", 2)
    base, _ = _base(client)
    agent = _agent(client, base)
    for subject in ("estacionamento", "refeitório", "crachá"):
        _ask(client, agent, subject)
        _eventually(
            lambda subject=subject: subject in {gap["question"] for gap in _gaps(client, base)}  # type: ignore[misc]
        )
    assert {gap["question"] for gap in _gaps(client, base)} == {"refeitório", "crachá"}


def test_titular_exporta_e_apaga_as_proprias_perguntas(client: TestClient) -> None:
    base, _ = _base(client)
    agent = _agent(client, base)
    person, other = f"p{uuid4().hex[:8]}", f"o{uuid4().hex[:8]}"
    _ask(client, agent, OUTSIDE, user=person)
    _ask(client, agent, OUTSIDE, user=other)
    _eventually(lambda: [gap["conversations"] for gap in _gaps(client, base)] == [2])
    counts = client.get(f"/api/v1/data-subjects/{person}", headers=_owner()).json()["counts"]
    assert counts["knowledge_gaps"] == 1

    exported = client.post(f"/api/v1/data-subjects/{person}/export", headers=_owner()).json()
    download = client.get(
        f"/api/v1/data-subject-requests/{exported['id']}/download", headers=_owner()
    )
    content = json.loads(gzip.decompress(download.content))
    [entry] = content["knowledge_gaps"]
    assert entry["question"] == OUTSIDE

    client.post(
        f"/api/v1/data-subjects/{person}/erase", json={"confirm": person}, headers=_owner()
    ).raise_for_status()
    [gap] = _gaps(client, base)
    assert (gap["conversations"], gap["times"]) == (1, 1)


def test_pergunta_de_quem_ja_foi_apagado_nao_e_gravada(client: TestClient) -> None:
    from app.db import get_engine
    from app.knowledge.gaps import save_gaps
    from app.models.run import AgentRun

    base, _ = _base(client)
    agent = _agent(client, base)
    run = _ask(client, agent, "Quantos dias de férias eu tenho?")["run_id"]
    with Session(get_engine()) as session:
        session.execute(
            update(AgentRun).where(AgentRun.run_id == run).values(user_id="apagado:abc")
        )
        session.commit()
    save_gaps(run, UUID(agent), [(UUID(base), OUTSIDE)])
    assert _gaps(client, base) == []


def test_retencao_apaga_as_perguntas_antigas(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.knowledge_usage import KnowledgeGap
    from app.retention import purge

    base, _ = _base(client)
    _ask(client, _agent(client, base), OUTSIDE)
    _eventually(lambda: len(_gaps(client, base)) == 1)
    with Session(get_engine()) as session:
        session.execute(
            update(KnowledgeGap)
            .where(KnowledgeGap.base_id == UUID(base))
            .values(last_seen_at=datetime.now(UTC) - timedelta(days=60))
        )
        session.commit()
    assert purge(datetime.now(UTC), 30)["knowledge_gaps"] == 1
    with Session(get_engine()) as session:
        left = select(func.count()).where(KnowledgeGap.base_id == UUID(base))
        assert session.scalar(left) == 0


def _sources(client: TestClient, agent: str, run_id: str) -> list[dict[str, Any]]:
    page = client.get(f"/api/v1/configs/{agent}/runs", headers=_owner()).json()
    [run] = [item for item in page["items"] if item["run_id"] == run_id]
    sources: list[dict[str, Any]] = run["sources"]
    return sources


def test_versao_do_documento_continua_legivel_depois_de_mudar_e_de_sair(
    client: TestClient,
) -> None:
    from app.db import get_engine
    from app.models.knowledge_content import KnowledgeContent

    base, document = _base(client)
    agent = _agent(client, base)
    session_id = str(uuid4())
    run = _ask(client, agent, "Quantos dias de férias?", session_id=session_id)["run_id"]
    [source] = _sources(client, agent, run)
    with Session(get_engine()) as session:
        content = session.get_one(KnowledgeContent, UUID(document))
        assert source["content_hash"] == content.content_hash
        assert (source["content_name"], source["state"]) == ("Férias", "current")
        # como a reindexação deixa: outro texto, outro hash
        content.content_hash = "f" * 64
        session.commit()
    [changed] = _sources(client, agent, run)
    assert (changed["state"], changed["content_hash"]) == ("changed", source["content_hash"])

    client.delete(
        f"/api/v1/knowledge-bases/{base}/contents/{document}", headers=_owner()
    ).raise_for_status()
    [removed] = _sources(client, agent, run)
    assert (removed["state"], removed["content_hash"]) == ("removed", source["content_hash"])
    detail = client.get(f"/api/v1/sessions/{session_id}", headers=_panel("ana")).json()
    assert detail["turns"][0]["sources"] == [removed]


def test_documento_buscado_pelo_membro_e_pela_etapa_aparece_no_run_de_fora(
    client: TestClient,
) -> None:
    base, _ = _base(client)
    member = _agent(client, base)
    asking.member_id = member
    team = _config(
        client, {"model_id": MODEL, "team": {"members": [{"agent_id": member}]}}, kind="team"
    )
    run = _ask(client, team, "Quantos dias de férias?", kind="teams")["run_id"]
    assert [source["content_name"] for source in _sources(client, team, run)] == ["Férias"]
    _ask(client, team, OUTSIDE, kind="teams")
    _eventually(lambda: len(_gaps(client, base)) == 1)

    step = {"type": "step", "name": "consulta", "agent_id": member}
    workflow = _config(client, {"workflow": {"steps": [step]}}, kind="workflow")
    run = _ask(client, workflow, "Quantos dias de férias?", kind="workflows")["run_id"]
    assert [source["content_name"] for source in _sources(client, workflow, run)] == ["Férias"]


def test_nome_do_documento_so_para_quem_ve_a_conversa(client: TestClient) -> None:
    base, _ = _base(client)
    agent = _agent(client, base)
    _ask(client, agent, "Quantos dias de férias?")
    [seen] = client.get(f"/api/v1/configs/{agent}/runs", headers=_panel("ana")).json()["items"]
    [hidden] = client.get(f"/api/v1/configs/{agent}/runs", headers=_panel("bia")).json()["items"]
    assert (len(seen["sources"]), hidden["sources"]) == (1, [])


def test_agrupamento_e_deterministico() -> None:
    from app.knowledge.gaps import group_key

    assert group_key("Qual o prazo da devolução?") == group_key("prazos de DEVOLUÇÕES")
    assert group_key("status do pedido 123") == group_key("status do pedido 987654")
    assert group_key("prazo de entrega") != group_key("prazo de devolução")
    assert group_key("o que é isso?") is None and group_key("123") is None


def test_trecho_distante_so_conta_quando_os_dois_sinais_concordam() -> None:
    from app.knowledge.gaps import nothing_relevant

    question = "vaga de estacionamento"
    near, far = [1.0, 0.0], [0.0, 1.0]
    text = "Férias de trinta dias"
    assert nothing_relevant(question, near, [(text, far)], "voyage") is True
    assert nothing_relevant(question, near, [(text, near)], "voyage") is False
    assert nothing_relevant(question, near, [("Estacionamento: 10 vagas", far)], "voyage") is False
    # sem o vetor do trecho não dá para afirmar
    assert nothing_relevant(question, near, [(text, None)], "voyage") is False
