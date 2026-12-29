import hashlib
import logging
from datetime import UTC, datetime
from uuid import UUID

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import mailer, oidc, user_sessions
from app.audit import note
from app.auth import decode_token
from app.db import SessionDep, get_engine
from app.integrations import bearer_token
from app.models.user import UserRole
from app.proxy import client_network, known_client_ip
from app.rate_limit import MemoryRateLimiter, RedisRateLimiter
from app.repositories.user import UserRepository
from app.schemas.user import (
    AcceptInviteInput,
    CreateUserInput,
    ForgotPasswordInput,
    LoginInput,
    RenewResponse,
    ResetWithTokenInput,
    TokenResponse,
    UserResponse,
)
from app.services.user import RESET_TTL, SeatsFullError, UserService
from app.settings import get_settings

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
logger = logging.getLogger(__name__)

_LOGIN_LIMIT_PER_IP = 20
# por e-mail e IP o limite padrão (5/min); só por e-mail, folgado: segura força bruta
# distribuída sem deixar qualquer um travar o login de outra pessoa com 5 tentativas


def _limit_by_network(request: Request, action: str) -> None:
    """Limite por IP das rotas públicas de conta; no IPv6 conta a rede, não o endereço.

    Sem o IP real o balde seria um só para todos, e o limite fica de fora.
    """
    ip = known_client_ip(request)
    if ip is not None:
        request.app.state.rate_limiter.check(
            f"{action}:{client_network(ip)}", limit=_LOGIN_LIMIT_PER_IP
        )


def _email_ref(email: str) -> str:
    """Referência estável para o log sem gravar o e-mail digitado (que pode ser de outra pessoa)."""
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:12]


def _require_admin(request: Request, authorization: str = Header(...)) -> None:
    """Só deixa passar token com `agent_os:admin` (criação de usuário pela rota antiga)."""
    token = bearer_token(authorization)
    try:
        payload = decode_token(token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Token inválido") from exc
    if "agent_os:admin" not in payload.get("scopes", []):
        raise HTTPException(status_code=403, detail="Permissão insuficiente")
    request.state.user_id = payload.get("sub")


def _audit_login(
    request: Request,
    user_id: str | None,
    status: int,
    detail: dict[str, str],
    *,
    action: str = "POST /api/v1/auth/login",
) -> None:
    """Login entra na trilha pela rota, porque o middleware não sabe quem é antes (COM-07).

    A renovação também: só a troca de token e a recusa viram linha, não cada consulta.
    """
    from app.audit import record
    from app.logging_config import request_id_var

    try:
        record(
            actor=user_id,
            action=action,
            params={},
            status_code=status,
            ip=known_client_ip(request),
            request_id=request_id_var.get(None),
            detail=detail,
        )
    except Exception as exc:
        logger.error("falha ao gravar login na trilha", extra={"error": str(exc)})


@router.post("/login", response_model=TokenResponse)
def login(request: Request, body: LoginInput, session: SessionDep) -> TokenResponse:
    """Login por e-mail e senha, com limite por IP e por e-mail e registro na trilha."""
    ip = known_client_ip(request)
    email_ref = _email_ref(body.email)
    logger.info("login attempt", extra={"ip": ip or "desconhecido", "email_ref": email_ref})
    # Por e-mail contra força bruta distribuída; por IP, com folga para vários
    # usuários atrás do mesmo NAT, contra varredura de contas. Sem o IP real, o
    # balde por IP seria um só para todos e fica de fora
    limiter = request.app.state.rate_limiter
    email = body.email.lower()
    _limit_by_network(request, "login:ip")
    network = client_network(ip) if ip is not None else None
    if network is not None:
        limiter.check(f"login:email:{email}:{network}")
    # a espera da conta vale para todas as redes juntas. A rede de onde a pessoa já entrou
    # tem a sua própria: senão qualquer um, errando a senha, deixaria a dona de fora
    account_key = f"login:wait:{email}"
    network_key = f"login:wait:{email}:{network}" if network is not None else None
    wait_keys = [key for key in (account_key, network_key) if key is not None]
    try:
        limiter.login_wait(account_key)
    except HTTPException:
        if network_key is None or not user_sessions.known_network(session, email, ip):
            raise
        limiter.login_wait(network_key)
        # a conta segue sob ataque: acertar daqui não zera a espera das outras redes
        keys_to_clear = [network_key]
    else:
        keys_to_clear = wait_keys
    user_service = UserService(UserRepository(session))
    # A resposta de falha é a mesma para e-mail inexistente e senha errada; o
    # authenticate roda o argon2 nos dois casos para o tempo não denunciar a conta
    try:
        user = user_service.authenticate(body.email, body.password)
        user_id = str(user.id)
        user_role = user.role
        must_change_password = user.must_change_password
        # sem login por senha, só o owner de emergência entra assim (ADR-0042)
        if not get_settings().password_login and user_role != UserRole.owner:
            raise ValueError("login por senha desligado")
        # com senha provisória, o token sai sem scope e só serve para a troca
        token = user_sessions.start(session, user, user_sessions.origin_of(request))
        session.commit()
    except ValueError as exc:
        for key in wait_keys:
            limiter.login_failure(key)
        logger.warning("login failed", extra={"ip": ip, "email_ref": email_ref})
        _audit_login(request, None, 401, {"email_ref": email_ref, "via": "senha"})
        raise HTTPException(status_code=401, detail="Credenciais inválidas") from exc
    for key in keys_to_clear:
        limiter.clear_login(key)
    logger.info("login ok", extra={"ip": ip, "user_id": user_id, "role": user_role})
    _audit_login(request, user_id, 200, {"via": "senha"})
    return TokenResponse(access_token=token, must_change_password=must_change_password)


_RESET_SUBJECT = "Redefinição de senha do Automata"
_BAD_LINK = "Link inválido ou vencido. Peça outro."
# nunca maior que a validade do link: quem gasta os pedidos de outra pessoa só faz chegar a
# ela links que ainda valem quando o limite zera (Fase 67)
_RESET_WINDOW = int(RESET_TTL.total_seconds())


@router.post("/password/forgot", status_code=202)
def forgot_password(
    request: Request, body: ForgotPasswordInput, background: BackgroundTasks
) -> Response:
    """Manda o link de redefinição. Responde igual, e no mesmo tempo, exista ou não a conta."""
    limiter = request.app.state.rate_limiter
    email = body.email.lower()
    _limit_by_network(request, "password-forgot:ip")
    limiter.check(f"password-forgot:email:{email}", limit=3, window=_RESET_WINDOW)
    settings = get_settings()
    if not settings.password_login or not mailer.configured() or not settings.public_url:
        logger.warning("recuperação de senha sem SMTP, PUBLIC_URL ou login por senha")
        return Response(status_code=202)
    # a consulta e o envio ficam para depois da resposta: a demora do SMTP dizia que a
    # conta existe
    background.add_task(_send_reset_link, email, limiter)
    return Response(status_code=202)


def _send_reset_link(email: str, limiter: MemoryRateLimiter | RedisRateLimiter) -> None:
    """Background: cria o link e envia o e-mail, se a conta existir e puder trocar a senha."""
    with Session(get_engine()) as session:
        service = UserService(UserRepository(session))
        now = datetime.now(UTC)
        try:
            found = service.request_reset(
                email,
                now,
                check_account=lambda user_id: limiter.check(
                    f"password-forgot:account:{user_id}", limit=3, window=_RESET_WINDOW
                ),
            )
        except HTTPException as exc:
            if exc.status_code != 429:
                raise
            return
        if found is None:
            return
        user, token = found
        user_id, recipient = user.id, user.email
        # lidos antes do commit: depois dele, ler o usuário abriria outra transação, presa
        # com a conexão do pool enquanto o SMTP não responde
        session.commit()
        link = f"{get_settings().public_url.rstrip('/')}/redefinir-senha?token={token}"
        status = mailer.send(
            [recipient],
            _RESET_SUBJECT,
            "Alguém pediu para redefinir a senha desta conta no Automata.\n\n"
            f"Para escolher uma senha nova, abra o link em até 30 minutos:\n{link}\n\n"
            "Se não foi você, ignore este e-mail: a senha atual continua valendo.",
        )
        service.finish_reset_delivery(user_id, token, now, sent=status == mailer.SENT)
        session.commit()
        logger.info("link de senha", extra={"user_id": str(user_id), "status": status})


@router.post("/password/reset", response_model=TokenResponse)
def reset_password_with_token(
    request: Request, body: ResetWithTokenInput, session: SessionDep
) -> TokenResponse:
    """Troca a senha pelo link do e-mail e corta as sessões abertas antes da troca."""
    _limit_by_network(request, "password-reset:ip")
    try:
        user, sessions_cutoff = UserService(UserRepository(session)).reset_with_token(
            body.token, body.new_password, datetime.now(UTC)
        )
    except (ValueError, LookupError) as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=_BAD_LINK) from exc
    user_id, role = str(user.id), user.role
    if not get_settings().password_login and role != UserRole.owner:
        session.rollback()
        raise HTTPException(status_code=403, detail="Login por senha desligado")
    token = user_sessions.start(session, user, user_sessions.origin_of(request))
    session.commit()
    # avisa o cache de revogação deste processo na hora, sem esperar a recarga
    revoked_tokens = getattr(request.app.state, "revoked_tokens", None)
    if revoked_tokens is not None:
        revoked_tokens.cut_now(user_id, sessions_cutoff.timestamp())
    logger.info("senha redefinida pelo link", extra={"user_id": user_id})
    request.state.user_id = user_id
    return TokenResponse(access_token=token)


_BAD_INVITE = "Convite inválido ou vencido. Peça outro a quem convidou."


@router.post("/invite/accept", response_model=TokenResponse)
def accept_invite(request: Request, body: AcceptInviteInput, session: SessionDep) -> TokenResponse:
    """Cria a conta do convite com a senha escolhida pela pessoa, que já sai com a sessão."""
    _limit_by_network(request, "invite:ip")
    try:
        user, invite_id = UserService(UserRepository(session)).accept_invite(
            body.token, body.new_password
        )
    except LookupError as exc:
        raise HTTPException(status_code=400, detail=_BAD_INVITE) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except SeatsFullError as exc:
        raise HTTPException(
            status_code=409,
            detail="Não há assento livre no plano. Fale com quem convidou; o link segue valendo.",
        ) from exc
    user_id = str(user.id)
    token = user_sessions.start(session, user, user_sessions.origin_of(request))
    session.commit()
    request.state.user_id = user_id
    note(request, invite_id=invite_id)
    logger.info("convite aceito", extra={"user_id": user_id})
    return TokenResponse(access_token=token)


@router.post("/session/renew", response_model=RenewResponse)
def renew_session(
    request: Request, session: SessionDep, authorization: str = Header(...)
) -> RenewResponse:
    """Troca o token perto do vencimento; antes disso só marca o último uso (ADR-0058).

    Fica em `/auth`, que o proxy genérico do painel recusa: o token novo nunca chega ao
    JavaScript da página.
    """
    try:
        claims = decode_token(bearer_token(authorization))
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Token inválido") from exc
    action = "POST /api/v1/auth/session/renew"
    session_id = str(claims.get("sid", ""))
    try:
        renewal = user_sessions.renew(session, claims, datetime.now(UTC))
    except user_sessions.NotRenewable as exc:
        raise HTTPException(status_code=409, detail="Este token não é renovável") from exc
    except user_sessions.SessionOver as exc:
        session.rollback()
        user_id = str(claims.get("sub", ""))
        logger.info("renovação recusada", extra={"user_id": user_id, "reason": str(exc)})
        _audit_login(
            request, user_id, 401, {"reason": str(exc), "session_id": session_id}, action=action
        )
        raise HTTPException(status_code=401, detail="Sessão encerrada") from exc
    session.commit()
    if renewal.retired_jti is not None and renewal.retired_until is not None:
        revoked_tokens = getattr(request.app.state, "revoked_tokens", None)
        if revoked_tokens is not None:
            revoked_tokens.retire_at(renewal.retired_jti, renewal.retired_until.timestamp())
        _audit_login(request, claims["sub"], 200, {"session_id": session_id}, action=action)
    return RenewResponse(access_token=renewal.token)


@router.post("/logout", status_code=204)
def logout(request: Request, session: SessionDep, authorization: str = Header(...)) -> Response:
    """Encerra a sessão: o RevocationMiddleware passa a recusar os tokens dela até expirarem."""
    token = bearer_token(authorization)
    try:
        payload = decode_token(token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Token inválido") from exc
    jti = payload.get("jti")
    # token emitido antes do jti existir: não há o que revogar, expira sozinho
    if isinstance(jti, str):
        subject = str(payload.get("sub", ""))
        revoked = [jti]
        session_id = user_sessions.session_id_of(request)
        if session_id is not None:
            # pela sessão, e não só pelo token: quem sai pode estar com o cookie de antes da
            # última renovação, e o token novo continuaria valendo
            _, ended = user_sessions.end(session, UUID(subject), only=session_id)
            revoked += ended
        user_sessions.revoke_jti(
            session,
            jti,
            subject,
            datetime.fromtimestamp(payload["exp"], UTC),
            datetime.now(UTC),
        )
        session.commit()
        user_sessions.forget_in_cache(request.app.state.revoked_tokens, revoked)
        logger.info("logout", extra={"user_id": payload.get("sub")})
    return Response(status_code=204)


@router.post("/users", response_model=UserResponse, status_code=201)
def create_user(
    body: CreateUserInput,
    session: SessionDep,
    _: None = Depends(_require_admin),
    __: None = Depends(user_sessions.require_current_owner),
) -> UserResponse:
    """Cria usuário com senha provisória, que precisa ser trocada no primeiro acesso."""
    user_service = UserService(UserRepository(session))
    try:
        user = user_service.create_user(
            email=body.email, password=body.password, role=body.role, must_change=True
        )
        created_user = UserResponse(
            id=user.id,
            email=user.email,
            role=user.role,
            is_active=user.is_active,
            created_at=user.created_at,
        )
        session.commit()
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return created_user


class OidcInfo(BaseModel):
    enabled: bool
    label: str
    password_login: bool


class OidcStart(BaseModel):
    url: str


class OidcStartInput(BaseModel):
    # segredo do navegador, gerado pelo BFF e guardado só no cookie httpOnly
    browser_key: str = Field(min_length=32, max_length=128)


class OidcCallback(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=1, max_length=64)
    browser_key: str = Field(min_length=32, max_length=128)


@router.get("/oidc", response_model=OidcInfo)
def oidc_info() -> OidcInfo:
    """O que a tela de login mostra; público, sem nada do provedor além do rótulo."""
    settings = get_settings()
    return OidcInfo(
        enabled=oidc.enabled(), label=settings.oidc_label, password_login=settings.password_login
    )


@router.post("/oidc/start", response_model=OidcStart)
def oidc_start(request: Request, body: OidcStartInput, session: SessionDep) -> OidcStart:
    """Devolve a URL do provedor, com o state preso ao segredo do navegador."""
    if not oidc.enabled():
        raise HTTPException(status_code=404, detail="SSO não configurado")
    _limit_by_network(request, "oidc:start")
    try:
        return OidcStart(url=oidc.start(session, body.browser_key))
    except oidc.OidcError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _audit_refused_sso(
    request: Request, status: int, reason: str, email: str | None = None
) -> None:
    """Login por SSO recusado entra na trilha com o motivo em código, sem o e-mail em claro."""
    detail = {"via": "sso", "reason": reason}
    if email:
        detail["email_ref"] = _email_ref(email)
    _audit_login(request, None, status, detail)


@router.post("/oidc/callback", response_model=TokenResponse)
def oidc_callback(request: Request, body: OidcCallback, session: SessionDep) -> TokenResponse:
    """Fecha o login por SSO: troca o código, confere papel e domínio e emite o token."""
    if not oidc.enabled():
        raise HTTPException(status_code=404, detail="SSO não configurado")
    ip = known_client_ip(request)
    _limit_by_network(request, "oidc:callback")
    try:
        identity = oidc.finish(session, body.code, body.state, body.browser_key)
    except oidc.OidcError as exc:
        logger.warning("sso failed", extra={"ip": ip, "reason": str(exc)})
        _audit_refused_sso(request, 401, "provider")
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    role = oidc.role_for(identity)
    if role is None:
        logger.warning("sso sem papel", extra={"ip": ip})
        _audit_refused_sso(request, 403, "role", identity.email)
        raise HTTPException(status_code=403, detail="Seu grupo no provedor não dá acesso ao painel")
    # domínio só vale com e-mail confirmado pelo provedor: num provedor com cadastro
    # aberto, qualquer um digita ceo@empresa.com (Fase 49)
    if oidc.domains_configured() and not (
        identity.email and identity.email_verified and oidc.domain_allowed(identity.email)
    ):
        _audit_refused_sso(request, 403, "domain", identity.email)
        raise HTTPException(status_code=403, detail="Domínio de e-mail não autorizado")
    user_service = UserService(UserRepository(session))
    try:
        # sessions_cutoff vem preenchido quando o papel mudou: as sessões antigas caem
        user, sessions_cutoff = user_service.sso_login(
            issuer=str(oidc.discovery()["issuer"]),
            subject=identity.subject,
            email=identity.email,
            email_verified=identity.email_verified,
            role=role,
        )
    except PermissionError as exc:
        session.rollback()
        logger.warning("sso recusado", extra={"ip": ip, "reason": str(exc)})
        _audit_refused_sso(request, 403, "account", identity.email)
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    user_id, user_role = str(user.id), user.role
    token = user_sessions.start(session, user, user_sessions.origin_of(request))
    session.commit()
    revoked_tokens = getattr(request.app.state, "revoked_tokens", None)
    if sessions_cutoff is not None and revoked_tokens is not None:
        revoked_tokens.cut_now(user_id, sessions_cutoff.timestamp())
    logger.info("sso ok", extra={"ip": ip, "user_id": user_id, "role": user_role})
    _audit_login(request, user_id, 200, {"via": "sso"})
    return TokenResponse(access_token=token)


class InstanceInfo(BaseModel):
    """Marca e moeda da instância, públicas para a tela de login (COM-12, UX-08)."""

    app_name: str
    # só data URI de imagem: a CSP do painel não carrega imagem de outro domínio
    app_logo: str | None
    brl_per_usd: float | None


@router.get("/instance", response_model=InstanceInfo)
def instance_info() -> InstanceInfo:
    """Nome, logo e cotação da instância; logo fora de data URI cai no padrão."""
    settings = get_settings()
    logo = settings.app_logo_url.strip()
    if logo and not logo.startswith("data:image/"):
        logger.warning("APP_LOGO_URL precisa ser data:image/...; usando o logo padrão")
        logo = ""
    return InstanceInfo(
        app_name=settings.app_name.strip()[:40] or "automata",
        app_logo=logo or None,
        brl_per_usd=settings.brl_per_usd or None,
    )
