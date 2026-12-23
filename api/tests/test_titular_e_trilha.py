"""Exclusão do titular, retenção e trilha: o que falhava com volume, conta ativa e SSO."""

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import Column, MetaData, String, Table, func, select, text
from sqlalchemy.orm import Session, undefer
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings

# o protocolo do Postgres aceita no máximo 65535 parâmetros num comando
ABOVE_PARAMETER_LIMIT = 70_000
# conta que só existe no container do teste
_SENHA = "Senha-Forte-2026"


def _key_pair() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public_pem = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return private_pem, public_pem


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    private_pem, public_pem = _key_pair()
    with PostgresContainer("pgvector/pgvector:pg17") as postgres:
        patch = pytest.MonkeyPatch()
        patch.setenv("DATABASE_URL", postgres.get_connection_url().replace("psycopg2", "psycopg"))
        patch.setenv("JWT_PRIVATE_KEY", private_pem)
        patch.setenv("JWT_PUBLIC_KEY", public_pem)
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        from app.main import create_app

        with TestClient(
            create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=False)
        ) as test_client:
            yield test_client
        patch.undo()
        get_settings.cache_clear()


def _owner() -> dict[str, str]:
    from app.auth import issue_token

    return {"Authorization": f"Bearer {issue_token('owner', ['agent_os:admin'])}"}


def _record(actor: str | None, **overrides: Any) -> str:
    """Grava uma linha na trilha e devolve o request_id dela."""
    from app.audit import record

    request_id = uuid4().hex
    values: dict[str, Any] = {
        "actor": actor,
        "action": "PATCH /api/v1/users/{user_id}",
        "params": {},
        "status_code": 200,
        "ip": "203.0.113.7",
        "request_id": request_id,
        "detail": None,
    }
    record(**{**values, **overrides})
    return request_id


def _event(request_id: str) -> Any:
    from app.db import get_engine
    from app.models.audit import AuditEvent

    with Session(get_engine()) as session:
        return session.scalar(select(AuditEvent).where(AuditEvent.request_id == request_id))


def test_apagar_e_contar_acima_do_limite_de_parametros_do_postgres(client: TestClient) -> None:
    from app import data_subjects, retention
    from app.db import get_engine
    from app.integration_sessions import forget_integration_sessions

    session_ids = [f"sessao-{index}" for index in range(ABOVE_PARAMETER_LIMIT)]
    table = Table("volume_de_teste", MetaData(), Column("session_id", String))
    with get_engine().begin() as conn:
        table.create(conn)
        conn.execute(
            table.insert().from_select(
                ["session_id"],
                select(func.concat("sessao-", func.generate_series(0, ABOVE_PARAMETER_LIMIT - 1))),
            )
        )
        assert data_subjects._count_in(conn, table, "session_id", session_ids) == len(session_ids)
        assert len(data_subjects._rows(conn, table, "session_id", session_ids)) == len(session_ids)
        half = len(session_ids) // 2
        assert retention._delete_in(conn, table, "session_id", session_ids[:half]) == half
        assert data_subjects._delete(conn, table, "session_id", session_ids) == half
        forget_integration_sessions(conn, session_ids)
        table.drop(conn)


def test_conta_ativa_mantem_o_autor_na_trilha_e_a_removida_vira_pseudonimo(
    client: TestClient,
) -> None:
    from app.data_subjects import erase, pseudonym

    created = client.post(
        "/api/v1/users",
        json={"email": "ana@exemplo.com", "password": _SENHA, "role": "editor"},
        headers=_owner(),
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]
    request_id = _record(user_id)

    erase(user_id)
    assert (_event(request_id).actor, _event(request_id).ip) == (user_id, "203.0.113.7")

    client.patch(
        f"/api/v1/users/{user_id}", json={"is_active": False}, headers=_owner()
    ).raise_for_status()
    client.delete(f"/api/v1/users/{user_id}", headers=_owner()).raise_for_status()
    # remover a conta sem pedido de exclusão não mexe na trilha
    assert _event(request_id).actor == user_id
    erase(user_id)
    assert (_event(request_id).actor, _event(request_id).ip) == (pseudonym(user_id), None)


def test_conta_removida_depois_da_exclusao_perde_o_autor(client: TestClient) -> None:
    """Quem pediu a exclusão com a conta ativa não precisa pedir de novo ao sair."""
    from app.data_subjects import new_erase_request, pseudonym, run_erase
    from app.db import get_engine

    user_id = client.post(
        "/api/v1/users",
        json={"email": "bia@exemplo.com", "password": _SENHA, "role": "editor"},
        headers=_owner(),
    ).json()["id"]
    request_id = _record(user_id)
    with Session(get_engine()) as session:
        erase_id = new_erase_request(session, user_id, user_id, "self")
    run_erase(erase_id, user_id)
    assert _event(request_id).actor == user_id

    client.patch(
        f"/api/v1/users/{user_id}", json={"is_active": False}, headers=_owner()
    ).raise_for_status()
    client.delete(f"/api/v1/users/{user_id}", headers=_owner()).raise_for_status()
    assert _event(request_id).actor == pseudonym(user_id)


def test_exclusao_depois_da_conta_removida_tira_o_id_de_quem_pediu(client: TestClient) -> None:
    """O pedido que a própria pessoa fez guarda o id dela como autor, na lista do owner."""
    from app.data_subjects import erase, pseudonym

    user_id = str(uuid4())
    own_request = _subject_request(requested_by=user_id, source="self", status="expired")
    of_integration = _subject_request(requested_by="integration:loja", source="integration")
    erase(user_id)
    assert _load(own_request).requested_by == pseudonym(user_id)
    # o token segue existindo e lista os próprios pedidos por este campo
    erase("integration:loja")
    assert _load(of_integration).requested_by == "integration:loja"


def test_retencao_zero_guarda_a_trilha_sem_limite(client: TestClient) -> None:
    from app.audit import purge
    from app.db import get_engine

    request_id = _record("alguem")
    with Session(get_engine()) as session:
        assert purge(session, datetime.now(UTC) + timedelta(days=5000), days=0) == 0
    assert _event(request_id) is not None


def _subject_request(**values: Any) -> UUID:
    from app.db import get_engine
    from app.models.data_subject import DataSubjectRequest, DataSubjectRequestItem

    item = DataSubjectRequestItem(
        subject_hash=values.pop("subject_hash", uuid4().hex * 2),
        subject=values.pop("subject", None),
        status=values.get("status", "pending"),
    )
    defaults: dict[str, Any] = {
        "kind": "export",
        "items": [item],
        "requested_by": "owner",
        "source": "panel",
    }
    with Session(get_engine()) as session:
        request = DataSubjectRequest(**{**defaults, **values})
        session.add(request)
        session.commit()
        return request.id


def _load(request_id: UUID) -> Any:
    from app.db import get_engine
    from app.models.data_subject import DataSubjectRequest

    with Session(get_engine()) as session:
        # o arquivo é coluna adiada: precisa vir antes de a sessão fechar
        return session.get(
            DataSubjectRequest, request_id, options=[undefer(DataSubjectRequest.result)]
        )


def test_poller_expira_o_arquivo_e_limpa_o_id_da_exportacao_interrompida(
    client: TestClient,
) -> None:
    from app.data_subjects import check_requests
    from app.db import get_engine

    now = datetime.now(UTC)
    ready = _subject_request(
        subject="ana@exemplo.com",
        status="done",
        result=b"arquivo",
        expires_at=now - timedelta(minutes=1),
    )
    interrupted = _subject_request(
        subject="bia@exemplo.com", status="running", created_at=now - timedelta(hours=2)
    )
    with Session(get_engine()) as session:
        check_requests(session, now)
    assert (_load(ready).status, _load(ready).result, _load(ready).items[0].subject) == (
        "expired",
        None,
        None,
    )
    assert (_load(interrupted).status, _load(interrupted).items[0].subject) == ("failed", None)


def test_falha_sem_novo_pedido_avisa_perto_do_prazo(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.alerts as alerts
    from app.data_subjects import DATA_SUBJECT_DUE, check_requests
    from app.db import get_engine

    monkeypatch.setattr(alerts, "destinations_for", lambda session, event: [object()])
    monkeypatch.setattr(alerts, "broadcast", lambda *args: 1)
    now = datetime.now(UTC)
    due_soon = now + timedelta(days=1)
    unanswered = _subject_request(
        kind="erase", subject_hash="1" * 64, status="failed", due_at=due_soon
    )
    remade = _subject_request(kind="erase", subject_hash="2" * 64, status="failed", due_at=due_soon)
    _subject_request(
        kind="erase",
        subject_hash="2" * 64,
        status="done",
        due_at=due_soon,
        created_at=now + timedelta(seconds=1),
    )
    with Session(get_engine()) as session:
        due = {row for row, event in check_requests(session, now) if event == DATA_SUBJECT_DUE}
    assert unanswered in due
    # o pedido refeito já respondeu ao titular
    assert remade not in due


def test_link_de_senha_sai_depois_da_resposta(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O envio pelo SMTP dentro da requisição denunciava, pela demora, que a conta existe."""
    from fastapi import BackgroundTasks

    import app.mailer as mailer

    monkeypatch.setenv("PUBLIC_URL", "https://painel.exemplo.com")
    get_settings.cache_clear()
    client.post(
        "/api/v1/users",
        json={"email": "caio@exemplo.com", "password": _SENHA, "role": "viewer"},
        headers=_owner(),
    ).raise_for_status()
    sent: list[str] = []
    scheduled: list[str] = []
    real_add_task = BackgroundTasks.add_task

    def add_task(self: BackgroundTasks, func: Any, *args: Any, **kwargs: Any) -> None:
        assert sent == []
        scheduled.append(func.__name__)
        real_add_task(self, func, *args, **kwargs)

    monkeypatch.setattr(BackgroundTasks, "add_task", add_task)
    monkeypatch.setattr(mailer, "configured", lambda: True)
    monkeypatch.setattr(mailer, "send", lambda to, *_: sent.extend(to) or mailer.SENT)
    for email in ("caio@exemplo.com", "ninguem@exemplo.com"):
        response = client.post("/api/v1/auth/password/forgot", json={"email": email})
        assert response.status_code == 202
        # com ou sem conta, o mesmo trabalho fica para depois
        assert len(scheduled) == 1
        scheduled.clear()
        if email == "caio@exemplo.com":
            assert sent == ["caio@exemplo.com"]
            sent.clear()
    assert sent == []


def test_envio_do_link_de_senha_nao_segura_transacao(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Com o SMTP lento, cada pedido prendia uma conexão do pool até o envio terminar."""
    import app.mailer as mailer
    from app.db import get_engine

    monkeypatch.setenv("PUBLIC_URL", "https://painel.exemplo.com")
    get_settings.cache_clear()
    client.post(
        "/api/v1/users",
        json={"email": "davi@exemplo.com", "password": _SENHA, "role": "viewer"},
        headers=_owner(),
    ).raise_for_status()
    idle_in_transaction: list[int] = []

    def send(*_: object) -> str:
        with get_engine().connect() as conn:
            query = (
                "SELECT count(*) FROM pg_stat_activity WHERE state = 'idle in transaction'"
                " AND pid <> pg_backend_pid() AND query ILIKE '%user_account%'"
            )
            idle_in_transaction.append(int(conn.execute(text(query)).scalar_one()))
        return mailer.SENT

    monkeypatch.setattr(mailer, "configured", lambda: True)
    monkeypatch.setattr(mailer, "send", send)
    client.post("/api/v1/auth/password/forgot", json={"email": "davi@exemplo.com"})
    assert idle_in_transaction == [0]


def test_sso_recusado_entra_na_trilha(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app import oidc
    from app.db import get_engine
    from app.models.audit import AuditEvent

    monkeypatch.setattr(oidc, "enabled", lambda: True)

    def refuse(*args: object) -> None:
        raise oidc.OidcError("Link de login vencido")

    monkeypatch.setattr(oidc, "finish", refuse)
    response = client.post(
        "/api/v1/auth/oidc/callback",
        json={"code": "x", "state": "y", "browser_key": "k" * 32},
    )
    assert response.status_code == 401
    with Session(get_engine()) as session:
        rows = session.scalars(
            select(AuditEvent).where(AuditEvent.action == "POST /api/v1/auth/login")
        ).all()
    [refused] = [row for row in rows if (row.detail or {}).get("via") == "sso"]
    assert (refused.status_code, refused.actor) == (401, None)
    assert (refused.detail or {})["reason"] == "provider"
