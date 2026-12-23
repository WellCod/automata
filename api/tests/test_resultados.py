"""Página de resultados: agregados do período, sem conteúdo nem pessoa (ADR-0054)."""

import csv
import io
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.test_avaliacao import MODEL, _agent, _owner, _panel, client

__all__ = ["client"]

# cada teste usa um dia só dele, no passado, para não somar os runs dos outros
DAY = datetime(2026, 3, 1, 12, tzinfo=UTC)


def _run(config: str, session_id: str, at: datetime, **fields: Any) -> str:
    from app.db import get_engine
    from app.models.run import AgentRun

    run_id = str(uuid4())
    with Session(get_engine()) as session:
        session.add(
            AgentRun(
                agent_config_id=UUID(config),
                user_id="5511999990000@exemplo.com",
                run_id=run_id,
                session_id=session_id,
                status="success",
                duration_ms=10,
                created_at=at,
                **fields,
            )
        )
        session.commit()
    return run_id


def _spent(config: str, run_id: str, cost: float | None, at: datetime, **fields: Any) -> None:
    from app.db import get_engine
    from app.models.usage import UsageEvent

    with Session(get_engine()) as session:
        session.add(
            UsageEvent(
                agent_config_id=UUID(config),
                user_id="ana",
                run_id=run_id,
                model_id=MODEL,
                input_tokens=1,
                output_tokens=1,
                total_tokens=2,
                cost=cost,
                period=at.strftime("%Y%m"),
                created_at=at,
                **fields,
            )
        )
        session.commit()


def _rated(config: str, run_id: str, rating: str | None, at: datetime, **fields: Any) -> None:
    from app.db import get_engine
    from app.models.feedback import RunFeedback

    values = {"own": True, "source": "integration", "rated_by": f"p{uuid4().hex}", **fields}
    with Session(get_engine()) as session:
        session.add(
            RunFeedback(
                run_id=run_id,
                agent_config_id=UUID(config),
                rating=rating,
                event_at=at,
                created_at=at,
                **values,
            )
        )
        session.commit()


def _get(client: TestClient, at: datetime, **params: Any) -> Any:
    day = at.date().isoformat()
    response = client.get(
        "/api/v1/results",
        params={"start": day, "end": day, **params},
        headers=_panel("visita", "viewer"),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_volume_e_custo_por_conversa(client: TestClient) -> None:
    agent, at = _agent(client), DAY
    first, second = str(uuid4()), str(uuid4())
    runs = [_run(agent, first, at), _run(agent, first, at), _run(agent, second, at)]
    for run_id, cost in zip(runs, (0.02, 0.04, None), strict=True):
        _spent(agent, run_id, cost, at)
    # fora: outro dia
    _run(agent, str(uuid4()), at + timedelta(days=1))
    result = _get(client, at)
    [row] = result["items"]
    assert (row["conversations"], row["runs"], row["unpriced_events"]) == (2, 3, 1)
    assert (round(row["cost"], 4), round(row["cost_per_conversation"], 4)) == (0.06, 0.03)
    assert result["total"]["conversations"] == 2
    assert _get(client, at, agent_id=str(uuid4()))["items"] == []


def test_custo_da_etapa_fica_no_workflow(client: TestClient) -> None:
    workflow, agent, at = _agent(client), _agent(client), DAY + timedelta(days=5)
    parent = _run(workflow, str(uuid4()), at)
    step = _run(agent, str(uuid4()), at, parent_run_id=parent)
    _spent(agent, step, 0.05, at)
    [row] = _get(client, at)["items"]
    assert (row["config_id"], row["conversations"], row["cost"]) == (workflow, 1, 0.05)
    [filtered] = _get(client, at, agent_id=workflow)["items"]
    assert filtered["cost"] == 0.05


def test_poucas_avaliacoes_aparecem_so_como_contagem(client: TestClient) -> None:
    agent, at = _agent(client), DAY + timedelta(days=10)
    run = _run(agent, str(uuid4()), at)
    _rated(agent, run, "good", at)
    _rated(agent, run, "bad", at, reason="incomplete")
    # reação retirada e revisão da equipe não entram na satisfação
    _rated(agent, run, None, at)
    _rated(agent, run, "bad", at, own=False, source="panel")
    [row] = _get(client, at)["items"]
    assert (row["good"], row["bad"], row["satisfaction"]) == (1, 1, None)
    assert row["reasons"] == {"incomplete": 1}
    assert (row["team_good"], row["team_bad"]) == (0, 1)
    for _ in range(8):
        _rated(agent, run, "good", at)
    result = _get(client, at)
    assert result["items"][0]["satisfaction"] == 0.9
    assert result["min_for_rate"] == 10


def test_sem_atendente_so_conta_conversa_de_canal(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.channel_activity import ChannelActivity

    agent, at = _agent(client), DAY + timedelta(days=15)
    _run(agent, str(uuid4()), at)
    channel, passed = uuid4(), uuid4()
    with Session(get_engine()) as session:
        rows = [(uuid4(), 0, False), (passed, 0, False), (passed, 1, True)]
        for session_id, shift, handed_off in rows:
            session.add(
                ChannelActivity(
                    session_id=session_id,
                    day=(at + timedelta(days=shift)).date(),
                    config_id=UUID(agent),
                    channel_id=channel,
                    handed_off=handed_off,
                )
            )
        session.commit()
    window = {"start": at.date().isoformat(), "end": (at + timedelta(days=1)).date().isoformat()}
    result = client.get("/api/v1/results", params=window, headers=_owner()).json()
    [row] = result["items"]
    # a mesma conversa em dois dias conta uma vez
    assert (row["conversations"], row["channel_conversations"]) == (1, 2)
    assert (row["without_attendant"], row["resolution"]) == (1, None)


def test_temas_sao_as_bases_usadas_e_o_que_faltou_nelas(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.knowledge_base import KnowledgeBase
    from app.models.knowledge_usage import KnowledgeGap, RunSource

    agent, at = _agent(client), DAY + timedelta(days=20)
    run = _run(agent, str(uuid4()), at)
    created = client.post(
        "/api/v1/knowledge-bases",
        json={"name": "Trocas", "slug": f"t{uuid4().hex[:8]}", "description": "x"},
        headers=_owner(),
    )
    base = UUID(created.raise_for_status().json()["id"])
    gone = uuid4()
    with Session(get_engine()) as session:
        # dois documentos no mesmo run contam uma resposta
        for used, name in ((base, "Nome antigo"), (base, "Nome antigo"), (gone, "Removida")):
            session.add(
                RunSource(
                    run_id=run,
                    agent_config_id=UUID(agent),
                    base_id=used,
                    base_name=name,
                    content_id=uuid4(),
                    content_name="Doc",
                    content_hash="a" * 64,
                    created_at=at,
                )
            )
        session.add(
            KnowledgeGap(
                base_id=base,
                agent_config_id=UUID(agent),
                group_key="k" * 64,
                question="pergunta com segredo",
                user_id="ana",
                session_id="s",
                last_seen_at=at,
            )
        )
        session.commit()
        assert session.get(KnowledgeBase, base) is not None
    result = _get(client, at)
    topics = [(topic["name"], topic["answers"], topic["unanswered"]) for topic in result["topics"]]
    assert topics == [("Trocas", 1, 1), ("Removida", 1, 0)]
    # só agregados: nem pergunta, nem documento, nem pessoa
    assert not {"segredo", "Doc", "exemplo.com"} & set(str(result).replace("'", " ").split())


def test_csv_protege_nome_que_viraria_formula(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.config import AgentConfig

    agent, at = _agent(client), DAY + timedelta(days=25)
    _run(agent, str(uuid4()), at)
    with Session(get_engine()) as session:
        session.scalars(
            select(AgentConfig).where(AgentConfig.id == UUID(agent))
        ).one().name = "=1+1"
        session.commit()
    day = at.date().isoformat()
    response = client.get(
        "/api/v1/results/export", params={"start": day, "end": day}, headers=_owner()
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert response.text.startswith("\ufeff")
    rows = list(csv.DictReader(io.StringIO(response.text.removeprefix("\ufeff")), delimiter=";"))
    assert [row["recurso"] for row in rows] == ["'=1+1", "Total"]
    assert rows[0]["conversas"] == "1" and rows[0]["satisfacao"] == ""


def test_periodo_tem_teto_e_exige_login(client: TestClient) -> None:
    too_long = {"start": "2024-01-01", "end": "2026-01-01"}
    for path in ("/api/v1/results", "/api/v1/results/export"):
        assert client.get(path, params=too_long, headers=_owner()).status_code == 422
        assert client.get(path).status_code == 401
