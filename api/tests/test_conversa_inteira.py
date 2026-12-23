"""Conversa inteira por sessão: turnos, versão, custo e avaliação juntos (ADR-0054)."""

from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tests.test_avaliacao import MODEL, _agent, _owner, _panel, _rate, client

__all__ = ["client"]


def _talk(client: TestClient, agent: str, headers: dict[str, str], messages: list[str]) -> str:
    """Conversa de vários turnos na mesma sessão; devolve o id dela."""
    session_id = str(uuid4())
    for message in messages:
        client.post(
            f"/agents/{agent}/runs",
            data={"message": message, "stream": "false", "session_id": session_id},
            headers=headers,
        ).raise_for_status()
    return session_id


def _read(client: TestClient, session_id: str, headers: dict[str, str], **params: Any) -> Any:
    return client.get(f"/api/v1/sessions/{session_id}", params=params, headers=headers)


def test_conversa_traz_os_turnos_com_versao_custo_e_avaliacao(client: TestClient) -> None:
    agent, ana = _agent(client), _panel("ana")
    session_id = _talk(client, agent, ana, ["Qual o prazo?", "E o frete?"])
    detail = _read(client, session_id, ana).json()
    assert detail["total_turns"] == 2 and detail["next_before"] is None
    # do mais novo ao mais antigo, como a paginação anda
    latest, first = detail["turns"]
    assert (first["message"], latest["message"]) == ("Qual o prazo?", "E o frete?")
    assert first["answer"] and first["config_name"].startswith("agente")
    assert first["version_number"] == 2 or first["version_number"] == 1
    assert first["status"] == "success" and first["can_rate"] is True

    _rate(client, first["run_id"], ana, rating="bad", comment="Errado").raise_for_status()
    again = _read(client, session_id, ana).json()
    assert again["turns"][1]["feedback"][0]["comment"] == "Errado"
    assert again["turns"][0]["feedback"] == []


def test_custo_soma_as_chamadas_do_run_e_diz_quando_falta_preco(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.usage import UsageEvent
    from app.repositories.usage import UsageRepository

    agent, ana = _agent(client), _panel("ana")
    session_id = _talk(client, agent, ana, ["um", "dois"])
    runs = [turn["run_id"] for turn in _read(client, session_id, ana).json()["turns"]]
    with Session(get_engine()) as session:
        session.execute(
            UsageEvent.__table__.delete().where(UsageEvent.run_id.in_(runs))  # type: ignore[attr-defined]
        )
        repo = UsageRepository(session)
        for run_id, cost in ((runs[0], 0.02), (runs[0], 0.01), (runs[1], None)):
            repo.record_event(
                agent_config_id=UUID(agent),
                user_id="ana",
                model_id=MODEL,
                input_tokens=60,
                output_tokens=40,
                total_tokens=100,
                cost=cost,
                run_id=run_id,
            )
        session.commit()
    detail = _read(client, session_id, ana).json()
    priced, unpriced = detail["turns"]
    assert (priced["total_tokens"], priced["cost"], priced["cost_partial"]) == (200, 0.03, False)
    assert (unpriced["cost"], unpriced["cost_partial"]) == (None, True)
    assert (detail["total_tokens"], detail["cost"], detail["cost_partial"]) == (300, 0.03, True)


def test_paginacao_anda_para_tras_sem_repetir(client: TestClient) -> None:
    agent, ana = _agent(client), _panel("ana")
    session_id = _talk(client, agent, ana, ["m1", "m2", "m3"])
    newest = _read(client, session_id, ana, limit=2).json()
    assert [turn["message"] for turn in newest["turns"]] == ["m3", "m2"]
    assert newest["total_turns"] == 3 and newest["next_before"]
    oldest = _read(client, session_id, ana, limit=2, before=newest["next_before"]).json()
    assert [turn["message"] for turn in oldest["turns"]] == ["m1"]
    assert oldest["next_before"] is None
    assert _read(client, session_id, ana, limit=51).status_code == 422
    assert _read(client, session_id, ana, before=str(uuid4())).status_code == 404


def test_so_quem_teve_a_conversa_ou_o_owner_le(client: TestClient) -> None:
    agent, ana = _agent(client), _panel("ana")
    session_id = _talk(client, agent, ana, ["segredo"])
    assert _read(client, session_id, _owner()).status_code == 200
    other, missing = (
        _read(client, session_id, _panel("bia")),
        _read(client, str(uuid4()), _panel("bia")),
    )
    assert (other.status_code, other.json()) == (missing.status_code, missing.json())
    assert other.status_code == 404
    [mine] = client.get(f"/api/v1/configs/{agent}/runs", headers=ana).json()["items"]
    [theirs] = client.get(f"/api/v1/configs/{agent}/runs", headers=_panel("bia")).json()["items"]
    assert (mine["session_id"], theirs["session_id"]) == (session_id, None)


def test_turno_de_outra_pessoa_na_mesma_sessao_fica_de_fora(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.run import AgentRun

    agent, ana = _agent(client), _panel("ana")
    session_id = _talk(client, agent, ana, ["da ana", "da bia"])
    with Session(get_engine()) as session:
        newest = session.scalars(
            select(AgentRun)
            .where(AgentRun.session_id == session_id)
            .order_by(AgentRun.created_at.desc())
        ).first()
        assert newest is not None
        newest.user_id = "bia"
        session.commit()
    detail = _read(client, session_id, ana).json()
    assert [turn["message"] for turn in detail["turns"]] == ["da ana"]
    assert detail["total_turns"] == 1


def test_teste_e_etapa_ficam_fora_e_texto_longo_e_cortado(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.run import AgentRun

    agent, ana = _agent(client), _panel("ana")
    session_id = _talk(client, agent, ana, ["a" * 30_000, "etapa"])
    with Session(get_engine()) as session:
        session.execute(
            update(AgentRun)
            .where(
                AgentRun.id
                == select(AgentRun.id)
                .where(AgentRun.session_id == session_id)
                .order_by(AgentRun.created_at.desc())
                .limit(1)
                .scalar_subquery()
            )
            .values(parent_run_id="run-do-workflow")
        )
        session.commit()
    [turn] = _read(client, session_id, ana).json()["turns"]
    assert turn["truncated"] is True and len(turn["message"]) == 20_000


def test_leitura_entra_na_trilha() -> None:
    from app.audit import sensitive_read

    assert sensitive_read("GET", "/api/v1/sessions/123")
