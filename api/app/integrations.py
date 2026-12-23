"""Tokens de integração e revogação por jti (ADR-0009), também usada no logout.

O middleware do AgentOS só valida assinatura e expiração; não conhece
revogação. RevokedTokens consulta os jti revogados ainda não expirados,
com cache curto, e o middleware recusa o token antes de chegar ao Agno.

O mesmo cache traz os scopes atuais das integrações (ADR-0052): eles valem no lugar
dos gravados no JWT, então mudar o acesso não exige emitir outra credencial.
"""

import logging
import threading
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import monotonic, time
from typing import Any
from uuid import UUID

import jwt
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.auth import decode_token, with_scopes
from app.db import get_engine
from app.models.integration import Integration, IntegrationToken
from app.models.revoked_token import RevokedToken
from app.models.user import User

logger = logging.getLogger(__name__)

MAX_DAYS = 90
INTEGRATION_PREFIX = "integration:"
# token que não ganha scope além dos que recebeu na emissão: a credencial de teste (ADR-0057)
SCOPE_CEILING_CLAIM = "scope_ceiling"


def active_credentials(now: datetime) -> ColumnElement[bool]:
    """Credencial que ainda abre a API: não revogada, não vencida e dentro da sobreposição.

    A de teste (ADR-0057) fica de fora: dura minutos e não conta na renovação, no aviso de
    vencimento nem no estado das chaves.
    """
    return (
        IntegrationToken.revoked_at.is_(None)
        & IntegrationToken.test_config_id.is_(None)
        & (IntegrationToken.expires_at > now)
        & or_(IntegrationToken.overlap_ends_at.is_(None), IntegrationToken.overlap_ends_at > now)
    )


def integration_scopes(
    agent_ids: list[UUID],
    team_ids: list[UUID],
    eval_ids: list[UUID] | None = None,
    data_subjects: bool = False,
    workflow_ids: list[UUID] | None = None,
) -> list[str]:
    """Ler e executar só os recursos liberados; nada de sessões de outros nem config.

    Na suíte, rodar e ler o resultado; criar ou editar caso e mexer no gate, não.
    """
    scopes: list[str] = []
    for agent_id in agent_ids:
        scopes += [f"agents:{agent_id}:read", f"agents:{agent_id}:run"]
    for team_id in team_ids:
        scopes += [f"teams:{team_id}:read", f"teams:{team_id}:run"]
    for workflow_id in workflow_ids or []:
        scopes += [f"workflows:{workflow_id}:read", f"workflows:{workflow_id}:run"]
    for config_id in eval_ids or []:
        scopes += [f"evals:{config_id}:read", f"evals:{config_id}:run"]
    if data_subjects:
        # pedido do titular pelo sistema da empresa (ADR-0036)
        scopes.append("data_subjects:request")
    return scopes


def _load_cutoffs() -> dict[str, float]:
    """sub do usuário -> instante antes do qual os tokens dele não valem mais."""
    with Session(get_engine()) as session:
        rows = session.execute(
            select(User.id, User.tokens_valid_after).where(User.tokens_valid_after.is_not(None))
        )
        return {str(row.id): row.tokens_valid_after.timestamp() for row in rows}


def _load_users() -> set[str]:
    """Ids de todos os usuários do painel, para reconhecer token de usuário removido."""
    with Session(get_engine()) as session:
        return {str(user_id) for user_id in session.scalars(select(User.id))}


def _user_exists(sub: str) -> bool:
    with Session(get_engine()) as session:
        return session.get(User, UUID(sub)) is not None


def _panel_user(sub: str) -> bool:
    """Usuário do painel tem sub em UUID; integração usa `integration:<id>`."""
    try:
        UUID(sub)
    except ValueError:
        return False
    return True


def _load_revoked() -> set[str]:
    """jti revogados que ainda não venceram: tokens de integração e sessões do logout.

    Token vencido já cai na validação de expiração, então não precisa ficar na lista.
    """
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        revoked_integrations = select(IntegrationToken.jti).where(
            IntegrationToken.revoked_at.is_not(None), IntegrationToken.expires_at > now
        )
        # `revoked_at` no futuro é o token trocado na renovação, ainda na folga: quem aplica
        # esse prazo é o `overlap_ends`, na hora certa e sem esperar a recarga
        revoked_sessions = select(RevokedToken.jti).where(
            RevokedToken.expires_at > now, RevokedToken.revoked_at <= func.now()
        )
        return set(session.scalars(revoked_integrations)) | set(session.scalars(revoked_sessions))


@dataclass
class IntegrationAccess:
    """O que as integrações podem hoje e até quando valem os tokens já trocados.

    Os trocados são credenciais de integração (ADR-0052) e tokens de sessão (ADR-0058).
    """

    # sub da integração -> scopes atuais
    scopes: dict[str, list[str]] = field(default_factory=dict)
    # jti -> fim da sobreposição, em segundos desde a época
    overlap_ends: dict[str, float] = field(default_factory=dict)


def _load_integration_access() -> IntegrationAccess:
    """Lê o fim da sobreposição junto com o resto: a credencial cai na hora, não na recarga."""
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        integrations = session.execute(
            select(Integration.id, Integration.scopes).where(Integration.revoked_at.is_(None))
        )
        overlaps = session.execute(
            select(IntegrationToken.jti, IntegrationToken.overlap_ends_at).where(
                IntegrationToken.overlap_ends_at.is_not(None), IntegrationToken.expires_at > now
            )
        )
        # todos os não vencidos, e não só os futuros: um prazo que acaba entre esta consulta
        # e a de `_load_revoked` ficaria fora das duas
        retired_sessions = session.execute(
            select(RevokedToken.jti, RevokedToken.revoked_at).where(RevokedToken.expires_at > now)
        )
        return IntegrationAccess(
            scopes={f"{INTEGRATION_PREFIX}{row.id}": list(row.scopes) for row in integrations},
            overlap_ends={row.jti: row.overlap_ends_at.timestamp() for row in overlaps}
            | {row.jti: row.revoked_at.timestamp() for row in retired_sessions},
        )


class RevocationUnavailable(Exception):
    """O banco ainda não confirmou se o token continua válido."""


class RevokedTokens:
    """Cache dos jti revogados, dos cortes de sessão, dos usuários e do acesso das integrações."""

    def __init__(self, ttl_seconds: float = 30.0) -> None:
        self._ttl = ttl_seconds
        self._lock = threading.Lock()
        self._revoked: set[str] = set()
        self._cutoffs: dict[str, float] = {}
        self._users: set[str] = set()
        self._missing: set[str] = set()
        self._integrations = IntegrationAccess()
        self._checked_at: float | None = None
        self._available = False

    def is_revoked(self, jti: str | None, sub: str | None = None, iat: float | None = None) -> bool:
        """Recusa por jti, corte ou usuário removido. Exige dados recentes para liberar."""
        with self._lock:
            if self._checked_at is None or monotonic() - self._checked_at >= self._ttl:
                self._refresh()
            if jti is not None and jti in self._revoked:
                return True
            overlap_end = self._integrations.overlap_ends.get(jti) if jti else None
            if overlap_end is not None and time() >= overlap_end:
                return True
            cutoff = self._cutoffs.get(sub) if sub else None
            if cutoff is not None and iat is not None and iat <= cutoff:
                return True
            if not self._available:
                raise RevocationUnavailable
            return sub is not None and self._removed(sub)

    def _removed(self, sub: str) -> bool:
        """Consulta usuários fora da última lista e memoriza a resposta até a recarga."""
        if not _panel_user(sub) or sub in self._users:
            return False
        if sub in self._missing:
            return True
        try:
            exists = _user_exists(sub)
        except Exception as exc:
            logger.warning(
                "falha ao conferir usuário do token", extra={"error_type": type(exc).__name__}
            )
            raise RevocationUnavailable from exc
        (self._users if exists else self._missing).add(sub)
        return not exists

    def refresh(self) -> None:
        """Força a recarga sem sobrescrever revogações registradas durante a consulta."""
        with self._lock:
            self._refresh()

    def _refresh(self) -> None:
        try:
            revoked = _load_revoked()
            cutoffs = _load_cutoffs()
            users = _load_users()
            integration_access = _load_integration_access()
        except Exception as exc:
            # Preserva bloqueios conhecidos. Aguarda o TTL antes de insistir no banco.
            logger.warning(
                "falha ao carregar tokens revogados", extra={"error_type": type(exc).__name__}
            )
            self._available = False
        else:
            self._revoked = revoked
            self._cutoffs = cutoffs
            self._users = users
            self._integrations = integration_access
            self._missing.clear()
            self._available = True
        self._checked_at = monotonic()

    def revoke_now(self, jti: str) -> None:
        """Vale já neste processo, sem esperar a próxima recarga; as outras réplicas, no TTL."""
        with self._lock:
            self._revoked.add(jti)

    def retire_at(self, jti: str, ends_at: float) -> None:
        """Fim da folga do token renovado, conhecido já neste processo."""
        with self._lock:
            self._integrations.overlap_ends[jti] = ends_at

    def current_scopes(self, sub: str) -> list[str] | None:
        """Scopes atuais da integração; None quando ela ainda não chegou a este processo."""
        with self._lock:
            return self._integrations.scopes.get(sub)

    def set_scopes(self, sub: str, scopes: list[str]) -> None:
        """Acesso novo da integração valendo já neste processo; nas outras réplicas, no TTL."""
        with self._lock:
            self._integrations.scopes[sub] = list(scopes)

    def cut_now(self, sub: str, at: float) -> None:
        """Corte de sessão do usuário valendo já neste processo, como em `revoke_now`."""
        with self._lock:
            self._cutoffs[sub] = at


# quem faz a request, pelo sub do token: o continue do AgentOS não recebe o usuário e o
# registro das revisões precisa dele (ADR-0028). A assinatura é conferida logo depois
current_actor: ContextVar[str | None] = ContextVar("current_actor", default=None)


def bearer_token(authorization: str) -> str:
    """Token do Authorization com ou sem "Bearer", como o middleware JWT do Agno aceita."""
    value = authorization.strip()
    if value.lower().startswith("bearer "):
        value = value[7:].strip()
    return value


class RevocationMiddleware(BaseHTTPMiddleware):
    """Valida a revogação e põe o sub em `current_actor` durante a request."""

    def __init__(self, app: object, revoked: RevokedTokens) -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self._revoked = revoked

    async def dispatch(self, request: Request, call_next: object) -> Response:
        if getattr(request.state, "oauth_mcp_verified", False):
            return await call_next(request)  # type: ignore[operator, no-any-return]
        token = bearer_token(request.headers.get("authorization", ""))
        if token:
            try:
                claims = decode_token(token)
            except jwt.InvalidTokenError:
                return JSONResponse({"detail": "Token inválido"}, status_code=401)
            jti = claims.get("jti")
            sub = claims.get("sub")
            iat = claims.get("iat")
            try:
                revoked = await run_in_threadpool(
                    self._revoked.is_revoked,
                    jti if isinstance(jti, str) else None,
                    sub if isinstance(sub, str) else None,
                    float(iat) if isinstance(iat, int | float) else None,
                )
            except RevocationUnavailable:
                return JSONResponse(
                    {"detail": "Verificação de sessão temporariamente indisponível"},
                    status_code=503,
                )
            if revoked:
                return JSONResponse({"detail": "Token revogado"}, status_code=401)
            if isinstance(sub, str):
                if sub.startswith(INTEGRATION_PREFIX):
                    self._apply_current_scopes(request, claims, sub)
                actor_token = current_actor.set(sub)
                try:
                    response: Response = await call_next(request)  # type: ignore[operator]
                finally:
                    current_actor.reset(actor_token)
                return response
        anonymous_response: Response = await call_next(request)  # type: ignore[operator]
        return anonymous_response

    def _apply_current_scopes(self, request: Request, claims: dict[str, Any], sub: str) -> None:
        """Troca o token da requisição por um com os scopes atuais da integração.

        O AgentOS, o `/mcp` e as rotas próprias leem os scopes do JWT, cada um por um caminho.
        Trocar o cabeçalho aqui, depois de verificar o token, cobre todos num ponto só.
        """
        scopes = self._revoked.current_scopes(sub)
        granted = claims.get("scopes") or []
        if scopes is None or set(scopes) == set(granted):
            return
        if claims.get(SCOPE_CEILING_CLAIM):
            # só perde o que a integração perdeu depois da emissão
            scopes = [scope for scope in granted if scope in scopes]
        MutableHeaders(scope=request.scope)["authorization"] = (
            f"Bearer {with_scopes(claims, scopes)}"
        )
