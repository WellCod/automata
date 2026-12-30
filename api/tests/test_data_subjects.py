"""Direitos do titular (ADR-0032): consulta e exportação isoladas por titular."""

import gzip
import json
import os
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.agents.replay import ReplayModel
from app.settings import get_settings

ANA = "ana@cliente.com"
BIA = "bia@cliente.com"


@pytest.fixture(scope="module")
def db_url() -> Generator[str]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        os.environ["DATABASE_URL"] = url
        os.environ.setdefault("JWT_PRIVATE_KEY", "x")
        os.environ.setdefault("JWT_PUBLIC_KEY", "x")
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        yield url
        os.environ.pop("DATABASE_URL", None)
        get_settings.cache_clear()


@pytest.fixture(scope="module")
def client(db_url: str) -> Generator[TestClient]:
    import app.agents.factory as factory
    from app.main import create_app

    patch = pytest.MonkeyPatch()
    patch.setenv("DEMO_REPLAY", "true")
    get_settings.cache_clear()
    model = ReplayModel(id="claude-haiku-4-5")
    patch.setattr(factory, "resolve_model", lambda *a, **k: model)
    app = create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)
    with TestClient(app) as c:
        _seed(c, db_url)
        yield c
    patch.undo()


def _seed(client: TestClient, db_url: str) -> None:
    from agno.db.postgres import PostgresDb
    from agno.db.schemas.memory import UserMemory

    created = client.post("/api/v1/configs", json={"name": "atendimento", "description": "x"})
    agent_id = created.json()["id"]
    client.put(
        f"/api/v1/configs/{agent_id}/draft",
        json={
            "name": "atendimento",
            "description": "x",
            "payload": {"model_id": "claude-haiku-4-5"},
        },
    ).raise_for_status()
    client.post(f"/api/v1/configs/{agent_id}/publish").raise_for_status()
    for user, message in ((ANA, "pedido 111 da ana"), (BIA, "pedido 222 da bia")):
        resp = client.post(
            f"/agents/{agent_id}/runs",
            data={"message": message, "stream": "false", "user_id": user},
        )
        assert resp.status_code == 200, resp.text
    db = PostgresDb(db_url=db_url)
    db.upsert_user_memory(UserMemory(memory="ana prefere entrega à tarde", user_id=ANA))
    db.upsert_user_memory(UserMemory(memory="bia mora em Recife", user_id=BIA))


def test_consulta_conta_so_o_que_e_do_titular(client: TestClient) -> None:
    ana = client.get(f"/api/v1/data-subjects/{ANA}").json()
    assert ana["counts"]["sessions"] == 1 and ana["counts"]["runs"] >= 1
    assert ana["counts"]["memories"] == 1 and ana["counts"]["agent_runs"] == 1
    assert ana["total"] == sum(ana["counts"].values())
    nobody = client.get("/api/v1/data-subjects/ninguem@exemplo.com").json()
    assert nobody["total"] == 0


def test_exportacao_traz_o_titular_e_nada_de_outro(client: TestClient) -> None:
    resp = client.post(f"/api/v1/data-subjects/{ANA}/export")
    assert resp.status_code == 202, resp.text
    request_id = resp.json()["id"]
    [row] = [r for r in client.get("/api/v1/data-subject-requests").json() if r["id"] == request_id]
    assert row["status"] == "done", row["error"]
    assert row["subject"] == ANA and row["counts"]["memories"] == 1

    download = client.get(f"/api/v1/data-subject-requests/{request_id}/download")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/gzip"
    assert "no-store" in download.headers["cache-control"]
    data: dict[str, Any] = json.loads(gzip.decompress(download.content))
    text = json.dumps(data, ensure_ascii=False)
    assert "pedido 111 da ana" in text and "entrega à tarde" in text
    assert "pedido 222" not in text and "Recife" not in text and BIA not in text
    assert {s["user_id"] for s in data["agno"]["sessions"]} == {ANA}
    assert data["agent_runs"] and data["usage"] is not None


def test_arquivo_vencido_sai_com_o_id_em_claro(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.data_subject import DataSubjectRequest

    request_id = client.post(f"/api/v1/data-subjects/{BIA}/export").json()["id"]
    with Session(get_engine()) as session:
        session.execute(
            update(DataSubjectRequest)
            .where(DataSubjectRequest.id == request_id)
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        session.commit()
    [row] = [r for r in client.get("/api/v1/data-subject-requests").json() if r["id"] == request_id]
    assert (row["status"], row["subject"]) == ("expired", None)
    assert len(row["subject_hash"]) == 64
    assert client.get(f"/api/v1/data-subject-requests/{request_id}/download").status_code == 409
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/v1/data-subject-requests/{missing}/download").status_code == 404


def test_download_redige_diagnosticos_de_arquivo_antigo(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.db import get_engine
    from app.models.data_subject import DataSubjectRequest

    credential = "credencial-ficticia-de-exportacao-001"
    cpf = "123.456.789-09"
    monkeypatch.setenv("SYNTHETIC_EXPORT_API_KEY", credential)
    request_id = client.post(f"/api/v1/data-subjects/{BIA}/export").json()["id"]
    with Session(get_engine()) as session:
        old = {
            "user_id": BIA,
            "agno": {"spans": [{"attributes": {"input.value": f"CPF {cpf} {credential}"}}]},
            "agent_runs": [
                {
                    "pending_tools": [{"tool_args": {"api_key": credential, "cpf": cpf}}],
                    "screened_tools": [
                        {
                            "tool": "consulta",
                            "rule": "tool_injection_terms",
                            "term": "marcador fictício",
                            "excerpt": "trecho fictício antigo",
                        }
                    ],
                }
            ],
        }
        session.execute(
            update(DataSubjectRequest)
            .where(DataSubjectRequest.id == request_id)
            .values(result=gzip.compress(json.dumps(old).encode()))
        )
        session.commit()
    result = client.get(f"/api/v1/data-subject-requests/{request_id}/download")
    result.raise_for_status()
    downloaded = gzip.decompress(result.content).decode()
    assert credential not in downloaded and cpf not in downloaded
    decoded = json.loads(downloaded)
    assert decoded["user_id"] == BIA
    assert decoded["agent_runs"][0]["screened_tools"] == [
        {"tool": "consulta", "rule": "tool_injection_terms"}
    ]


# --- exclusão ---


def _agent_id(client: TestClient) -> str:
    [config] = [
        c for c in client.get("/api/v1/configs").json()["items"] if c["name"] == "atendimento"
    ]
    return str(config["id"])


def test_confirmacao_errada_nao_apaga(client: TestClient) -> None:
    resp = client.post(f"/api/v1/data-subjects/{ANA}/erase", json={"confirm": "ana"})
    assert resp.status_code == 422
    assert client.get(f"/api/v1/data-subjects/{ANA}").json()["total"] > 0


def test_exclusao_apaga_o_titular_e_mantem_metricas_e_outro(client: TestClient) -> None:
    from sqlalchemy import func, select

    from app.data_subjects import pseudonym, subject_hash
    from app.db import get_engine
    from app.models.run import AgentRun
    from app.models.usage import UsageEvent

    agent_id = _agent_id(client)
    before = client.get(f"/api/v1/configs/{agent_id}/metrics").json()
    bia_before = client.get(f"/api/v1/data-subjects/{BIA}").json()["counts"]

    resp = client.post(f"/api/v1/data-subjects/{ANA}/erase", json={"confirm": ANA})
    assert resp.status_code == 202, resp.text
    request_id = resp.json()["id"]
    assert resp.json()["subject"] is None

    assert client.get(f"/api/v1/data-subjects/{ANA}").json()["total"] == 0
    assert client.get(f"/api/v1/data-subjects/{BIA}").json()["counts"] == bia_before
    after = client.get(f"/api/v1/configs/{agent_id}/metrics").json()
    assert after["total_runs"] == before["total_runs"]

    with Session(get_engine()) as session:
        alias = pseudonym(ANA)
        assert session.scalar(select(func.count()).where(AgentRun.user_id == alias)) == 1
        kept = session.scalar(select(func.count()).where(UsageEvent.user_id == alias))
        assert kept is not None and kept >= 0

    rows = client.get("/api/v1/data-subject-requests").json()
    [row] = [r for r in rows if r["id"] == request_id]
    assert (row["kind"], row["status"], row["subject"]) == ("erase", "done", None)
    assert row["subject_hash"] == subject_hash(ANA)
    assert row["counts"]["sessions"] == 1 and row["counts"]["memories"] == 1
    assert ANA not in json.dumps(rows)


# --- prazo e avisos (ADR-0036) ---


def test_pedido_tem_prazo_de_15_dias(client: TestClient) -> None:
    row = client.post("/api/v1/data-subjects/carla@cliente.com/export").json()
    created = datetime.fromisoformat(row["created_at"])
    due = datetime.fromisoformat(row["due_at"])
    assert timedelta(days=14, hours=23) < due - created < timedelta(days=15, hours=1)


def test_aviso_de_falha_e_de_vencimento_sai_uma_vez(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.alerts as alerts
    from app.data_subjects import DATA_SUBJECT_DUE, DATA_SUBJECT_FAILED, check_requests
    from app.db import get_engine
    from app.models.data_subject import DataSubjectRequest, DataSubjectRequestItem

    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(alerts, "destinations_for", lambda session, event: [object()])
    monkeypatch.setattr(
        alerts, "broadcast", lambda session, event, data, text: sent.append((event, text)) or 1
    )
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        failed = DataSubjectRequest(
            kind="erase",
            items=[DataSubjectRequestItem(subject_hash="f" * 64)],
            status="failed",
            requested_by="owner",
            due_at=now + timedelta(days=10),
        )
        stuck = DataSubjectRequest(
            kind="export",
            items=[DataSubjectRequestItem(subject_hash="e" * 64)],
            status="pending",
            requested_by="owner",
            due_at=now + timedelta(days=1),
        )
        fresh = DataSubjectRequest(
            kind="export",
            items=[DataSubjectRequestItem(subject_hash="d" * 64)],
            status="pending",
            requested_by="owner",
            due_at=now + timedelta(days=10),
        )
        session.add_all([failed, stuck, fresh])
        session.commit()
        ids = {failed.id: DATA_SUBJECT_FAILED, stuck.id: DATA_SUBJECT_DUE}
        first = check_requests(session, now)
        second = check_requests(session, now)
    assert sorted(first, key=str) == sorted(ids.items(), key=str)
    assert second == []
    [failed_text] = [t for e, t in sent if e == DATA_SUBJECT_FAILED]
    # a exclusão não guarda o id: o aviso pede para refazer
    assert "ffffffffffff" in failed_text and "Refaça o pedido" in failed_text
    assert all("@" not in text for _, text in sent)


def test_exportacao_nao_grava_depois_da_exclusao(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fase 43: a exclusão que chega durante a exportação ganha; a da fila não fica pendente."""
    from uuid import UUID

    from app import data_subjects
    from app.db import get_engine
    from app.models.data_subject import DataSubjectRequest

    zeca = "zeca@cliente.com"

    def queue_again() -> str:
        """Exportação pronta que volta para a fila, como antes de o background rodar."""
        request_id = str(client.post(f"/api/v1/data-subjects/{zeca}/export").json()["id"])
        with Session(get_engine()) as session:
            row = session.get(DataSubjectRequest, UUID(request_id))
            assert row is not None
            row.status, row.result = "pending", None
            session.commit()
        return request_id

    def ask_erase() -> UUID:
        with Session(get_engine()) as session:
            return data_subjects.new_erase_request(session, zeca, "owner", "panel")

    queued = queue_again()
    erase_id = ask_erase()
    data_subjects.run_export(UUID(queued))
    # exportação nova só é aceita depois que a exclusão termina
    refused = client.post(f"/api/v1/data-subjects/{zeca}/export")
    assert refused.status_code == 409
    data_subjects.run_erase(erase_id, zeca)

    running = queue_again()
    real = data_subjects.build_export

    def build_then_erase(user_id: str) -> dict[str, Any]:
        result = real(user_id)
        ask_erase()
        return result

    monkeypatch.setattr(data_subjects, "build_export", build_then_erase)
    data_subjects.run_export(UUID(running))

    with Session(get_engine()) as session:
        for request_id in (queued, running):
            row = session.get(DataSubjectRequest, UUID(request_id))
            assert row is not None
            assert (row.status, row.result) == ("expired", None)
            assert [item.subject for item in row.items] == [None]


def test_pedido_interrompido_no_deploy_vira_falha(client: TestClient) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy.orm import Session

    from app.data_subjects import check_requests
    from app.db import get_engine
    from app.models.data_subject import DataSubjectRequest, DataSubjectRequestItem

    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        stuck = DataSubjectRequest(
            kind="erase",
            items=[DataSubjectRequestItem(subject_hash="h" * 64, status="running")],
            status="running",
            requested_by="owner",
            source="panel",
            created_at=now - timedelta(hours=2),
        )
        fresh = DataSubjectRequest(
            kind="export",
            items=[DataSubjectRequestItem(subject_hash="i" * 64, subject="x", status="running")],
            status="running",
            requested_by="owner",
            source="panel",
        )
        session.add_all([stuck, fresh])
        session.commit()
        check_requests(session, now)
        session.refresh(stuck)
        session.refresh(fresh)
        # parado há mais de 1 h: o processo caiu e o aviso de falha pede para refazer (OPS-07)
        assert stuck.status == "failed" and stuck.error
        assert fresh.status == "running"
