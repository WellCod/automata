"""Renovação deslizante e sessões ativas (ADR-0058)."""

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings

SENHA = "Senha12345678"
SENHA_NOVA = "OutraSenha98765"
CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0 Safari/537.36"


def _keys() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()
    pub = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return priv, pub


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    priv, pub = _keys()
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        patch = pytest.MonkeyPatch()
        for name, value in {
            "DATABASE_URL": pg.get_connection_url().replace("psycopg2", "psycopg"),
            "JWT_PRIVATE_KEY": priv,
            "JWT_PUBLIC_KEY": pub,
            "DEMO_REPLAY": "true",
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


@pytest.fixture(autouse=True)
def _sem_limite_de_login(client: TestClient) -> None:
    from app.rate_limit import MemoryRateLimiter

    client.app.state.rate_limiter = MemoryRateLimiter(limit=1000)  # type: ignore[attr-defined]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _claims(token: str) -> dict[str, Any]:
    from app.auth import decode_token

    return decode_token(token)


def _db() -> Session:
    from app.db import get_engine

    return Session(get_engine())


def _owner() -> dict[str, str]:
    from app.auth import issue_token

    return _bearer(issue_token("owner", ["agent_os:admin"]))


def _conta(
    client: TestClient, role: str = "editor", *, provisoria: bool = False
) -> tuple[str, str]:
    """Conta nova; devolve id e e-mail."""
    from app.models.user import User

    email = f"pessoa-{uuid4().hex[:8]}@exemplo.com"
    created = client.post(
        "/api/v1/users", json={"email": email, "password": SENHA, "role": role}, headers=_owner()
    )
    created.raise_for_status()
    if not provisoria:
        with _db() as session:
            session.execute(
                update(User).where(User.email == email).values(must_change_password=False)
            )
            session.commit()
    return created.json()["id"], email


def _login(client: TestClient, email: str, senha: str = SENHA, **headers: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": senha},
        headers={"User-Agent": CHROME, **headers},
    )
    assert resp.status_code == 200, resp.text
    token: str = resp.json()["access_token"]
    return token


def _envelhecer(token: str, minutos: float) -> str:
    """Anda o relógio da sessão para trás e devolve o mesmo token como teria sido emitido."""
    from app.models.user import User, UserSession
    from app.user_sessions import current_token

    passado = timedelta(minutes=minutos)
    claims = _claims(token)
    with _db() as session:
        row = session.get(UserSession, UUID(claims["sid"]))
        assert row is not None
        row.started_at -= passado
        row.last_used_at -= passado
        row.token_issued_at -= passado
        row.expires_at -= passado
        session.flush()
        user = session.get(User, row.user_id)
        assert user is not None
        aged = current_token(user, row)
        session.commit()
    return aged


def _renovar(client: TestClient, token: str) -> Any:
    return client.post("/api/v1/auth/session/renew", headers=_bearer(token))


def _ok(client: TestClient, token: str) -> bool:
    return bool(client.get("/api/v1/me", headers=_bearer(token)).status_code == 200)


# --- renovação


def test_token_novo_ainda_nao_troca(client: TestClient) -> None:
    _, email = _conta(client)
    token = _login(client, email)
    resp = _renovar(client, token)
    assert resp.status_code == 200 and resp.json() == {"access_token": None}
    quase = _envelhecer(token, 39)
    assert _renovar(client, quase).json()["access_token"] is None


def test_troca_no_ultimo_terco_e_conserva_a_sessao(client: TestClient) -> None:
    _, email = _conta(client)
    antigo = _envelhecer(_login(client, email), 41)
    novo = _renovar(client, antigo).json()["access_token"]
    assert novo and novo != antigo
    antes, depois = _claims(antigo), _claims(novo)
    assert depois["sid"] == antes["sid"] and depois["jti"] != antes["jti"]
    assert depois["scopes"] == antes["scopes"]
    assert depois["exp"] - datetime.now(UTC).timestamp() > 3500
    assert _ok(client, novo)


def test_token_anterior_vale_60_segundos_em_toda_replica(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from time import time

    from app import integrations
    from app.integrations import RevokedTokens

    _, email = _conta(client)
    antigo = _envelhecer(_login(client, email), 41)
    novo = _renovar(client, antigo).json()["access_token"]
    jti, sub = _claims(antigo)["jti"], _claims(antigo)["sub"]
    iat = float(_claims(antigo)["iat"])

    # a réplica que não fez a troca carrega a lista uma vez e aplica o prazo sem reler
    outra_replica = RevokedTokens(ttl_seconds=600)
    neste_processo = client.app.state.revoked_tokens  # type: ignore[attr-defined]
    for cache in (outra_replica, neste_processo):
        assert not cache.is_revoked(jti, sub, iat)
    assert _ok(client, antigo)

    agora = time()
    monkeypatch.setattr(integrations, "time", lambda: agora + 55)
    for cache in (outra_replica, neste_processo):
        assert not cache.is_revoked(jti, sub, iat)
    monkeypatch.setattr(integrations, "time", lambda: agora + 61)
    for cache in (outra_replica, neste_processo):
        assert cache.is_revoked(jti, sub, iat)
        assert not cache.is_revoked(_claims(novo)["jti"], sub, float(_claims(novo)["iat"]))
    # o prazo é menor que o intervalo de recarga: nenhuma réplica fica sabendo tarde
    from app.user_sessions import GRACE

    assert RevokedTokens()._ttl < GRACE.total_seconds()


def test_varias_abas_ao_mesmo_tempo_recebem_o_mesmo_token(client: TestClient) -> None:
    from app.models.user import UserSession

    _, email = _conta(client)
    antigo = _envelhecer(_login(client, email), 45)
    with ThreadPoolExecutor(8) as pool:
        respostas = list(pool.map(lambda _: _renovar(client, antigo), range(8)))
    assert {resp.status_code for resp in respostas} == {200}
    tokens = {resp.json()["access_token"] for resp in respostas}
    assert len(tokens) == 1
    [novo] = tokens
    assert _ok(client, novo)
    # a aba atrasada, ainda na folga, também recebe o token vigente
    assert _renovar(client, antigo).json()["access_token"] == novo
    with _db() as session:
        row = session.get(UserSession, UUID(_claims(novo)["sid"]))
        assert row is not None and row.jti == _claims(novo)["jti"]


def test_token_anterior_fora_da_folga_nao_renova(client: TestClient) -> None:
    from app.models.revoked_token import RevokedToken
    from app.models.user import UserSession

    _, email = _conta(client)
    antigo = _envelhecer(_login(client, email), 45)
    _renovar(client, antigo).raise_for_status()
    passado = datetime.now(UTC) - timedelta(seconds=1)
    jti = _claims(antigo)["jti"]
    with _db() as session:
        session.execute(
            update(UserSession)
            .where(UserSession.previous_jti == jti)
            .values(previous_until=passado)
        )
        session.execute(
            update(RevokedToken).where(RevokedToken.jti == jti).values(revoked_at=passado)
        )
        session.commit()
    assert _renovar(client, antigo).status_code == 401


def test_doze_horas_desde_o_login_e_o_limite(client: TestClient) -> None:
    from app.models.user import UserSession

    _, email = _conta(client)
    token = _login(client, email)
    sid = UUID(_claims(token)["sid"])
    # 11 h 30 de sessão, com o token vigente a 10 minutos do fim
    with _db() as session:
        row = session.get(UserSession, sid)
        assert row is not None
        row.started_at -= timedelta(hours=10, minutes=40)
        inicio = row.started_at - timedelta(minutes=50)
        session.commit()
    velho = _envelhecer(token, 50)
    ultimo = _renovar(client, velho).json()["access_token"]
    assert abs(_claims(ultimo)["exp"] - (inicio + timedelta(hours=12)).timestamp()) <= 1
    # no limite não há o que ganhar: não emite outro token
    assert _renovar(client, ultimo).json()["access_token"] is None


def test_cliente_nao_muda_o_prazo(client: TestClient) -> None:
    import jwt

    _, email = _conta(client)
    token = _login(client, email)
    claims = _claims(token) | {"exp": 4102444800, "sid": str(uuid4())}
    forjado = jwt.encode(claims, _keys()[0], algorithm="RS256")
    assert _renovar(client, forjado).status_code == 401


def test_renovacao_confere_a_conta_no_banco(client: TestClient) -> None:
    """Outra réplica mudou a conta: o cache deste processo ainda não sabe."""
    from app.models.user import User

    casos: list[dict[str, Any]] = [
        {"is_active": False},
        {"must_change_password": True},
        {"tokens_valid_after": datetime.now(UTC) + timedelta(seconds=1)},
    ]
    for mudanca in casos:
        user_id, email = _conta(client)
        velho = _envelhecer(_login(client, email), 45)
        assert _ok(client, velho)
        with _db() as session:
            session.execute(update(User).where(User.id == UUID(user_id)).values(**mudanca))
            session.commit()
        assert _renovar(client, velho).status_code == 401, mudanca


def test_renovacao_leva_o_papel_atual(client: TestClient) -> None:
    from app.models.user import User, UserRole
    from app.schemas.user import ROLE_SCOPES

    user_id, email = _conta(client)
    velho = _envelhecer(_login(client, email), 45)
    with _db() as session:
        session.execute(update(User).where(User.id == UUID(user_id)).values(role=UserRole.viewer))
        session.commit()
    novo = _renovar(client, velho).json()["access_token"]
    assert _claims(novo)["scopes"] == ROLE_SCOPES[UserRole.viewer]


def test_sem_login_por_senha_a_conta_local_para_de_renovar(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, email = _conta(client)
    velho = _envelhecer(_login(client, email), 45)
    monkeypatch.setenv("PASSWORD_LOGIN", "false")
    get_settings.cache_clear()
    assert _renovar(client, velho).status_code == 401


def test_o_que_nao_renova(client: TestClient) -> None:
    from app.auth import issue_token

    _, email = _conta(client, provisoria=True)
    provisorio = _login(client, email)
    assert _claims(provisorio)["must_change_password"] is True
    user_id, _ = _conta(client)
    antes_da_migration = issue_token(user_id, ["configs:read"], expires_in=300)
    integracao = issue_token(f"integration:{uuid4()}", ["agents:x:run"], expires_in=300)
    for token in (provisorio, antes_da_migration, integracao):
        assert _renovar(client, token).status_code == 409
    # emitido antes da atualização: segue valendo até vencer
    assert client.get("/api/v1/configs", headers=_bearer(antes_da_migration)).status_code == 200


def test_troca_de_token_entra_na_trilha_sem_segredo(client: TestClient) -> None:
    from app.models.audit import AuditEvent

    user_id, email = _conta(client)
    velho = _envelhecer(_login(client, email), 45)
    novo = _renovar(client, velho).json()["access_token"]
    _renovar(client, novo)  # só marca uso: não vira linha
    with _db() as session:
        rows = session.scalars(
            select(AuditEvent).where(
                AuditEvent.actor == user_id,
                AuditEvent.action == "POST /api/v1/auth/session/renew",
            )
        ).all()
        assert len(rows) == 1 and rows[0].status_code == 200
        assert _claims(novo)["jti"] not in str(rows[0].detail) and novo not in str(rows[0].detail)


# --- sessões ativas


def _lista(client: TestClient, token: str) -> list[dict[str, Any]]:
    resp = client.get("/api/v1/me/sessions", headers=_bearer(token))
    assert resp.status_code == 200, resp.text
    rows: list[dict[str, Any]] = resp.json()
    return rows


def test_lista_mostra_navegador_e_ip_aproximado(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import user_sessions

    monkeypatch.setattr(user_sessions, "known_client_ip", lambda request: "203.0.113.77")
    _, email = _conta(client)
    token = _login(client, email)
    outra = _login(client, email, **{"User-Agent": "curl/8"})
    rows = {row["id"]: row for row in _lista(client, token)}
    atual, segunda = rows[_claims(token)["sid"]], rows[_claims(outra)["sid"]]
    assert atual["current"] is True and segunda["current"] is False
    assert atual["browser"] == "Chrome no Windows" and segunda["browser"] is None
    assert atual["ip"] == "203.0.113.0/24"
    assert "jti" not in atual and "203.0.113.77" not in str(rows)


def test_ip_aproximado_e_navegador() -> None:
    from app.user_sessions import approximate_ip, browser_label

    assert approximate_ip("203.0.113.77") == "203.0.113.0/24"
    assert approximate_ip("::ffff:203.0.113.77") == "203.0.113.0/24"
    assert approximate_ip("2001:db8:abcd:12::1") == "2001:db8:abcd::/48"
    assert approximate_ip(None) is None and approximate_ip("testclient") is None
    assert browser_label(CHROME + " Edg/140.0") == "Edge no Windows"
    iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Safari/604.1"
    assert browser_label(iphone) == "Safari no iOS"
    android = "Mozilla/5.0 (Linux; Android 15) Chrome/140.0 Mobile Safari/537.36"
    assert browser_label(android) == "Chrome no Android"
    assert browser_label("<script>") is None


def test_ip_sem_proxy_confiavel_nao_vem_do_cabecalho(client: TestClient) -> None:
    _, email = _conta(client)
    token = _login(client, email, **{"X-Forwarded-For": "198.51.100.9"})
    [row] = _lista(client, token)
    assert row["ip"] is None


def test_encerrar_uma_e_todas_as_outras(client: TestClient) -> None:
    _, email = _conta(client)
    atual, segunda, terceira = (_login(client, email) for _ in range(3))
    sid = _claims(segunda)["sid"]
    assert client.delete(f"/api/v1/me/sessions/{sid}", headers=_bearer(atual)).status_code == 204
    assert not _ok(client, segunda) and _ok(client, atual) and _ok(client, terceira)
    assert _renovar(client, segunda).status_code == 401

    resp = client.delete("/api/v1/me/sessions", headers=_bearer(atual))
    assert resp.status_code == 200 and resp.json() == {"ended": 1}
    assert not _ok(client, terceira) and _ok(client, atual)
    assert [row["id"] for row in _lista(client, atual)] == [_claims(atual)["sid"]]

    # outra réplica recusa pelo banco, sem depender da memória deste processo
    from app.integrations import RevokedTokens

    claims = _claims(terceira)
    assert RevokedTokens().is_revoked(claims["jti"], claims["sub"], float(claims["iat"]))


def test_encerrar_derruba_tambem_o_token_em_folga(client: TestClient) -> None:
    _, email = _conta(client)
    velho = _envelhecer(_login(client, email), 45)
    novo = _renovar(client, velho).json()["access_token"]
    outra = _login(client, email)
    assert _ok(client, velho) and _ok(client, novo)
    client.delete("/api/v1/me/sessions", headers=_bearer(outra)).raise_for_status()
    assert not _ok(client, velho) and not _ok(client, novo)


def test_logout_encerra_a_sessao_inteira(client: TestClient) -> None:
    _, email = _conta(client)
    velho = _envelhecer(_login(client, email), 45)
    novo = _renovar(client, velho).json()["access_token"]
    # a aba que ainda não recebeu o cookie novo é a que clica em Sair
    assert client.post("/api/v1/auth/logout", headers=_bearer(velho)).status_code == 204
    assert not _ok(client, velho) and not _ok(client, novo)
    assert _renovar(client, novo).status_code == 401


def test_sessao_de_outra_pessoa_nao_aparece_nem_encerra(client: TestClient) -> None:
    _, ana = _conta(client)
    bia_id, bia = _conta(client)
    token_ana, token_bia = _login(client, ana), _login(client, bia)
    sid = _claims(token_bia)["sid"]
    assert sid not in {row["id"] for row in _lista(client, token_ana)}
    resp = client.delete(f"/api/v1/me/sessions/{sid}", headers=_bearer(token_ana))
    assert resp.status_code == 404
    for method, path in (
        ("GET", f"/api/v1/users/{bia_id}/sessions"),
        ("DELETE", f"/api/v1/users/{bia_id}/sessions"),
        ("DELETE", f"/api/v1/users/{bia_id}/sessions/{sid}"),
    ):
        assert client.request(method, path, headers=_bearer(token_ana)).status_code == 403
    assert _ok(client, token_bia)


def test_owner_encerra_as_de_qualquer_conta(client: TestClient) -> None:
    from app.auth import issue_token
    from app.models.audit import AuditEvent

    user_id, email = _conta(client)
    primeira, segunda = _login(client, email), _login(client, email)
    antes_da_migration = issue_token(user_id, ["configs:read"])
    base = f"/api/v1/users/{user_id}/sessions"
    assert len(client.get(base, headers=_owner()).json()) == 2
    sid = _claims(primeira)["sid"]
    assert client.delete(f"{base}/{sid}", headers=_owner()).status_code == 204
    assert not _ok(client, primeira) and _ok(client, segunda)
    assert client.delete(f"{base}/{sid}", headers=_owner()).status_code == 404

    assert client.delete(base, headers=_owner()).json() == {"ended": 1}
    assert not _ok(client, segunda) and not _ok(client, antes_da_migration)
    assert client.get(base, headers=_owner()).json() == []
    with _db() as session:
        actions = session.scalars(
            select(AuditEvent.action).where(AuditEvent.params["user_id"].astext == user_id)
        ).all()
    assert "DELETE /api/v1/users/{user_id}/sessions" in actions
    assert "DELETE /api/v1/users/{user_id}/sessions/{session_id}" in actions
    assert "GET /api/v1/users/{user_id}/sessions" in actions
    # a pessoa volta a entrar normalmente
    assert _ok(client, _login(client, email))


def test_quem_nao_e_usuario_nao_tem_sessoes(client: TestClient) -> None:
    from app.auth import issue_token

    integracao = issue_token(f"integration:{uuid4()}", ["agents:x:run"])
    assert client.get("/api/v1/me/sessions", headers=_bearer(integracao)).status_code == 403
    _, email = _conta(client, provisoria=True)
    provisorio = _login(client, email)
    assert client.get("/api/v1/me/sessions", headers=_bearer(provisorio)).status_code == 403


def test_troca_de_senha_mantem_a_atual_e_encerra_as_outras(client: TestClient) -> None:
    _, email = _conta(client)
    atual, outra = _login(client, email), _login(client, email)
    resp = client.post(
        "/api/v1/me/password",
        json={"current_password": SENHA, "new_password": SENHA_NOVA},
        headers=_bearer(atual),
    )
    novo = resp.json()["access_token"]
    assert _claims(novo)["sid"] == _claims(atual)["sid"]
    assert _ok(client, novo) and not _ok(client, outra)
    assert [row["current"] for row in _lista(client, novo)] == [True]
    from app.models.user import User

    # a sessão mantida continua renovando; o corte recua junto para o token envelhecido valer
    with _db() as session:
        session.execute(
            update(User)
            .where(User.email == email)
            .values(tokens_valid_after=datetime.now(UTC) - timedelta(hours=1))
        )
        session.commit()
    client.app.state.revoked_tokens._cutoffs.pop(_claims(novo)["sub"])  # type: ignore[attr-defined]
    renovado = _renovar(client, _envelhecer(novo, 45)).json()["access_token"]
    assert _claims(renovado)["sid"] == _claims(atual)["sid"]


def test_desativar_encerra_as_sessoes_da_lista(client: TestClient) -> None:
    user_id, email = _conta(client)
    _login(client, email)
    client.patch(
        f"/api/v1/users/{user_id}", json={"is_active": False}, headers=_owner()
    ).raise_for_status()
    assert client.get(f"/api/v1/users/{user_id}/sessions", headers=_owner()).json() == []


def test_requisicao_comum_nao_grava_na_sessao(client: TestClient) -> None:
    from app.models.user import UserSession

    _, email = _conta(client)
    token = _envelhecer(_login(client, email), 10)
    sid = UUID(_claims(token)["sid"])

    def ultimo_uso() -> datetime:
        with _db() as session:
            row = session.get(UserSession, sid)
            assert row is not None
            return row.last_used_at

    antes = ultimo_uso()
    assert _ok(client, token)
    assert ultimo_uso() == antes
    _renovar(client, token).raise_for_status()
    marcado = ultimo_uso()
    assert marcado > antes
    # chamadas seguidas não viram gravações seguidas
    _renovar(client, token).raise_for_status()
    assert ultimo_uso() == marcado


def test_retencao_apaga_so_o_que_venceu(client: TestClient) -> None:
    from app.models.revoked_token import RevokedToken
    from app.models.user import UserSession
    from app.user_sessions import purge

    _, email = _conta(client)
    viva, vencida = _login(client, email), _login(client, email)
    _envelhecer(vencida, 60 * 49)
    with _db() as session:
        session.add(
            RevokedToken(
                jti="ja-venceu", user_id="u", expires_at=datetime.now(UTC) - timedelta(hours=1)
            )
        )
        session.commit()
        purge(session, datetime.now(UTC))
        assert session.get(UserSession, UUID(_claims(viva)["sid"])) is not None
        assert session.get(UserSession, UUID(_claims(vencida)["sid"])) is None
        assert session.get(RevokedToken, "ja-venceu") is None


def test_sessoes_entram_na_exportacao_e_na_exclusao(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import user_sessions
    from app.data_subjects import build_export, erase, inventory

    monkeypatch.setattr(user_sessions, "known_client_ip", lambda request: "203.0.113.77")
    user_id, email = _conta(client)
    aberta, encerrada = _login(client, email), _login(client, email)
    client.post("/api/v1/auth/logout", headers=_bearer(encerrada)).raise_for_status()

    assert inventory(user_id)["user_sessions"] == 2
    exported = build_export(user_id)["user_sessions"]
    assert {row["browser"] for row in exported} == {"Chrome no Windows"}
    assert {row["ip"] for row in exported} == {"203.0.113.0/24"}
    assert _claims(aberta)["jti"] not in str(exported)

    assert erase(user_id)["user_sessions"] == 2
    # a sessão aberta continua, sem o que identificava o aparelho
    [row] = _lista(client, aberta)
    assert row["browser"] is None and row["ip"] is None
    # quem não é usuário do painel não tem sessão nem erro
    assert inventory("whatsapp:5511900000000")["user_sessions"] == 0
