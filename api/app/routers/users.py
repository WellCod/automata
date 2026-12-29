"""Gestão de usuários da instância (só owner) e o usuário logado (/me)."""

import logging
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app import mailer, user_sessions
from app.audit import note
from app.authz import Scope, require_scopes
from app.data_subjects import forget_removed_account
from app.db import SessionDep
from app.models.user import User, UserInvite, UserSession
from app.repositories.user import UserRepository
from app.schemas.user import (
    ChangePasswordInput,
    CreateUserInput,
    EndedSessions,
    InviteInput,
    InviteLinkResponse,
    InviteResponse,
    MeResponse,
    ResetPasswordInput,
    SessionResponse,
    TokenResponse,
    UpdateUserInput,
    UserResponse,
)
from app.services.user import ConflictError, UserService
from app.settings import get_settings

router = APIRouter(
    prefix="/api/v1/users",
    tags=["users"],
    dependencies=[
        Depends(require_scopes(Scope.USERS_ADMIN)),
        Depends(user_sessions.require_current_owner),
    ],
)
me_router = APIRouter(prefix="/api/v1/me", tags=["users"])
logger = logging.getLogger(__name__)


def to_response(u: User) -> UserResponse:
    return UserResponse(
        id=u.id,
        email=u.email,
        role=u.role,
        is_active=u.is_active,
        created_at=u.created_at,
        last_login_at=u.last_login_at,
        sso=u.sso_subject is not None,
    )


def _actor(request: Request) -> str | None:
    """Id de quem fez a requisição, ou None sem usuário no token."""
    user_id = getattr(request.state, "user_id", None)
    return str(user_id) if user_id else None


def _cut(request: Request, user: User, cutoff: datetime | None) -> None:
    """Recusa os tokens do usuário emitidos antes de `cutoff`."""
    # vale já neste processo; os outros workers pegam no próximo refresh (30 s)
    revoked_tokens = getattr(request.app.state, "revoked_tokens", None)
    if cutoff is not None and revoked_tokens is not None:
        revoked_tokens.cut_now(str(user.id), cutoff.timestamp())


@me_router.get("", response_model=MeResponse)
def me(request: Request, session: SessionDep) -> MeResponse:
    """Quem está logado. Token de integração não tem usuário: volta só o sub."""
    subject = _actor(request) or ""
    try:
        user = UserRepository(session).get(UUID(subject))
    except ValueError:
        user = None
    scopes = [str(scope) for scope in getattr(request.state, "scopes", None) or []]
    if user is None:
        return MeResponse(id=subject, email=None, role=None, scopes=scopes)
    return MeResponse(id=str(user.id), email=user.email, role=user.role, scopes=scopes)


@me_router.post("/password", response_model=TokenResponse)
def change_own_password(
    body: ChangePasswordInput, session: SessionDep, request: Request
) -> TokenResponse:
    """Troca pela própria pessoa. Corta as outras sessões e devolve o token novo."""
    subject = _actor(request) or ""
    # token de integração tem sujeito `integration:<id>`, que não é UUID
    try:
        user_id = UUID(subject)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Só usuário do painel troca senha") from exc
    request.app.state.rate_limiter.check(f"password-change:{subject}", limit=5)
    session_id = user_sessions.session_id_of(request)
    try:
        user, sessions_cutoff = UserService(UserRepository(session)).change_own_password(
            user_id, body.current_password, body.new_password, keep_session=session_id
        )
    except LookupError as exc:
        raise HTTPException(status_code=403, detail="Só usuário do painel troca senha") from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    token = user_sessions.keep_after_password_change(
        session, user, session_id, user_sessions.origin_of(request)
    )
    session.commit()
    _cut(request, user, sessions_cutoff)
    logger.info("senha trocada pelo usuário", extra={"user_id": subject})
    return TokenResponse(access_token=token)


def _own_account(request: Request, session: SessionDep) -> UUID:
    """Usuário do painel dono do token; integração e senha provisória não têm sessões a gerir."""
    try:
        user_id = UUID(_actor(request) or "")
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Só usuário do painel tem sessões") from exc
    user = UserRepository(session).get(user_id)
    if user is None or user.must_change_password:
        raise HTTPException(status_code=403, detail="Só usuário do painel tem sessões")
    return user_id


def _session_response(row: UserSession, current: UUID | None) -> SessionResponse:
    return SessionResponse(
        id=row.id,
        started_at=row.started_at,
        last_used_at=row.last_used_at,
        browser=row.browser,
        ip=row.ip_network,
        current=row.id == current,
    )


def _end_sessions(
    request: Request,
    session: SessionDep,
    user_id: UUID,
    *,
    only: UUID | None = None,
    keep: UUID | None = None,
) -> int:
    """Encerra e faz valer já neste processo; `only` que não é da pessoa dá 404."""
    ended, revoked = user_sessions.end(session, user_id, only=only, keep=keep)
    if only is not None and not ended:
        raise HTTPException(status_code=404, detail="Sessão não encontrada")
    session.commit()
    user_sessions.forget_in_cache(getattr(request.app.state, "revoked_tokens", None), revoked)
    return ended


@me_router.get("/sessions", response_model=list[SessionResponse])
def list_own_sessions(request: Request, session: SessionDep) -> list[SessionResponse]:
    """Onde a própria conta está aberta (ADR-0058)."""
    user_id = _own_account(request, session)
    current = user_sessions.session_id_of(request)
    return [_session_response(row, current) for row in user_sessions.list_open(session, user_id)]


@me_router.delete("/sessions", response_model=EndedSessions)
def end_other_sessions(request: Request, session: SessionDep) -> EndedSessions:
    """Encerra todas as outras sessões da pessoa e mantém a desta requisição."""
    user_id = _own_account(request, session)
    current = user_sessions.session_id_of(request)
    ended = _end_sessions(request, session, user_id, keep=current)
    note(request, ended=ended)
    return EndedSessions(ended=ended)


@me_router.delete("/sessions/{session_id}", status_code=204)
def end_own_session(session_id: UUID, request: Request, session: SessionDep) -> Response:
    """Encerra uma sessão da própria pessoa."""
    _end_sessions(request, session, _own_account(request, session), only=session_id)
    return Response(status_code=204)


def _invite_response(invite: UserInvite) -> InviteResponse:
    return InviteResponse(
        id=invite.id,
        email=invite.email,
        role=invite.role,
        created_at=invite.created_at,
        expires_at=invite.expires_at,
        expired=invite.expires_at <= datetime.now(UTC),
    )


def _deliver_invite(
    session: SessionDep, request: Request, invite: UserInvite, token: str
) -> InviteLinkResponse:
    """Grava o convite e manda o link; sem e-mail, devolve o link para o owner copiar.

    O segredo vai no fragmento (`#token=`), que o navegador não manda a servidor nenhum:
    não aparece em log de proxy, no Referer nem na URL que o painel recebe.
    """
    session.commit()
    session.refresh(invite)
    response = _invite_response(invite)
    note(request, invite_id=invite.id, role=invite.role)
    # encerra a transação do refresh: o SMTP pode demorar e a conexão é do pool
    session.commit()
    public_url = get_settings().public_url.rstrip("/")
    link = f"{public_url}/convite#token={token}"
    # sem PUBLIC_URL o link sai relativo e o painel completa com o próprio endereço
    sent = bool(public_url) and mailer.configured() and _send_invite(response, link)
    logger.info("convite emitido", extra={"invite_id": str(response.id), "email_sent": sent})
    return InviteLinkResponse(**response.model_dump(), email_sent=sent, link=None if sent else link)


def _send_invite(invite: InviteResponse, link: str) -> bool:
    status = mailer.send(
        [invite.email],
        f"Convite para o painel {get_settings().app_name}",
        "Você foi convidado para o painel de agentes da sua empresa.\n\n"
        f"Para criar a sua senha e entrar, abra o link em até 72 horas:\n{link}\n\n"
        "O link vale uma vez só. Se você não esperava este convite, ignore este e-mail.",
    )
    return status == mailer.SENT


@router.get("/invites", response_model=list[InviteResponse])
def list_invites(session: SessionDep) -> list[InviteResponse]:
    """Convites que ainda não viraram conta, inclusive os vencidos, sem o link."""
    return [_invite_response(invite) for invite in UserRepository(session).list_invites()]


@router.post("/invites", response_model=InviteLinkResponse, status_code=201)
def create_invite(body: InviteInput, session: SessionDep, request: Request) -> InviteLinkResponse:
    """Convida por link de uso único, válido por 72 horas; a pessoa define a própria senha."""
    try:
        invite, token = UserService(UserRepository(session)).create_invite(
            body.email, body.role, created_by=_actor(request)
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _deliver_invite(session, request, invite, token)


@router.post("/invites/{invite_id}/resend", response_model=InviteLinkResponse)
def resend_invite(invite_id: UUID, session: SessionDep, request: Request) -> InviteLinkResponse:
    """Link novo por mais 72 horas; o anterior deixa de valer."""
    try:
        invite, token = UserService(UserRepository(session)).resend_invite(
            invite_id, resent_by=_actor(request)
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _deliver_invite(session, request, invite, token)


@router.delete("/invites/{invite_id}", status_code=204)
def cancel_invite(invite_id: UUID, session: SessionDep) -> Response:
    """Cancela o convite: o link deixa de valer e o assento volta."""
    try:
        UserService(UserRepository(session)).cancel_invite(invite_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    session.commit()
    return Response(status_code=204)


@router.get("/{user_id}/sessions", response_model=list[SessionResponse])
def list_user_sessions(
    user_id: UUID, request: Request, session: SessionDep
) -> list[SessionResponse]:
    """Onde a conta de alguém está aberta."""
    current = user_sessions.session_id_of(request)
    return [_session_response(row, current) for row in user_sessions.list_open(session, user_id)]


@router.delete("/{user_id}/sessions", response_model=EndedSessions)
def end_user_sessions(user_id: UUID, request: Request, session: SessionDep) -> EndedSessions:
    """Encerra tudo da conta, inclusive tokens de antes de existir a lista de sessões."""
    ended = len(user_sessions.list_open(session, user_id))
    try:
        user, sessions_cutoff = UserService(UserRepository(session)).end_all_sessions(user_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    session.commit()
    _cut(request, user, sessions_cutoff)
    note(request, ended=ended)
    return EndedSessions(ended=ended)


@router.delete("/{user_id}/sessions/{session_id}", status_code=204)
def end_user_session(
    user_id: UUID, session_id: UUID, request: Request, session: SessionDep
) -> Response:
    """Encerra uma sessão da conta de alguém."""
    _end_sessions(request, session, user_id, only=session_id)
    return Response(status_code=204)


@router.get("", response_model=list[UserResponse])
def list_users(session: SessionDep) -> list[UserResponse]:
    return [to_response(user) for user in UserRepository(session).list_all()]


@router.post("", response_model=UserResponse, status_code=201)
def create_user(body: CreateUserInput, session: SessionDep, request: Request) -> UserResponse:
    """Cria usuário com senha provisória, que precisa ser trocada no primeiro acesso."""
    try:
        user = UserService(UserRepository(session)).create_user(
            email=body.email, password=body.password, role=body.role, must_change=True
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    session.commit()
    session.refresh(user)
    logger.info(
        "usuário criado",
        extra={"user_id": str(user.id), "role": user.role, "by": _actor(request)},
    )
    return to_response(user)


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: UUID, body: UpdateUserInput, session: SessionDep, request: Request
) -> UserResponse:
    """Troca papel ou ativa e desativa; a mudança corta as sessões abertas do usuário."""
    previous = UserRepository(session).get(user_id, lock=True)
    before = {"role": previous.role, "is_active": previous.is_active} if previous else None
    try:
        user, sessions_cutoff = UserService(UserRepository(session)).update(
            user_id, role=body.role, is_active=body.is_active
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    session.commit()
    note(request, before=before, after={"role": user.role, "is_active": user.is_active})
    _cut(request, user, sessions_cutoff)
    logger.info(
        "usuário alterado",
        extra={
            "user_id": str(user.id),
            "role": user.role,
            "is_active": user.is_active,
            "by": _actor(request),
        },
    )
    return to_response(user)


@router.post("/{user_id}/password", response_model=UserResponse)
def reset_password(
    user_id: UUID, body: ResetPasswordInput, session: SessionDep, request: Request
) -> UserResponse:
    """Owner define senha nova para o usuário e corta as sessões abertas dele."""
    try:
        user, sessions_cutoff = UserService(UserRepository(session)).reset_password(
            user_id, body.password
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    session.commit()
    _cut(request, user, sessions_cutoff)
    logger.info("senha redefinida", extra={"user_id": str(user.id), "by": _actor(request)})
    return to_response(user)


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: UUID, session: SessionDep, request: Request) -> Response:
    """Remove uma conta desativada; de quem já pediu a exclusão, o id sai da trilha."""
    try:
        UserService(UserRepository(session)).delete(user_id, actor_id=_actor(request))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    alias = forget_removed_account(session, str(user_id))
    session.commit()
    if alias is not None:
        request.state.audit_params = {"user_id": alias}
    logger.info("usuário removido", extra={"user_id": alias or str(user_id), "by": _actor(request)})
    return Response(status_code=204)
