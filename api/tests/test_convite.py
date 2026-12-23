"""Convite por link de uso único (ADR-0058)."""

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.test_sessoes import _bearer, _claims, _db, _keys, _owner

SENHA = "MinhaSenha98765"
CONVITES = "/api/v1/users/invites"
ACEITE = "/api/v1/auth/invite/accept"


@pytest.fixture(autouse=True)
def _limite_zerado_por_teste(client: TestClient) -> None:
    from app.rate_limit import MemoryRateLimiter

    client.app.state.rate_limiter = MemoryRateLimiter(limit=1000)  # type: ignore[attr-defined]


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    priv, pub = _keys()
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        patch = pytest.MonkeyPatch()
        patch.delenv("SMTP_HOST", raising=False)
        for name, value in {
            "DATABASE_URL": pg.get_connection_url().replace("psycopg2", "psycopg"),
            "JWT_PRIVATE_KEY": priv,
            "JWT_PUBLIC_KEY": pub,
            "DEMO_REPLAY": "true",
            "PUBLIC_URL": "https://painel.exemplo.com",
        }.items():
            patch.setenv(name, value)
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        from app.main import create_app

        with TestClient(
            create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=False)
        ) as test_client:
            yield test_client
        patch.undo()
        get_settings.cache_clear()


def _email() -> str:
    return f"convidada-{uuid4().hex[:8]}@exemplo.com"


def _convidar(client: TestClient, email: str, role: str = "editor") -> dict[str, Any]:
    resp = client.post(CONVITES, json={"email": email, "role": role}, headers=_owner())
    assert resp.status_code == 201, resp.text
    body: dict[str, Any] = resp.json()
    return body


def _segredo(link: str) -> str:
    base, _, token = link.partition("#token=")
    assert base == "https://painel.exemplo.com/convite" and token
    return token


def _aceitar(client: TestClient, token: str, senha: str = SENHA) -> Any:
    return client.post(ACEITE, json={"token": token, "new_password": senha})


def test_convite_vira_conta_com_o_papel_do_convite(client: TestClient) -> None:
    from app.models.user import User, UserInvite

    email = _email()
    convite = _convidar(client, email.upper(), "viewer")
    assert convite["email"] == email and convite["email_sent"] is False
    validade = datetime.fromisoformat(convite["expires_at"]) - datetime.now(UTC)
    assert timedelta(hours=71) < validade <= timedelta(hours=72)
    token = _segredo(convite["link"])
    with _db() as session:
        row = session.get(UserInvite, UUID(convite["id"]))
        assert row is not None and row.token_hash != token and len(row.token_hash) == 64
        # a conta só nasce no aceite
        assert session.scalar(select(User).where(User.email == email)) is None
    # a lista nunca devolve o link de novo
    [pendente] = client.get(CONVITES, headers=_owner()).json()
    assert pendente["email"] == email and pendente["expired"] is False and "link" not in pendente

    resp = client.post(
        ACEITE, json={"token": token, "new_password": SENHA, "role": "owner", "email": "x@y.com"}
    )
    assert resp.status_code == 200, resp.text
    sessao = resp.json()["access_token"]
    me = client.get("/api/v1/me", headers=_bearer(sessao)).json()
    assert me["email"] == email and me["role"] == "viewer"
    assert _claims(sessao)["sid"]
    assert client.get(CONVITES, headers=_owner()).json() == []
    login = client.post("/api/v1/auth/login", json={"email": email, "password": SENHA})
    assert login.status_code == 200 and login.json()["must_change_password"] is False


def test_link_vale_uma_vez_mesmo_com_dois_aceites_juntos(client: TestClient) -> None:
    from app.models.user import User

    email = _email()
    token = _segredo(_convidar(client, email)["link"])
    with ThreadPoolExecutor(2) as pool:
        respostas = list(pool.map(lambda _: _aceitar(client, token), range(2)))
    assert sorted(resp.status_code for resp in respostas) == [200, 400]
    assert _aceitar(client, token).status_code == 400
    with _db() as session:
        assert len(session.scalars(select(User).where(User.email == email)).all()) == 1


def test_toda_recusa_do_link_responde_igual(client: TestClient) -> None:
    from app.models.user import User, UserInvite, UserRole

    vencido = _convidar(client, _email())
    cancelado = _convidar(client, _email())
    com_conta = _convidar(client, _email())
    with _db() as session:
        session.execute(
            update(UserInvite)
            .where(UserInvite.id == UUID(vencido["id"]))
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        session.add(User(email=com_conta["email"], hashed_password="x", role=UserRole.viewer))
        session.commit()
    resp = client.delete(f"{CONVITES}/{cancelado['id']}", headers=_owner())
    assert resp.status_code == 204
    respostas = [
        _aceitar(client, _segredo(vencido["link"])),
        _aceitar(client, _segredo(cancelado["link"])),
        _aceitar(client, _segredo(com_conta["link"])),
        _aceitar(client, "a" * 43),
    ]
    assert {resp.status_code for resp in respostas} == {400}
    assert len({resp.text for resp in respostas}) == 1
    # a senha da conta que já existia não mudou
    with _db() as session:
        conta = session.scalar(select(User).where(User.email == com_conta["email"]))
        assert conta is not None and conta.hashed_password == "x"
        session.execute(delete(User).where(User.id == conta.id))
        session.commit()


def test_reenviar_derruba_o_link_anterior(client: TestClient) -> None:
    from app.models.user import UserInvite

    convite = _convidar(client, _email())
    with _db() as session:
        session.execute(
            update(UserInvite)
            .where(UserInvite.id == UUID(convite["id"]))
            .values(expires_at=datetime.now(UTC) - timedelta(hours=1))
        )
        session.commit()
    vencidos = [row for row in client.get(CONVITES, headers=_owner()).json() if row["expired"]]
    assert convite["id"] in {row["id"] for row in vencidos}
    resp = client.post(f"{CONVITES}/{convite['id']}/resend", headers=_owner())
    assert resp.status_code == 200 and resp.json()["expired"] is False
    novo = resp.json()["link"]
    assert _aceitar(client, _segredo(convite["link"])).status_code == 400
    assert _aceitar(client, _segredo(novo)).status_code == 200
    resp = client.post(f"{CONVITES}/{convite['id']}/resend", headers=_owner())
    assert resp.status_code == 404


def test_email_ja_cadastrado_ou_convidado(client: TestClient) -> None:
    email = _email()
    convite = _convidar(client, email)
    repetido = client.post(
        CONVITES, json={"email": email.title(), "role": "viewer"}, headers=_owner()
    )
    assert repetido.status_code == 409
    _aceitar(client, _segredo(convite["link"])).raise_for_status()
    com_conta = client.post(
        CONVITES, json={"email": email.upper(), "role": "viewer"}, headers=_owner()
    )
    assert com_conta.status_code == 409


def test_politica_de_senha_nao_gasta_o_link(client: TestClient) -> None:
    token = _segredo(_convidar(client, _email())["link"])
    for fraca in ("Curta1", "semmaiuscula12345", "SemDigitoNenhum"):
        assert _aceitar(client, token, fraca).status_code == 422
    assert _aceitar(client, token).status_code == 200


def test_so_owner_convida(client: TestClient) -> None:
    from app.auth import issue_token

    editor = _bearer(issue_token("editor", ["configs:write"]))
    alvo = f"{CONVITES}/{uuid4()}"
    for method, path in (
        ("GET", CONVITES),
        ("POST", CONVITES),
        ("POST", f"{alvo}/resend"),
        ("DELETE", alvo),
    ):
        resp = client.request(
            method, path, json={"email": _email(), "role": "owner"}, headers=editor
        )
        assert resp.status_code == 403, path


def _limite(monkeypatch: pytest.MonkeyPatch, assentos: int) -> None:
    monkeypatch.setenv("PLAN_MAX_USERS", str(assentos))
    get_settings.cache_clear()


def _ocupados() -> int:
    from sqlalchemy import func

    from app.models.user import User, UserInvite

    with _db() as session:
        session.execute(delete(UserInvite))
        session.commit()
        return int(session.scalar(select(func.count()).select_from(User)) or 0)


def test_convite_ocupa_assento(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.models.user import UserInvite

    _limite(monkeypatch, _ocupados() + 1)
    convite = _convidar(client, _email())
    novo = {"email": _email(), "role": "viewer"}
    assert client.post(CONVITES, json=novo, headers=_owner()).status_code == 409
    com_senha = client.post("/api/v1/users", json=novo | {"password": SENHA}, headers=_owner())
    assert com_senha.status_code == 409
    # o próprio convite não conta contra ele mesmo no reenvio
    assert client.post(f"{CONVITES}/{convite['id']}/resend", headers=_owner()).is_success
    # vencido, devolve o assento; reenviar disputa de novo
    with _db() as session:
        session.execute(update(UserInvite).values(expires_at=datetime.now(UTC)))
        session.commit()
    ocupante = _convidar(client, novo["email"])
    resp = client.post(f"{CONVITES}/{convite['id']}/resend", headers=_owner())
    assert resp.status_code == 409
    assert _aceitar(client, _segredo(ocupante["link"])).status_code == 200


def test_aceite_confere_o_assento(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ocupados = _ocupados()
    token = _segredo(_convidar(client, _email())["link"])
    _limite(monkeypatch, ocupados)
    cheio = _aceitar(client, token)
    assert cheio.status_code == 409 and "assento" in cheio.json()["detail"]
    # o link continua valendo quando abrir vaga
    _limite(monkeypatch, ocupados + 1)
    assert _aceitar(client, token).status_code == 200


def test_instancia_so_com_sso(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    token = _segredo(_convidar(client, _email())["link"])
    monkeypatch.setenv("PASSWORD_LOGIN", "false")
    get_settings.cache_clear()
    recusado = client.post(CONVITES, json={"email": _email(), "role": "editor"}, headers=_owner())
    assert recusado.status_code == 409 and "SSO" in recusado.json()["detail"]
    assert _aceitar(client, token).status_code == 403
    # a exceção é a mesma do login: o owner de emergência entra por senha
    assert _aceitar(client, _segredo(_convidar(client, _email(), "owner")["link"])).is_success


def test_conta_criada_por_outro_caminho_consome_o_convite(client: TestClient) -> None:
    from app.models.user import UserRole
    from app.repositories.user import UserRepository
    from app.services.user import UserService

    por_senha, por_sso = _convidar(client, _email()), _convidar(client, _email(), "owner")
    client.post(
        "/api/v1/users",
        json={"email": por_senha["email"], "password": SENHA, "role": "viewer"},
        headers=_owner(),
    ).raise_for_status()
    with _db() as session:
        user, _ = UserService(UserRepository(session)).sso_login(
            issuer="https://idp.exemplo.com",
            subject=uuid4().hex,
            email=por_sso["email"],
            email_verified=True,
            role=UserRole.viewer,
        )
        # o papel é o do provedor, não o do convite
        assert user.role == UserRole.viewer
        session.commit()
    pendentes = {row["id"] for row in client.get(CONVITES, headers=_owner()).json()}
    assert not pendentes & {por_senha["id"], por_sso["id"]}
    assert _aceitar(client, _segredo(por_senha["link"])).status_code == 400


def test_owner_rebaixado_perde_os_convites_que_mandou(client: TestClient) -> None:
    from app.auth import issue_token
    from app.models.user import User, UserRole

    with _db() as session:
        saindo = User(email=_email(), hashed_password="x", role=UserRole.owner)
        session.add_all([saindo, User(email=_email(), hashed_password="x", role=UserRole.owner)])
        session.commit()
        user_id = str(saindo.id)
    convite = client.post(
        CONVITES,
        json={"email": _email(), "role": "owner"},
        headers=_bearer(issue_token(user_id, ["agent_os:admin"])),
    ).json()
    client.patch(
        f"/api/v1/users/{user_id}", json={"is_active": False}, headers=_owner()
    ).raise_for_status()
    assert _aceitar(client, _segredo(convite["link"])).status_code == 400


def test_com_smtp_o_link_vai_so_por_email(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import mailer

    enviados: list[tuple[list[str], str]] = []
    status = mailer.SENT

    def smtp(to: list[str], subject: str, text: str) -> str:
        enviados.append((to, text))
        return status

    monkeypatch.setattr(mailer, "configured", lambda: True)
    monkeypatch.setattr(mailer, "send", smtp)
    convite = _convidar(client, _email())
    assert convite["email_sent"] is True and convite["link"] is None
    [(destino, texto)] = enviados
    assert destino == [convite["email"]] and "72 horas" in texto
    link = next(line for line in texto.splitlines() if line.startswith("https://"))
    assert _aceitar(client, _segredo(link)).status_code == 200
    # envio que falhou devolve o link para o owner copiar
    status = "falhou: SMTPServerDisconnected"
    falho = _convidar(client, _email())
    assert falho["email_sent"] is False and _segredo(falho["link"])


def test_limite_por_ip_no_aceite(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.routers import auth

    monkeypatch.setattr(auth, "known_client_ip", lambda request: "203.0.113.200")
    codes = [_aceitar(client, "b" * 43).status_code for _ in range(21)]
    assert codes[:20] == [400] * 20 and codes[20] == 429


def test_trilha_do_convite_sem_segredo_nem_email(client: TestClient) -> None:
    from app.models.audit import AuditEvent

    convite = _convidar(client, _email())
    token = _segredo(convite["link"])
    sessao = _aceitar(client, token).json()["access_token"]
    with _db() as session:
        rows = session.scalars(
            select(AuditEvent).where(AuditEvent.detail["invite_id"].astext == convite["id"])
        ).all()
        assert {row.action for row in rows} == {f"POST {CONVITES}", f"POST {ACEITE}"}
        aceite = next(row for row in rows if row.action == f"POST {ACEITE}")
        assert aceite.actor == _claims(sessao)["sub"]
        gravado = str([(row.params, row.detail) for row in rows])
        assert token not in gravado and convite["email"] not in gravado and SENHA not in gravado


def test_retencao_tira_convite_abandonado(client: TestClient) -> None:
    from app.models.user import UserInvite
    from app.user_sessions import purge

    antigo, recente = _convidar(client, _email()), _convidar(client, _email())
    agora = datetime.now(UTC)
    with _db() as session:
        for convite, dias in ((antigo, 31), (recente, 2)):
            session.execute(
                update(UserInvite)
                .where(UserInvite.id == UUID(convite["id"]))
                .values(expires_at=agora - timedelta(days=dias))
            )
        session.commit()
        purge(session, agora)
    with Session(session.bind) as session:
        assert session.get(UserInvite, UUID(antigo["id"])) is None
        assert session.get(UserInvite, UUID(recente["id"])) is not None
