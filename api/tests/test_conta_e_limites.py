"""Conta e sessão sob abuso de terceiros (Fase 67): login, recuperação, convite e owner removido."""

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.rate_limit import LOGIN_FAILURES_BEFORE_WAIT, MemoryRateLimiter

# reexporta o app com banco próprio deste arquivo
from tests.test_convite import client as client
from tests.test_sessoes import _bearer, _db, _owner

# rede de onde a pessoa costuma entrar
CASA = "203.0.113.10"
SENHA = "MinhaSenha98765"
SENHA_NOVA = "OutraSenha98765"
SENHA_DE_QUEM_INVADE = "Invasora98765432"
LOGIN = "/api/v1/auth/login"
ESQUECI = "/api/v1/auth/password/forgot"
CONVITES = "/api/v1/users/invites"
USUARIOS = "/api/v1/users"


@pytest.fixture(autouse=True)
def _limite_de_producao(client: TestClient) -> None:
    client.app.state.rate_limiter = MemoryRateLimiter(limit=5)  # type: ignore[attr-defined]


@pytest.fixture
def rede(monkeypatch: pytest.MonkeyPatch) -> Generator[Any]:
    """Troca o IP de quem chama as rotas públicas de conta."""
    from app.routers import auth

    atual: dict[str, str | None] = {"ip": CASA}
    monkeypatch.setattr(auth, "known_client_ip", lambda request: atual["ip"])

    def usar(ip: str | None) -> None:
        atual["ip"] = ip

    yield usar


def _conta(role: str = "editor") -> tuple[str, str]:
    """Conta ativa com `SENHA`, criada direto no banco; devolve id e e-mail."""
    from app.models.user import UserRole
    from app.repositories.user import UserRepository
    from app.services.user import UserService

    email = f"pessoa-{uuid4().hex[:8]}@exemplo.com"
    with _db() as session:
        user = UserService(UserRepository(session)).create_user(email, SENHA, UserRole(role))
        session.commit()
        return str(user.id), email


def _entrar(client: TestClient, email: str, senha: str) -> int:
    return client.post(LOGIN, json={"email": email, "password": senha}).status_code


def _atacar(client: TestClient, rede: Any, email: str) -> None:
    """Erra a senha a partir de várias redes até a espera por e-mail começar."""
    for tentativa in range(LOGIN_FAILURES_BEFORE_WAIT + 3):
        rede(f"198.51.100.{tentativa // 3 + 1}")
        _entrar(client, email, "SenhaErrada12345")


def test_ataque_de_fora_nao_trava_a_rede_de_onde_a_pessoa_entra(
    client: TestClient, rede: Any
) -> None:
    _, email = _conta()
    assert _entrar(client, email, SENHA) == 200
    _atacar(client, rede, email)
    rede(CASA)
    assert _entrar(client, email, SENHA) == 200
    # o acerto da pessoa não devolve tentativas a quem ataca
    rede("198.51.100.200")
    assert _entrar(client, email, SENHA) == 429


def test_rede_conhecida_e_a_64_no_ipv6(client: TestClient, rede: Any) -> None:
    _, email = _conta()
    rede("2001:db8:aa:1::10")
    assert _entrar(client, email, SENHA) == 200
    _atacar(client, rede, email)
    rede("2001:db8:aa:2::10")
    assert _entrar(client, email, SENHA) == 429
    rede("2001:db8:aa:1::99")
    assert _entrar(client, email, SENHA) == 200


def test_erros_da_rede_conhecida_tambem_esperam(client: TestClient, rede: Any) -> None:
    _, email = _conta()
    assert _entrar(client, email, SENHA) == 200
    limitador = client.app.state.rate_limiter  # type: ignore[attr-defined]
    for _ in range(LOGIN_FAILURES_BEFORE_WAIT + 3):
        limitador.login_failure(f"login:wait:{email}")
        limitador.login_failure(f"login:wait:{email}:{CASA}")
    assert _entrar(client, email, SENHA) == 429


@pytest.mark.parametrize("origem", ["203.0.113.99", None])
def test_rede_nova_ou_desconhecida_segue_na_espera_da_conta(
    client: TestClient, rede: Any, origem: str | None
) -> None:
    _, email = _conta()
    assert _entrar(client, email, SENHA) == 200
    _atacar(client, rede, email)
    rede(origem)
    assert _entrar(client, email, SENHA) == 429


def test_limite_por_ip_do_login_conta_a_rede_ipv6(client: TestClient, rede: Any) -> None:
    respostas = []
    for tentativa in range(21):
        rede(f"2001:db8:1:1::{tentativa + 1:x}")
        respostas.append(_entrar(client, f"ninguem-{tentativa}@exemplo.com", SENHA))
    assert respostas == [401] * 20 + [429]


def test_quem_gasta_os_pedidos_de_senha_nao_deixa_a_pessoa_sem_link(
    client: TestClient, rede: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Os links gastos chegam à própria pessoa e valem até o limite zerar."""
    from app import mailer
    from app.services.user import RESET_TTL

    agora = 1000.0
    monkeypatch.setattr("app.rate_limit.time.monotonic", lambda: agora)
    textos: list[str] = []
    monkeypatch.setattr(mailer, "configured", lambda: True)
    monkeypatch.setattr(
        mailer, "send", lambda to, subject, text: textos.append(text) or mailer.SENT
    )
    _, email = _conta()
    rede("198.51.100.7")
    respostas = [client.post(ESQUECI, json={"email": email}).status_code for _ in range(4)]
    assert respostas == [202, 202, 202, 429] and len(textos) == 3
    agora += RESET_TTL.total_seconds() + 1
    rede(CASA)
    assert client.post(ESQUECI, json={"email": email}).status_code == 202
    assert len(textos) == 4


def _link_de_senha(email: str) -> str:
    from app.repositories.user import UserRepository
    from app.services.user import UserService

    with _db() as session:
        pedido = UserService(UserRepository(session)).request_reset(email, datetime.now(UTC))
        assert pedido is not None
        session.commit()
        return pedido[1]


@pytest.mark.parametrize("quem", ["a pessoa", "o owner", "encerrar sessões"])
def test_link_de_senha_cai_com_as_sessoes(client: TestClient, quem: str) -> None:
    user_id, email = _conta()
    link = _link_de_senha(email)
    if quem == "a pessoa":
        token = client.post(LOGIN, json={"email": email, "password": SENHA}).json()["access_token"]
        resposta = client.post(
            "/api/v1/me/password",
            json={"current_password": SENHA, "new_password": SENHA_NOVA},
            headers=_bearer(token),
        )
    elif quem == "o owner":
        resposta = client.post(
            f"{USUARIOS}/{user_id}/password", json={"password": SENHA_NOVA}, headers=_owner()
        )
    else:
        resposta = client.delete(f"{USUARIOS}/{user_id}/sessions", headers=_owner())
    assert resposta.is_success, resposta.text
    usado = client.post(
        "/api/v1/auth/password/reset", json={"token": link, "new_password": SENHA_DE_QUEM_INVADE}
    )
    assert usado.status_code == 400


def _token_de_owner(user_id: str) -> dict[str, str]:
    from app.auth import issue_token

    return _bearer(issue_token(user_id, ["agent_os:admin"]))


def test_convite_reenviado_cai_com_quem_reenviou(client: TestClient) -> None:
    _conta("owner")
    saindo, _ = _conta("owner")
    convidada = f"convidada-{uuid4().hex[:8]}@exemplo.com"
    convite = client.post(
        CONVITES, json={"email": convidada, "role": "owner"}, headers=_owner()
    ).json()
    reenviado = client.post(
        f"{CONVITES}/{convite['id']}/resend", headers=_token_de_owner(saindo)
    ).json()
    client.patch(
        f"{USUARIOS}/{saindo}", json={"role": "viewer"}, headers=_owner()
    ).raise_for_status()
    aceite = client.post(
        "/api/v1/auth/invite/accept",
        json={"token": reenviado["link"].partition("#token=")[2], "new_password": SENHA},
    )
    assert aceite.status_code == 400


@pytest.mark.parametrize("mudanca", ["rebaixado", "desativado", "sessão cortada"])
def test_owner_removido_em_outra_replica_nao_cria_acesso(client: TestClient, mudanca: str) -> None:
    """A mudança vai direto no banco, como se outra réplica a tivesse feito há instantes."""
    from app.models.user import User, UserInvite, UserRole

    _conta("owner")
    user_id, _ = _conta("owner")
    token = _token_de_owner(user_id)
    pendente = client.post(
        CONVITES, json={"email": f"p-{uuid4().hex[:8]}@exemplo.com", "role": "owner"}, headers=token
    ).json()
    alvo, _ = _conta()
    with _db() as session:
        user = session.scalars(select(User).where(User.id == user_id)).one()
        if mudanca == "rebaixado":
            user.role = UserRole.viewer
        elif mudanca == "desativado":
            user.is_active = False
        else:
            user.tokens_valid_after = datetime.now(UTC) + timedelta(seconds=1)
        session.commit()

    nova = {"email": f"nova-{uuid4().hex[:8]}@exemplo.com", "role": "owner"}
    com_senha = {**nova, "password": SENHA}
    recusas = {
        "convite": client.post(CONVITES, json=nova, headers=token),
        "reenvio": client.post(f"{CONVITES}/{pendente['id']}/resend", headers=token),
        "conta": client.post(USUARIOS, json=com_senha, headers=token),
        "conta pela rota antiga": client.post("/api/v1/auth/users", json=com_senha, headers=token),
        "papel": client.patch(f"{USUARIOS}/{alvo}", json={"role": "owner"}, headers=token),
        "senha": client.post(
            f"{USUARIOS}/{alvo}/password", json={"password": SENHA_NOVA}, headers=token
        ),
    }
    assert {nome: resposta.status_code for nome, resposta in recusas.items()} == dict.fromkeys(
        recusas, 401
    )
    with _db() as session:
        assert session.scalar(select(User).where(User.email == nova["email"])) is None
        assert session.scalar(select(UserInvite).where(UserInvite.email == nova["email"])) is None
        session.execute(UserInvite.__table__.delete())
        session.commit()


def test_owners_que_se_rebaixam_ao_mesmo_tempo_nao_se_travam(client: TestClient) -> None:
    _conta("owner")
    primeiro, _ = _conta("owner")
    segundo, _ = _conta("owner")

    def rebaixar(quem: str, alvo: str) -> int:
        return client.patch(
            f"{USUARIOS}/{alvo}", json={"role": "viewer"}, headers=_token_de_owner(quem)
        ).status_code

    with ThreadPoolExecutor(2) as executor:
        respostas = list(executor.map(rebaixar, [primeiro, segundo], [segundo, primeiro]))
    assert sorted(respostas) == [200, 401]
