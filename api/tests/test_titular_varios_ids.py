"""Pedido com vários ids, pedido refeito e comprovante de exclusão (ADR-0067)."""

import gzip
import hashlib
import json
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.test_titular_por_token import (
    _bearer,
    _owner,
    _token_and_subject,
    client,  # noqa: F401  (fixture do módulo)
)

REQUESTS = "/api/v1/data-subject-requests"


@pytest.fixture(name="api")
def _api(client: TestClient) -> TestClient:  # noqa: F811
    # os testes pedem com o mesmo owner: juntos passariam do limite por minuto dele
    client.app.state.rate_limiter._attempts.clear()  # type: ignore[attr-defined]
    return client


def _remember(user_id: str, memory: str = "prefere retorno à tarde") -> None:
    """Uma memória do titular: o dado mais simples que traz o id em claro."""
    from agno.db.schemas.memory import UserMemory

    from app.db import get_db

    get_db().upsert_user_memory(UserMemory(memory=memory, user_id=user_id))


def _person() -> list[str]:
    """Os ids de uma pessoa no painel, no WhatsApp e no Slack, cada um com uma memória."""
    digits = str(uuid4().int)[:9]
    user_ids = [str(uuid4()), f"whatsapp:5511{digits}", f"slack:U{digits}"]
    for user_id in user_ids:
        _remember(user_id, f"memória de {user_id}")
    return user_ids


def _create(api: TestClient, kind: str, user_ids: list[str], **extra: Any) -> Any:
    headers = extra.pop("headers", None) or _owner()
    body = {"kind": kind, "user_ids": user_ids, **extra}
    if kind == "erase":
        body.setdefault("confirm", user_ids)
    return api.post(REQUESTS, json=body, headers=headers)


def _row(api: TestClient, request_id: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    rows = api.get(REQUESTS, headers=headers or _owner()).json()
    [row] = [row for row in rows if row["id"] == request_id]
    return dict(row)


def _memories(user_id: str) -> int:
    from app.data_subjects import inventory

    return inventory(user_id)["memories"]


def _change(request_id: str, **values: Any) -> None:
    from app.db import get_engine
    from app.models.data_subject import DataSubjectRequest

    with Session(get_engine()) as session:
        session.execute(
            update(DataSubjectRequest)
            .where(DataSubjectRequest.id == UUID(request_id))
            .values(**values)
        )
        session.commit()


@pytest.fixture
def broken_erase(monkeypatch: pytest.MonkeyPatch) -> Generator[dict[str, Any]]:
    """Exclusão que falha para os ids em `broken` e anota todos os que tentou."""
    from app import data_subjects

    state: dict[str, Any] = {"broken": set(), "tried": []}
    real = data_subjects.erase

    def erase(user_id: str) -> dict[str, int]:
        state["tried"].append(user_id)
        if user_id in state["broken"]:
            raise RuntimeError(f"falhou com {user_id}")
        return real(user_id)

    monkeypatch.setattr(data_subjects, "erase", erase)
    yield state


# --- vários ids ---


def test_id_invalido_e_apontado_e_nada_e_pedido(api: TestClient) -> None:
    before = len(api.get(REQUESTS, headers=_owner()).json())
    integration = f"integration:{uuid4()}"
    cases = [
        (["ana@exemplo.com", "whatsapp:+55 11 9999"], ["id 2", "whatsapp:+55 11 9999"]),
        ([str(uuid4()), "integration:loja"], ["id 2", "integration:loja"]),
        ([f"{integration}:com espaço"], ["id 1"]),
        (["slack:", "  "], ["id 1", "id 2"]),
        ([f"share:{uuid4()}", "share:loja:ana"], ["id 1", "id 2", "link de teste"]),
        (["a\x00b"], ["id 1"]),
        ([], ["pelo menos um"]),
        ([f"pessoa-{n}" for n in range(11)], ["até 10"]),
    ]
    for user_ids, expected in cases:
        answer = _create(api, "erase", user_ids)
        assert answer.status_code == 422, user_ids
        assert all(part in answer.json()["detail"] for part in expected), answer.json()
    assert len(api.get(REQUESTS, headers=_owner()).json()) == before


def test_exclusao_exige_todos_os_ids_repetidos(api: TestClient) -> None:
    user_ids = _person()
    for confirm in (None, [], user_ids[:2], [*user_ids, "outro"]):
        assert _create(api, "erase", user_ids, confirm=confirm).status_code == 422
    assert all(_memories(user_id) == 1 for user_id in user_ids)


def test_consulta_e_exportacao_de_varios_ids_num_arquivo_so(api: TestClient) -> None:
    user_ids, stranger = _person(), _person()
    found = api.post(
        "/api/v1/data-subjects/inventory",
        # repetido e com espaço conta uma vez
        json={"user_ids": [*user_ids, f" {user_ids[0]} "]},
        headers=_owner(),
    ).json()
    assert [subject["user_id"] for subject in found["subjects"]] == user_ids
    assert found["counts"]["memories"] == 3 and found["total"] == 3

    created = _create(api, "export", user_ids)
    assert created.status_code == 202, created.text
    row = _row(api, created.json()["id"])
    assert row["status"] == "done", row
    assert [subject["subject"] for subject in row["subjects"]] == user_ids
    assert row["counts"]["memories"] == 3
    archive = api.get(f"{REQUESTS}/{row['id']}/download", headers=_owner())
    exported = json.loads(gzip.decompress(archive.content))
    assert [block["user_id"] for block in exported["subjects"]] == user_ids
    assert all(len(block["agno"]["memories"]) == 1 for block in exported["subjects"])
    assert not any(user_id in json.dumps(exported) for user_id in stranger)


def test_exportacao_que_falha_num_id_nao_entrega_arquivo_parcial(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import data_subjects

    user_ids = _person()
    real = data_subjects.build_export

    def build(user_id: str) -> dict[str, Any]:
        if user_id == user_ids[1]:
            raise RuntimeError("falhou")
        return real(user_id)

    monkeypatch.setattr(data_subjects, "build_export", build)
    row = _row(api, _create(api, "export", user_ids).json()["id"])
    assert row["status"] == "failed" and row["can_retry"]
    assert {subject["subject"] for subject in row["subjects"]} == {None}
    assert api.get(f"{REQUESTS}/{row['id']}/download", headers=_owner()).status_code == 409


def test_apagar_um_id_derruba_o_arquivo_que_tambem_e_dele(api: TestClient) -> None:
    user_ids = _person()
    export_id = _create(api, "export", user_ids).json()["id"]
    assert _create(api, "erase", [user_ids[2]]).status_code == 202
    row = _row(api, export_id)
    assert row["status"] == "expired"
    assert {subject["subject"] for subject in row["subjects"]} == {None}
    assert api.get(f"{REQUESTS}/{export_id}/download", headers=_owner()).status_code == 409


# --- falha parcial e pedido refeito ---


def test_falha_num_id_nao_vira_sucesso_e_refazer_cobre_so_o_que_falta(
    api: TestClient, broken_erase: dict[str, Any]
) -> None:
    user_ids = _person()
    broken_erase["broken"] = {user_ids[1]}
    first_id = _create(api, "erase", user_ids).json()["id"]
    first = _row(api, first_id)
    assert first["status"] == "failed" and "1 de 3" in first["error"]
    assert [subject["status"] for subject in first["subjects"]] == ["done", "failed", "done"]
    assert [_memories(user_id) for user_id in user_ids] == [0, 1, 0]
    # sem todos os ids apagados não há o que comprovar
    assert api.get(f"{REQUESTS}/{first_id}/receipt", headers=_owner()).status_code == 409

    due_at = datetime.now(UTC) + timedelta(days=3)
    _change(first_id, due_at=due_at)
    broken_erase.update(broken=set(), tried=[])
    # dado novo de quem já saiu não faz parte do que falta
    _remember(user_ids[0])
    # um clique, sem corpo: o id vem do dado que a exclusão deixou
    answer = api.post(f"{REQUESTS}/{first_id}/retry", headers=_owner())
    assert answer.status_code == 202, answer.text
    assert broken_erase["tried"] == [user_ids[1]]

    second = _row(api, answer.json()["id"])
    assert second["status"] == "done" and second["retry_of_id"] == first_id
    assert datetime.fromisoformat(second["due_at"]) == due_at
    assert [subject["status"] for subject in second["subjects"]] == ["done"] * 3
    by_hash = {subject["subject_hash"]: subject for subject in second["subjects"]}
    done_before = first["subjects"][0]
    assert by_hash[done_before["subject_hash"]]["finished_at"] == done_before["finished_at"]
    # o histórico continua, com a ligação e sem outro botão
    first = _row(api, first_id)
    assert first["status"] == "failed" and first["retried_by_id"] == second["id"]
    assert first["can_retry"] is False
    assert not any(user_id in json.dumps([first, second]) for user_id in user_ids)


def test_dois_cliques_criam_um_pedido_so(api: TestClient, broken_erase: dict[str, Any]) -> None:
    [user_id, *_] = _person()
    broken_erase["broken"] = {user_id}
    first_id = _create(api, "erase", [user_id]).json()["id"]
    broken_erase.update(broken=set(), tried=[])
    with ThreadPoolExecutor(max_workers=4) as executor:
        answers = list(
            executor.map(
                lambda _: api.post(f"{REQUESTS}/{first_id}/retry", headers=_owner()), range(4)
            )
        )
    assert {answer.status_code for answer in answers} == {202}
    assert len({answer.json()["id"] for answer in answers}) == 1
    assert broken_erase["tried"] == [user_id]


def test_exportacao_vencida_e_refeita_sem_digitar_o_id(api: TestClient) -> None:
    user_ids = _person()
    first_id = _create(api, "export", user_ids).json()["id"]
    not_yet = api.post(f"{REQUESTS}/{first_id}/retry", headers=_owner())
    assert not_yet.status_code == 409
    _change(first_id, expires_at=datetime.now(UTC) - timedelta(minutes=1))
    again = api.post(f"{REQUESTS}/{first_id}/retry", headers=_owner())
    assert again.status_code == 202, again.text
    row = _row(api, again.json()["id"])
    assert row["status"] == "done" and row["retry_of_id"] == first_id
    assert [subject["subject"] for subject in row["subjects"]] == user_ids
    assert row["due_at"] == _row(api, first_id)["due_at"]


def test_id_que_ninguem_mais_tem_e_pedido_e_conferido(api: TestClient) -> None:
    ghost = f"pessoa-{uuid4().hex}@exemplo.com"
    first_id = _create(api, "export", [ghost]).json()["id"]
    _change(first_id, expires_at=datetime.now(UTC) - timedelta(minutes=1))
    url = f"{REQUESTS}/{first_id}/retry"
    lost = api.post(url, headers=_owner())
    assert lost.status_code == 422 and "Informe o id" in lost.json()["detail"]
    # o id de outra pessoa não serve: o pedido refeito é do mesmo titular
    wrong = api.post(url, json={"user_ids": ["outra@exemplo.com"]}, headers=_owner())
    assert wrong.status_code == 422
    right = api.post(url, json={"user_ids": [ghost]}, headers=_owner())
    assert right.status_code == 202 and right.json()["retry_of_id"] == first_id


def test_pedido_interrompido_guarda_o_que_ja_saiu(api: TestClient) -> None:
    from app.data_subjects import check_requests, subject_hash
    from app.db import get_engine
    from app.models.data_subject import DataSubjectRequest, DataSubjectRequestItem

    def interrupted(*states: str) -> DataSubjectRequest:
        return DataSubjectRequest(
            kind="erase",
            status="running",
            requested_by="owner",
            created_at=datetime.now(UTC) - timedelta(hours=2),
            items=[
                DataSubjectRequestItem(
                    subject_hash=subject_hash(uuid4().hex),
                    position=position,
                    status=status,
                    counts={"memories": 1} if status == "done" else None,
                )
                for position, status in enumerate(states)
            ],
        )

    with Session(get_engine()) as session:
        half, whole = interrupted("done", "running"), interrupted("done", "done")
        session.add_all([half, whole])
        session.commit()
        check_requests(session, datetime.now(UTC))
        assert half.status == "failed"
        assert [item.status for item in half.items] == ["done", "failed"]
        # caiu depois do último id e antes de fechar: está feito, e o comprovante sai
        assert whole.status == "done"
        whole_id = whole.id
    assert api.get(f"{REQUESTS}/{whole_id}/receipt", headers=_owner()).status_code == 200


def test_aviso_de_prazo_conta_o_id_que_ninguem_refez(
    api: TestClient, broken_erase: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.alerts as alerts
    from app.data_subjects import DATA_SUBJECT_DUE, check_requests
    from app.db import get_engine

    monkeypatch.setattr(alerts, "destinations_for", lambda session, event: [object()])
    texts: list[str] = []
    monkeypatch.setattr(alerts, "broadcast", lambda *args: texts.append(args[-1]) or 1)
    user_ids = _person()
    broken_erase["broken"] = set(user_ids[:2])
    request_id = _create(api, "erase", user_ids).json()["id"]
    _change(request_id, due_at=datetime.now(UTC) + timedelta(days=1))
    # um pedido novo só para um dos dois que falharam não responde pelo outro
    broken_erase["broken"] = set()
    _create(api, "erase", [user_ids[0]])
    with Session(get_engine()) as session:
        due = {
            str(row)
            for row, event in check_requests(session, datetime.now(UTC))
            if event == DATA_SUBJECT_DUE
        }
    assert request_id in due
    assert not any(user_id in " ".join(texts) for user_id in user_ids)


# --- quem pede só pelos próprios ids ---


def test_token_nao_ganha_acesso_pela_lista(api: TestClient, broken_erase: dict[str, Any]) -> None:
    shop, shop_id = _token_and_subject(api, f"loja {uuid4().hex[:6]}", True)
    bank, bank_id = _token_and_subject(api, f"banco {uuid4().hex[:6]}", True)
    ana, bruno = f"{shop_id}:ana", f"{shop_id}:bruno"
    as_ana = {**shop, "X-Automata-End-User": "ana"}
    for foreign in (bank_id, f"{bank_id}:ana", str(uuid4()), "whatsapp:5511999990000"):
        assert _create(api, "export", [shop_id, foreign], headers=shop).status_code == 403
        assert _create(api, "erase", [ana, foreign], headers=shop).status_code == 403
        inventory = api.post(
            "/api/v1/data-subjects/inventory", json={"user_ids": [ana, foreign]}, headers=shop
        )
        assert inventory.status_code == 403
    # chamada em nome da ana não leva o bruno junto
    assert _create(api, "export", [ana, bruno], headers=as_ana).status_code == 403

    for user_id in (ana, bruno):
        _remember(user_id)
    both = _create(api, "export", [ana, bruno], headers=shop).json()["id"]
    broken_erase["broken"] = {bruno}
    failed = _create(api, "erase", [bruno], headers=shop).json()["id"]
    erased = _create(api, "erase", [shop_id, ana], headers=shop).json()["id"]
    paths = [f"{both}/download", f"{erased}/receipt"]
    # sem o cabeçalho, a integração vê o pedido com ids só dela
    assert {both, erased} <= {row["id"] for row in api.get(REQUESTS, headers=shop).json()}
    assert api.get(f"{REQUESTS}/{erased}/receipt", headers=shop).status_code == 200
    for headers in (bank, as_ana):
        assert not {both, erased, failed} & {
            row["id"] for row in api.get(REQUESTS, headers=headers).json()
        }
        assert {api.get(f"{REQUESTS}/{path}", headers=headers).status_code for path in paths} == {
            404
        }
        assert api.post(f"{REQUESTS}/{failed}/retry", headers=headers).status_code == 404


def test_proprio_usuario_refaz_e_baixa_so_o_dele(
    api: TestClient, broken_erase: dict[str, Any]
) -> None:
    from app.auth import issue_token
    from app.db import get_engine
    from app.models.user import User, UserRole
    from app.schemas.user import ROLE_SCOPES

    people = {}
    with Session(get_engine()) as session:
        for name in ("dora", "enzo"):
            user_id = uuid4()
            email = f"{name}-{user_id.hex[:6]}@exemplo.com"
            session.add(User(id=user_id, email=email, hashed_password="x", role=UserRole.viewer))
            headers = _bearer(issue_token(str(user_id), ROLE_SCOPES[UserRole.viewer]))
            people[name] = (str(user_id), email, headers)
        session.commit()
    dora_id, email, dora = people["dora"]
    enzo = people["enzo"][2]
    broken_erase["broken"] = {dora_id}
    mine = "/api/v1/me/data/requests"
    failed_id = api.post("/api/v1/me/data/erase", json={"confirm": email}, headers=dora).json()[
        "id"
    ]
    assert api.post(f"{mine}/{failed_id}/retry", headers=enzo).status_code == 404
    # não há dado com o id: ele vem da sessão de quem pede
    first = api.post(f"{mine}/{failed_id}/retry", headers=dora)
    assert first.status_code == 202
    broken_erase["broken"] = set()
    # refeito pelo owner, o pedido continua sendo da pessoa
    redone = api.post(f"{REQUESTS}/{first.json()['id']}/retry", headers=_owner())
    assert redone.status_code == 202, redone.text
    rows = {row["id"]: row for row in api.get(mine, headers=dora).json()}
    assert rows[redone.json()["id"]]["status"] == "done"
    receipt = f"{mine}/{redone.json()['id']}/receipt"
    assert api.get(receipt, headers=enzo).status_code == 404
    document = api.get(receipt, headers=dora)
    assert document.status_code == 200
    assert "O próprio titular" in document.text and dora_id not in document.text
    assert email not in document.text
    assert f"Pedido original</th><td>{failed_id}" in document.text


# --- comprovante ---


def test_comprovante_e_estavel_confere_com_o_hash_e_nao_tem_o_id(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_ids = _person()
    request_id = _create(api, "erase", user_ids).json()["id"]
    url = f"{REQUESTS}/{request_id}/receipt"
    first = api.get(url, headers=_owner())
    assert first.status_code == 200
    assert first.headers["content-type"] == "text/html; charset=utf-8"
    assert first.headers["content-disposition"].startswith("attachment")
    row = _row(api, request_id)
    assert hashlib.sha256(first.content).hexdigest() == row["receipt_sha256"]
    for expected in (
        request_id,
        *(subject["pseudonym"] for subject in row["subjects"]),
        "Prazo de resposta",
        "Memórias",
        "Backups do banco",
        "Provedores de modelo",
        "Trilha de auditoria",
        "dev",
    ):
        assert expected in first.text, expected
    for user_id in user_ids:
        assert user_id.rpartition(":")[2] not in first.text

    # versão e configuração novas não mudam o que já foi emitido
    monkeypatch.setenv("AUTOMATA_VERSION", "9.9.9")
    monkeypatch.setenv("AUDIT_RETENTION_DAYS", "7")
    get_settings.cache_clear()
    assert api.get(url, headers=_owner()).content == first.content
    monkeypatch.undo()
    get_settings.cache_clear()

    _change(request_id, receipt=first.text.replace("Memórias", "Nada"))
    assert api.get(url, headers=_owner()).status_code == 409


def test_toda_contagem_da_exclusao_tem_rotulo_no_comprovante(api: TestClient) -> None:
    from app.data_subjects import erase
    from app.erasure_receipt import ANONYMIZED_LABELS, ERASED_LABELS

    assert set(erase(f"pessoa-{uuid4().hex}")) == set(ERASED_LABELS) | set(ANONYMIZED_LABELS)


def test_exportacao_nao_tem_comprovante(api: TestClient) -> None:
    request_id = _create(api, "export", _person()).json()["id"]
    assert api.get(f"{REQUESTS}/{request_id}/receipt", headers=_owner()).status_code == 404


def test_trilha_registra_refazer_e_baixar_sem_o_id(
    api: TestClient, broken_erase: dict[str, Any]
) -> None:
    from app.data_subjects import pseudonym
    from app.db import get_engine
    from app.models.audit import AuditEvent

    user_ids = _person()
    broken_erase["broken"] = {user_ids[0]}
    first_id = _create(api, "erase", user_ids).json()["id"]
    broken_erase["broken"] = set()
    second_id = api.post(f"{REQUESTS}/{first_id}/retry", headers=_owner()).json()["id"]
    for _ in range(2):
        api.get(f"{REQUESTS}/{second_id}/receipt", headers=_owner()).raise_for_status()
    export_id = _create(api, "export", user_ids).json()["id"]
    api.get(f"{REQUESTS}/{export_id}/download", headers=_owner()).raise_for_status()

    with Session(get_engine()) as session:
        events = session.scalars(select(AuditEvent)).all()
        mine = [
            event
            for event in events
            if (event.params or {}).get("request_id") in {first_id, second_id, export_id}
        ]
        recorded = [event.action.rsplit("/", 1)[1] for event in mine]
        # cada download conta, mesmo repetido em seguida
        assert sorted(recorded) == ["download", "receipt", "receipt", "retry"]
        aliases = {pseudonym(user_id) for user_id in user_ids}
        assert all(set((event.detail or {})["subjects"]) == aliases for event in mine)
        everything = json.dumps([[event.params, event.detail, event.action] for event in events])
    assert not any(user_id in everything for user_id in user_ids)


# --- pedidos anteriores à migração ---


def test_pedido_antigo_continua_funcionando_depois_da_migracao(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.data_subjects import subject_hash

    old_user = "antigo@exemplo.com"
    digest = subject_hash(old_user)
    done_id, failed_id, export_id = (str(uuid4()) for _ in range(3))
    insert = text(
        "INSERT INTO data_subject_request (id, kind, subject, subject_hash, status, "
        "requested_by, source, counts, finished_at) VALUES (:id, :kind, :subject, :digest, "
        ":status, 'owner', 'panel', CAST(:counts AS jsonb), now())"
    )
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        monkeypatch.setenv("DATABASE_URL", url)
        get_settings.cache_clear()
        config = Config("alembic.ini")
        command.upgrade(config, "0088")
        engine = create_engine(url)
        common = {"digest": digest, "subject": None, "counts": None}
        with engine.begin() as conn:
            conn.execute(
                insert,
                [
                    {
                        **common,
                        "id": done_id,
                        "kind": "erase",
                        "status": "done",
                        "counts": '{"memories": 4}',
                    },
                    {**common, "id": failed_id, "kind": "erase", "status": "failed"},
                    {
                        **common,
                        "id": export_id,
                        "kind": "export",
                        "status": "done",
                        "subject": old_user,
                    },
                ],
            )
        command.upgrade(config, "head")
        from app.main import create_app

        with TestClient(
            create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)
        ) as old_api:
            rows = {row["id"]: row for row in old_api.get(REQUESTS).json()}
            assert rows[export_id]["subject"] == old_user
            assert {row["subject_hash"] for row in rows.values()} == {digest}
            assert rows[done_id]["counts"] == {"memories": 4}
            # concluído antes de existir comprovante: sai no primeiro download, e não muda mais
            receipt = old_api.get(f"{REQUESTS}/{done_id}/receipt")
            assert receipt.status_code == 200 and "<td class='n'>4</td>" in receipt.text
            assert old_api.get(f"{REQUESTS}/{done_id}/receipt").content == receipt.content
            _remember(old_user)
            again = old_api.post(f"{REQUESTS}/{failed_id}/retry")
            assert again.status_code == 202, again.text
            assert _memories(old_user) == 0
        command.downgrade(config, "0088")
        with engine.connect() as conn:
            kept = conn.execute(
                text("SELECT subject_hash FROM data_subject_request WHERE id = :id"),
                {"id": done_id},
            ).scalar_one()
        assert kept == digest
        engine.dispose()
    get_settings.cache_clear()
