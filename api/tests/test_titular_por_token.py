"""Pedido do titular por token de integração e pelo próprio usuário do painel (ADR-0036)."""

import os
from collections.abc import Generator
from uuid import uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.test_integrations import _bearer, _keys


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    priv, pub = _keys()
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        env = {
            "DATABASE_URL": url,
            "JWT_PRIVATE_KEY": priv,
            "JWT_PUBLIC_KEY": pub,
            "DEMO_REPLAY": "true",
        }
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        from app.main import create_app

        with TestClient(
            create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=False)
        ) as c:
            yield c
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()


def _owner() -> dict[str, str]:
    from app.auth import issue_token

    return _bearer(issue_token("owner", ["agent_os:admin"]))


def _token(client: TestClient, name: str, data_subjects: bool) -> dict[str, str]:
    return _token_and_subject(client, name, data_subjects)[0]


def _token_and_subject(
    client: TestClient, name: str, data_subjects: bool
) -> tuple[dict[str, str], str]:
    agent = client.post(
        "/api/v1/configs", json={"name": f"a {name}", "description": "x"}, headers=_owner()
    ).json()["id"]
    client.put(
        f"/api/v1/configs/{agent}/draft",
        json={"name": f"a {name}", "description": "x", "payload": {"model_id": "claude-haiku-4-5"}},
        headers=_owner(),
    ).raise_for_status()
    client.post(f"/api/v1/configs/{agent}/publish", headers=_owner()).raise_for_status()
    issued = client.post(
        "/api/v1/integrations",
        json={"name": name, "agent_ids": [agent], "data_subjects": data_subjects},
        headers=_owner(),
    )
    assert issued.status_code == 201, issued.text
    assert issued.json()["data_subjects"] is data_subjects
    return _bearer(issued.json()["token"]), f"integration:{issued.json()['id']}"


def test_token_sem_a_opcao_nao_pede(client: TestClient) -> None:
    plain = _token(client, "sem", False)
    assert client.get("/api/v1/data-subjects/ana", headers=plain).status_code == 403
    assert client.post("/api/v1/data-subjects/ana/export", headers=plain).status_code == 403


def test_token_pede_e_ve_so_os_proprios_pedidos(client: TestClient) -> None:
    loja, loja_id = _token_and_subject(client, "loja", True)
    banco, banco_id = _token_and_subject(client, "banco", True)
    assert client.get(f"/api/v1/data-subjects/{loja_id}", headers=loja).status_code == 200
    mine = client.post(f"/api/v1/data-subjects/{loja_id}/export", headers=loja).json()
    assert mine["source"] == "integration"
    other = client.post(f"/api/v1/data-subjects/{banco_id}/export", headers=banco).json()
    # Fase 43: só o próprio titular; o run de integração é sempre gravado como integration:<id>
    for subject in (banco_id, "ana", "owner"):
        assert client.get(f"/api/v1/data-subjects/{subject}", headers=loja).status_code == 403
        assert (
            client.post(f"/api/v1/data-subjects/{subject}/export", headers=loja).status_code == 403
        )
        erase = client.post(
            f"/api/v1/data-subjects/{subject}/erase", json={"confirm": subject}, headers=loja
        )
        assert erase.status_code == 403

    listed = {r["id"] for r in client.get("/api/v1/data-subject-requests", headers=loja).json()}
    assert mine["id"] in listed and other["id"] not in listed
    assert (
        client.get(
            f"/api/v1/data-subject-requests/{other['id']}/download", headers=loja
        ).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/data-subject-requests/{mine['id']}/download", headers=loja).status_code
        == 200
    )
    # o owner vê todos
    everyone = {
        r["id"] for r in client.get("/api/v1/data-subject-requests", headers=_owner()).json()
    }
    assert {mine["id"], other["id"]} <= everyone
    # nem o token com a opção mexe no piso ou nos usuários
    assert client.get("/api/v1/instance-guardrails", headers=loja).status_code == 403


def test_usuario_do_painel_pede_os_proprios_dados(client: TestClient) -> None:
    from sqlalchemy.orm import Session

    from app.auth import issue_token
    from app.db import get_engine
    from app.models.user import User, UserRole
    from app.schemas.user import ROLE_SCOPES

    user_id = uuid4()
    with Session(get_engine()) as session:
        session.add(
            User(
                id=user_id,
                email="carla@empresa.com",
                hashed_password="x",
                role=UserRole.viewer,
            )
        )
        session.commit()
    me = _bearer(issue_token(str(user_id), ROLE_SCOPES[UserRole.viewer]))

    assert client.get("/api/v1/me/data", headers=me).json()["user_id"] == str(user_id)
    exported = client.post("/api/v1/me/data/export", headers=me)
    assert exported.status_code == 202 and exported.json()["source"] == "self"
    request_id = exported.json()["id"]
    assert (
        client.get(f"/api/v1/me/data/requests/{request_id}/download", headers=me).status_code == 200
    )
    # o viewer não usa as rotas do owner
    assert client.get("/api/v1/data-subject-requests", headers=me).status_code == 403

    wrong = client.post("/api/v1/me/data/erase", json={"confirm": "outra@x.com"}, headers=me)
    assert wrong.status_code == 422
    erased = client.post("/api/v1/me/data/erase", json={"confirm": "CARLA@empresa.com"}, headers=me)
    assert erased.status_code == 202
    kinds = [r["kind"] for r in client.get("/api/v1/me/data/requests", headers=me).json()]
    assert sorted(kinds) == ["erase", "export"]
    # a conta continua
    with Session(get_engine()) as session:
        assert session.get(User, user_id) is not None

    # token de integração não usa as rotas do próprio usuário
    loja = _token(client, "loja2", True)
    assert client.get("/api/v1/me/data", headers=loja).status_code == 401


def test_exportacao_e_exclusao_usam_sessoes_do_titular_da_integracao(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gzip
    import json
    from concurrent.futures import ThreadPoolExecutor
    from datetime import UTC, datetime
    from threading import Event

    from agno.tracing.schemas import Trace

    from app import data_subjects
    from app.db import get_db
    from tests.test_integrations import _publish

    agent = _publish(client, "histórico de titulares fictícios")
    issued = client.post(
        "/api/v1/integrations",
        json={
            "name": "integração fictícia de privacidade",
            "agent_ids": [agent],
            "data_subjects": True,
        },
        headers=_owner(),
    )
    issued.raise_for_status()
    token = issued.json()
    headers = _bearer(token["token"])
    principal = f"integration:{token['id']}"
    subjects = {person: f"{principal}:{person}" for person in ("ana", "bruno")}
    scoped = {person: {**headers, "X-Automata-End-User": person} for person in subjects}
    runs = {}
    traces = {}
    db = get_db()
    for person in subjects:
        response = client.post(
            f"/agents/{agent}/runs",
            headers=headers,
            data={
                "message": f"histórico fictício de {person}",
                "stream": "false",
                "factory_input": json.dumps({"end_user": person}),
            },
        )
        response.raise_for_status()
        runs[person] = response.json()
        now = datetime.now(UTC)
        traces[person] = uuid4().hex
        db.upsert_trace(
            Trace(
                trace_id=traces[person],
                name="trace fictício",
                status="OK",
                start_time=now,
                end_time=now,
                duration_ms=0,
                total_spans=0,
                error_count=0,
                run_id=runs[person]["run_id"],
                session_id=runs[person]["session_id"],
                user_id=principal,
                agent_id=agent,
                team_id=None,
                workflow_id=None,
                created_at=now,
            )
        )

    downloads = {}
    for person, subject in subjects.items():
        response = client.post(f"/api/v1/data-subjects/{subject}/export", headers=scoped[person])
        assert response.status_code == 202
        downloads[person] = f"/api/v1/data-subject-requests/{response.json()['id']}/download"
        archive = client.get(downloads[person], headers=scoped[person])
        assert archive.status_code == 200
        exported = json.loads(gzip.decompress(archive.content))
        assert {row["session_id"] for row in exported["agno"]["sessions"]} == {
            runs[person]["session_id"]
        }
        assert {row["run_id"] for row in exported["agno"]["runs"]} == {runs[person]["run_id"]}
        assert {row["trace_id"] for row in exported["agno"]["traces"]} == {traces[person]}
        assert {row["run_id"] for row in exported["agent_runs"]} == {runs[person]["run_id"]}

    aggregate_url = f"/api/v1/data-subjects/{principal}/export"
    aggregate = client.post(aggregate_url, headers=headers)
    assert aggregate.status_code == 202
    aggregate_download = f"/api/v1/data-subject-requests/{aggregate.json()['id']}/download"
    aggregate_archive = client.get(aggregate_download, headers=headers)
    assert aggregate_archive.status_code == 200
    exported = json.loads(gzip.decompress(aggregate_archive.content))
    assert {row["session_id"] for row in exported["agno"]["sessions"]} == {
        run["session_id"] for run in runs.values()
    }

    assert client.get(downloads["ana"], headers=scoped["bruno"]).status_code == 404
    bruno_archive = client.get(downloads["bruno"], headers=scoped["bruno"]).content
    ana = subjects["ana"]
    assert (
        client.post(
            f"/api/v1/data-subjects/{ana}/erase",
            json={"confirm": ana},
            headers=scoped["bruno"],
        ).status_code
        == 403
    )
    erasing = Event()
    resume_erase = Event()
    erase = data_subjects.erase

    def pause_erase(user_id: str) -> dict[str, int]:
        assert user_id == ana
        erasing.set()
        assert resume_erase.wait(timeout=15)
        return erase(user_id)

    monkeypatch.setattr(data_subjects, "erase", pause_erase)
    with ThreadPoolExecutor(max_workers=1) as executor:
        erase_request = executor.submit(
            client.post,
            f"/api/v1/data-subjects/{ana}/erase",
            json={"confirm": ana},
            headers=scoped["ana"],
        )
        try:
            assert erasing.wait(timeout=10)
            assert client.get(aggregate_download, headers=headers).status_code == 409
            blocked = client.post(aggregate_url, headers=headers)
            assert blocked.status_code == 409
            bruno_during = client.get(downloads["bruno"], headers=scoped["bruno"])
            assert bruno_during.status_code == 200
            assert bruno_during.content == bruno_archive
            bruno_export = client.post(
                f"/api/v1/data-subjects/{subjects['bruno']}/export", headers=scoped["bruno"]
            )
            assert bruno_export.status_code == 202
        finally:
            resume_erase.set()
        assert erase_request.result(timeout=15).status_code == 202

    new_aggregate = client.post(aggregate_url, headers=headers)
    assert new_aggregate.status_code == 202
    new_download = f"/api/v1/data-subject-requests/{new_aggregate.json()['id']}/download"
    new_archive = client.get(new_download, headers=headers)
    assert new_archive.status_code == 200
    remaining = json.loads(gzip.decompress(new_archive.content))["agno"]["sessions"]
    assert {row["session_id"] for row in remaining} == {runs["bruno"]["session_id"]}
    assert client.get(downloads["ana"], headers=scoped["ana"]).status_code == 409
    assert client.get(aggregate_download, headers=headers).status_code == 409
    ana_inventory = client.get(f"/api/v1/data-subjects/{ana}", headers=scoped["ana"]).json()[
        "counts"
    ]
    assert all(ana_inventory[key] == 0 for key in ("sessions", "runs", "traces", "agent_runs"))

    bruno = subjects["bruno"]
    bruno_inventory = client.get(f"/api/v1/data-subjects/{bruno}", headers=scoped["bruno"]).json()[
        "counts"
    ]
    assert all(bruno_inventory[key] == 1 for key in ("sessions", "runs", "traces", "agent_runs"))
    assert client.get(downloads["bruno"], headers=scoped["bruno"]).content == bruno_archive
    repeat = client.post(f"/api/v1/data-subjects/{bruno}/export", headers=scoped["bruno"])
    assert repeat.status_code == 202
    repeat_download = f"/api/v1/data-subject-requests/{repeat.json()['id']}/download"
    fresh_archive = client.get(repeat_download, headers=scoped["bruno"])
    assert fresh_archive.status_code == 200
    before = json.loads(gzip.decompress(bruno_archive))
    after = json.loads(gzip.decompress(fresh_archive.content))
    for key in ("agno", "agent_runs", "usage"):
        assert before[key] == after[key]
    assert client.get(
        f"/agents/{agent}/runs/{runs['bruno']['run_id']}",
        params={"session_id": runs["bruno"]["session_id"]},
        headers=scoped["bruno"],
    ).is_success
