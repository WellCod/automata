"""Sessões do painel: abertura, renovação deslizante e encerramento (ADR-0058).

O token continua sendo um JWT de uma hora. A sessão é uma linha em `user_session`, achada
pela claim `sid`, e é ela que guarda a hora do login: o prazo de 12 horas vem do banco, não
do cliente. Nenhuma requisição comum lê ou grava essa tabela.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from ipaddress import IPv6Address, ip_address, ip_network
from typing import Any, Protocol
from uuid import UUID, uuid4

import jwt
from fastapi import HTTPException, Request
from sqlalchemy import String, cast, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth import decode_token, issue_token
from app.db import SessionDep
from app.integrations import bearer_token
from app.models.audit import AuditEvent
from app.models.revoked_token import RevokedToken
from app.models.user import User, UserInvite, UserRole, UserSession
from app.proxy import client_network, known_client_ip
from app.repositories.user import UserRepository
from app.schemas.user import ROLE_SCOPES
from app.settings import get_settings

TOKEN_TTL = timedelta(hours=1)
# prazo máximo desde o login, com qualquer quantidade de uso
MAX_AGE = timedelta(hours=12)
# o token só é trocado quando falta menos de um terço da validade
RENEW_BELOW = TOKEN_TTL / 3
# o token anterior segue aceito para as requisições em andamento. Maior que a recarga do
# cache de revogação (30 s): toda réplica conhece o prazo antes de ele acabar
GRACE = timedelta(seconds=60)
# chamadas seguidas não viram gravações seguidas do último uso
TOUCH_EVERY = timedelta(minutes=1)

SESSION_ROW_TTL = timedelta(days=1)
INVITE_ROW_TTL = timedelta(days=30)

# rotas que dão uma sessão a quem provou ser a pessoa; a trilha guarda o IP de cada uma
_ENTRY_ACTIONS = (
    "POST /api/v1/auth/login",
    "POST /api/v1/auth/password/reset",
    "POST /api/v1/auth/invite/accept",
)
KNOWN_NETWORK_AGE = timedelta(days=90)


class NotRenewable(Exception):
    """O token é válido, mas não é de sessão do painel: vale até vencer e não é trocado."""


class SessionOver(Exception):
    """A sessão acabou; a mensagem é o motivo em código, para o log e a trilha."""


class RevocationCache(Protocol):
    def revoke_now(self, jti: str) -> None: ...

    def retire_at(self, jti: str, ends_at: float) -> None: ...


@dataclass(frozen=True)
class Origin:
    """De onde a sessão foi aberta, já sem o que identificaria o aparelho."""

    browser: str | None
    ip_network: str | None


@dataclass(frozen=True)
class Renewal:
    """Resultado da renovação; `token` vazio quando o atual ainda serve."""

    token: str | None = None
    # preenchidos só por quem fez a troca; as outras abas recebem o mesmo token
    retired_jti: str | None = None
    retired_until: datetime | None = None


# ordem importa: Edge e Opera também se dizem Chrome, e o Chrome também se diz Safari
_BROWSERS = (
    (re.compile(r"\bEdg(e|A|iOS)?/"), "Edge"),
    (re.compile(r"\bOPR/"), "Opera"),
    (re.compile(r"\bSamsungBrowser/"), "Samsung Internet"),
    (re.compile(r"\b(Firefox|FxiOS)/"), "Firefox"),
    (re.compile(r"\b(Chrome|CriOS)/"), "Chrome"),
    (re.compile(r"\bSafari/"), "Safari"),
)
_SYSTEMS = (
    (re.compile(r"iPhone|iPad"), "iOS"),
    (re.compile(r"Android"), "Android"),
    (re.compile(r"Windows"), "Windows"),
    (re.compile(r"CrOS"), "ChromeOS"),
    (re.compile(r"Macintosh|Mac OS X"), "macOS"),
    (re.compile(r"Linux"), "Linux"),
)


def browser_label(user_agent: str | None) -> str | None:
    """Rótulo como "Chrome no Windows", só com nomes desta lista: o cabeçalho é texto livre."""
    text = (user_agent or "")[:512]
    browser = next((name for pattern, name in _BROWSERS if pattern.search(text)), None)
    if browser is None:
        return None
    system = next((name for pattern, name in _SYSTEMS if pattern.search(text)), None)
    return f"{browser} no {system}" if system else browser


def approximate_ip(ip: str | None) -> str | None:
    """Rede do IP (/24 no IPv4, /48 no IPv6): situa a sessão sem guardar o endereço."""
    try:
        address = ip_address(ip or "")
    except ValueError:
        return None
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    prefix = 24 if address.version == 4 else 48
    return str(ip_network(f"{address}/{prefix}", strict=False))


def origin_of(request: Request) -> Origin:
    """Navegador e rede de quem está entrando; o IP só vem de proxy confiável."""
    return Origin(
        browser=browser_label(request.headers.get("user-agent")),
        ip_network=approximate_ip(known_client_ip(request)),
    )


def session_id_of(request: Request) -> UUID | None:
    """Sessão do token desta requisição; None em token de antes da migration 0085."""
    try:
        claims = decode_token(bearer_token(request.headers.get("authorization", "")))
    except jwt.InvalidTokenError:
        return None
    return _uuid(claims.get("sid"))


def _uuid(value: Any) -> UUID | None:
    try:
        return UUID(value)
    except AttributeError, TypeError, ValueError:
        return None


def current_token(user: User, row: UserSession) -> str:
    """Token vigente da sessão. Repetir a chamada devolve o mesmo token, não outro."""
    must_change = user.must_change_password
    extra: dict[str, object] = {"sid": str(row.id)}
    if must_change:
        extra["must_change_password"] = True
    return issue_token(
        str(user.id),
        [] if must_change else ROLE_SCOPES[user.role],
        jti=row.jti,
        issued_at=row.token_issued_at,
        expires_at=row.expires_at,
        extra=extra,
    )


def _set_new_token(user: User, row: UserSession, now: datetime) -> None:
    """Identidade do próximo token da sessão, sem passar das 12 horas."""
    issued_at = now
    if user.tokens_valid_after is not None:
        # o corte inclui o próprio instante: um token emitido junto com ele nasceria recusado
        issued_at = max(now, user.tokens_valid_after + timedelta(microseconds=1))
    row.jti = uuid4().hex
    row.token_issued_at = issued_at
    row.expires_at = min(issued_at + TOKEN_TTL, row.started_at + MAX_AGE)
    row.last_used_at = now


def start(db: Session, user: User, origin: Origin) -> str:
    """Abre a sessão depois do login, do SSO, do link de senha ou do convite."""
    now = datetime.now(UTC)
    row = UserSession(
        id=uuid4(),
        user_id=user.id,
        started_at=now,
        browser=origin.browser,
        ip_network=origin.ip_network,
    )
    _set_new_token(user, row, now)
    db.add(row)
    db.flush()
    return current_token(user, row)


def keep_after_password_change(
    db: Session, user: User, session_id: UUID | None, origin: Origin
) -> str:
    """Token novo da sessão que trocou a senha, com o mesmo prazo de 12 horas."""
    row = _locked(db, session_id, user.id) if session_id else None
    if row is None:
        # token de antes da migration 0085: a sessão passa a existir agora
        return start(db, user, origin)
    _set_new_token(user, row, datetime.now(UTC))
    # o corte da troca de senha já recusa todo token anterior: não há folga a guardar
    row.previous_jti = None
    row.previous_until = None
    db.flush()
    return current_token(user, row)


def _locked(db: Session, session_id: UUID, user_id: UUID) -> UserSession | None:
    """Linha da sessão ainda aberta, travada até o commit; None se acabou ou é de outro."""
    row = db.get(UserSession, session_id, with_for_update=True, populate_existing=True)
    if row is None or row.user_id != user_id or row.ended_at is not None:
        return None
    return row


def renew(db: Session, claims: dict[str, Any], now: datetime) -> Renewal:
    """Troca o token quando falta pouco para vencer. Confere tudo no banco, não no cache.

    A trava na conta e na sessão põe as abas em fila: a primeira troca, e as seguintes, que
    chegam com o token anterior ainda na folga, recebem o mesmo token novo.
    """
    user_id, session_id = _uuid(claims.get("sub")), _uuid(claims.get("sid"))
    if user_id is None or session_id is None or claims.get("must_change_password"):
        raise NotRenewable
    user = db.get(User, user_id, with_for_update=True, populate_existing=True)
    if user is None or not user.is_active:
        raise SessionOver("account")
    if user.must_change_password:
        raise SessionOver("password")
    # a instância passou a aceitar só SSO; a exceção é o owner de emergência, como no login
    if (
        user.sso_subject is None
        and not get_settings().password_login
        and user.role != UserRole.owner
    ):
        raise SessionOver("password_login")
    cutoff = user.tokens_valid_after
    if cutoff is not None and float(claims.get("iat") or 0) <= cutoff.timestamp():
        raise SessionOver("cutoff")
    row = _locked(db, session_id, user_id)
    if row is None:
        raise SessionOver("ended")

    jti = claims.get("jti")
    in_grace = row.previous_until is not None and now < row.previous_until
    if jti == row.previous_jti and in_grace:
        return Renewal(token=current_token(user, row))
    if jti != row.jti:
        raise SessionOver("replaced")
    if now - row.last_used_at >= TOUCH_EVERY:
        row.last_used_at = now
    at_limit = row.expires_at >= row.started_at + MAX_AGE
    if at_limit or row.expires_at - now >= RENEW_BELOW:
        return Renewal()

    retired_until = now + GRACE
    revoke_jti(db, row.jti, user_id, row.expires_at, retired_until)
    row.previous_jti, row.previous_until = row.jti, retired_until
    _set_new_token(user, row, now)
    db.flush()
    return Renewal(current_token(user, row), row.previous_jti, retired_until)


def revoke_jti(
    db: Session, jti: str, user_id: UUID | str, expires_at: datetime, at: datetime
) -> None:
    """Recusa o `jti` a partir de `at`; um prazo já gravado só pode ser antecipado."""
    statement = insert(RevokedToken).values(
        jti=jti, user_id=str(user_id), expires_at=expires_at, revoked_at=at
    )
    db.execute(
        statement.on_conflict_do_update(
            index_elements=["jti"],
            set_={"revoked_at": func.least(RevokedToken.revoked_at, statement.excluded.revoked_at)},
        )
    )


def end(
    db: Session, user_id: UUID, *, only: UUID | None = None, keep: UUID | None = None
) -> tuple[int, list[str]]:
    """Encerra as sessões abertas da pessoa: uma (`only`), ou todas menos `keep`.

    Devolve quantas e os `jti` que quem chama passa ao cache deste processo, depois do
    commit. O token ainda na folga cai junto com o vigente.
    """
    now = datetime.now(UTC)
    query = _open_rows(user_id, now).order_by(UserSession.id).with_for_update()
    if only is not None:
        query = query.where(UserSession.id == only)
    if keep is not None:
        query = query.where(UserSession.id != keep)
    rows = db.scalars(query.execution_options(populate_existing=True)).all()
    revoked: list[str] = []
    for row in rows:
        row.ended_at = now
        revoke_jti(db, row.jti, user_id, row.expires_at, now)
        revoked.append(row.jti)
        if row.previous_jti is not None and row.previous_until and row.previous_until > now:
            # a linha da troca já guarda o vencimento desse token; aqui só antecipa o corte
            revoke_jti(db, row.previous_jti, user_id, row.expires_at, now)
            revoked.append(row.previous_jti)
    db.flush()
    return len(rows), revoked


def close_after_cutoff(db: Session, user_id: UUID, now: datetime, keep: UUID | None) -> None:
    """Fecha as linhas das sessões que o corte da conta acabou de recusar."""
    query = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.ended_at.is_(None)
    )
    if keep is not None:
        query = query.where(UserSession.id != keep)
    db.execute(query.values(ended_at=now))


def forget_in_cache(cache: RevocationCache | None, jtis: Iterable[str]) -> None:
    """Revogação valendo já neste processo; as outras réplicas leem do banco."""
    if cache is None:
        return
    for jti in jtis:
        cache.revoke_now(jti)


def known_network(db: Session, email: str, ip: str | None) -> bool:
    """Se a pessoa já entrou desta rede há pouco tempo, pela trilha de auditoria.

    Sai da trilha porque a linha da sessão some um dia depois de vencer. Uma consulta só,
    com ou sem conta para o e-mail: a demora não diz se ela existe.
    """
    if ip is None:
        return False
    entries = (
        select(AuditEvent.ip)
        .join(User, AuditEvent.actor == cast(User.id, String))
        .where(
            func.lower(User.email) == email.strip().lower(),
            AuditEvent.action.in_(_ENTRY_ACTIONS),
            AuditEvent.status_code == 200,
            AuditEvent.ip.is_not(None),
            AuditEvent.created_at > datetime.now(UTC) - KNOWN_NETWORK_AGE,
        )
        .distinct()
    )
    network = client_network(ip)
    return any(client_network(entry) == network for entry in db.scalars(entries) if entry)


def require_current_owner(request: Request, db: SessionDep) -> None:
    """Confere no banco, antes de mudar contas, que o token ainda é de um owner ativo.

    Os scopes vêm no token e o corte de sessão chega às outras réplicas em até 30 segundos.
    Nesse meio-tempo, um owner recém-removido criaria um convite para voltar. A linha fica
    travada até o commit da rota: ou a remoção espera, e apaga o convite, ou já aconteceu.
    """
    if request.method == "GET":
        return
    try:
        claims = decode_token(bearer_token(request.headers.get("authorization", "")))
    except jwt.InvalidTokenError:
        # sem token, quem decide é a autorização da rota
        return
    user_id = _uuid(claims.get("sub"))
    if user_id is None:
        # token assinado pelo operador, que não é conta do painel
        return
    users = UserRepository(db)
    # antes da linha da conta, como as outras criações: dois owners que se rebaixam ao mesmo
    # tempo travariam um ao outro
    users.lock_creation()
    user = users.get(user_id, lock=True)
    cutoff = user.tokens_valid_after if user is not None else None
    if (
        user is None
        or not user.is_active
        or user.role != UserRole.owner
        or (cutoff is not None and float(claims["iat"]) <= cutoff.timestamp())
    ):
        raise HTTPException(status_code=401, detail="Token revogado")


def _open_rows(user_id: UUID, now: datetime) -> Any:
    return select(UserSession).where(
        UserSession.user_id == user_id,
        UserSession.ended_at.is_(None),
        UserSession.expires_at > now,
    )


def list_open(db: Session, user_id: UUID) -> list[UserSession]:
    """Sessões abertas da pessoa, da usada há menos tempo para a mais parada."""
    query = _open_rows(user_id, datetime.now(UTC)).order_by(UserSession.last_used_at.desc())
    return list(db.scalars(query))


def export(db: Session, user_id: UUID) -> list[dict[str, Any]]:
    """Sessões do titular para a exportação, sem o identificador dos tokens."""
    rows = db.scalars(
        select(UserSession).where(UserSession.user_id == user_id).order_by(UserSession.started_at)
    )
    return [
        {
            "started_at": row.started_at.isoformat(),
            "last_used_at": row.last_used_at.isoformat(),
            "expires_at": row.expires_at.isoformat(),
            "ended_at": row.ended_at.isoformat() if row.ended_at else None,
            "browser": row.browser,
            "ip": row.ip_network,
        }
        for row in rows
    ]


def erase(db: Session, user_id: UUID) -> int:
    """Exclusão do titular: apaga as sessões acabadas e limpa navegador e IP das abertas.

    A sessão aberta não é derrubada: quem pede a exclusão dos próprios dados continua com a
    conta e com a tela em uso, e a linha some depois que ela vencer.
    """
    now = datetime.now(UTC)
    over = db.execute(
        delete(UserSession).where(
            UserSession.user_id == user_id,
            or_(UserSession.ended_at.is_not(None), UserSession.expires_at <= now),
        )
    )
    still_open = db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id)
        .values(browser=None, ip_network=None)
    )
    return sum(int(getattr(result, "rowcount", 0) or 0) for result in (over, still_open))


def purge(db: Session, now: datetime) -> None:
    """Tira as linhas que já não servem: sessões acabadas, revogações e convites velhos."""
    over = now - SESSION_ROW_TTL
    db.execute(
        delete(UserSession).where(or_(UserSession.expires_at < over, UserSession.ended_at < over))
    )
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at <= now))
    # o vencido fica um tempo na lista para o owner reenviar
    db.execute(delete(UserInvite).where(UserInvite.expires_at < now - INVITE_ROW_TTL))
    db.commit()


_last_purge: date | None = None


def purge_sessions_daily(db: Session, now: datetime) -> None:
    """Uma vez por dia em cada processo; os DELETE são idempotentes entre réplicas."""
    global _last_purge
    if _last_purge == now.date():
        return
    purge(db, now)
    _last_purge = now.date()
