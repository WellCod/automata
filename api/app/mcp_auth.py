"""Autenticação do servidor MCP do Automata."""

import asyncio
import hashlib
import json
import time
from contextvars import ContextVar
from typing import Any

import httpx
import jwt
from agno.os import AgentOS
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from fastmcp.server.auth import AccessToken, AuthProvider, TokenVerifier
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from app.auth import decode_token
from app.integrations import current_actor
from app.settings import Settings

_ACCESS_SCOPE = "mcp:access"
_METADATA_PATH = "/.well-known/oauth-protected-resource/mcp"
_VERIFIED_MCP_TOKEN: ContextVar[AccessToken | None] = ContextVar("verified_mcp_token", default=None)


class JWTMCPAuth(TokenVerifier):
    """Verifica o JWT legado da API para instalações que ainda não configuraram OAuth."""

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            payload = decode_token(token)
        except jwt.InvalidTokenError:
            return None

        return AccessToken(
            token=token,
            client_id=payload.get("sub", ""),
            scopes=payload.get("scopes", []),
            expires_at=payload.get("exp"),
            subject=payload.get("sub"),
        )


class OAuthMCPAuth(TokenVerifier):
    """Valida access tokens de um emissor confiável e concede escopos locais por cliente."""

    def __init__(self, settings: Settings) -> None:
        assert settings.mcp_oauth_issuer and settings.mcp_oauth_jwks_url
        assert settings.mcp_oauth_base_url
        super().__init__(base_url=settings.mcp_oauth_base_url, required_scopes=[_ACCESS_SCOPE])
        self.issuer = settings.mcp_oauth_issuer
        self.authorization_servers = [self.issuer]
        self.audience = settings.mcp_oauth_base_url.rstrip("/") + "/mcp"
        self.metadata_url = settings.mcp_oauth_base_url.rstrip("/") + _METADATA_PATH
        self._jwks_url = settings.mcp_oauth_jwks_url
        self._max_age = settings.mcp_oauth_max_token_seconds
        self._client_scopes = settings.mcp_oauth_client_scopes
        self._keys: dict[str, RSAPublicKey] = {}
        self._fresh_until = 0.0
        self._refresh_after = 0.0
        self._refresh_lock = asyncio.Lock()

    def get_routes(self, mcp_path: str | None = None) -> list[Route]:
        # A descoberta deve preservar o issuer literal, inclusive quando não termina em "/".
        self.set_mcp_path(mcp_path)
        return [
            Route(
                _METADATA_PATH,
                self._metadata,
                methods=["GET", "OPTIONS"],
                middleware=[Middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"])],
            )
        ]

    async def _metadata(self, _request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "resource": self.audience,
                "authorization_servers": self.authorization_servers,
                "scopes_supported": [_ACCESS_SCOPE],
                "bearer_methods_supported": ["header"],
            }
        )

    async def _load_jwks(self) -> dict[str, RSAPublicKey]:
        async with (
            httpx.AsyncClient(timeout=3, trust_env=False) as client,
            client.stream("GET", self._jwks_url) as response,
        ):
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > 128_000:
                    return {}
                body.extend(chunk)

        data: Any = json.loads(body)
        if not isinstance(data, dict) or not isinstance(data.get("keys"), list):
            return {}

        keys: dict[str, RSAPublicKey] = {}
        for item in data["keys"]:
            if not isinstance(item, dict) or item.get("kty") != "RSA":
                continue
            kid = item.get("kid")
            if not isinstance(kid, str) or not kid or item.get("use", "sig") != "sig":
                continue
            if item.get("alg", "RS256") != "RS256" or "d" in item:
                continue
            if kid in keys:
                return {}
            try:
                key = jwt.PyJWK.from_dict(item, algorithm="RS256").key
            except jwt.PyJWTError, ValueError, TypeError, KeyError:
                continue
            if isinstance(key, RSAPublicKey) and key.key_size >= 2048:
                keys[kid] = key
        return keys

    async def _key_for(self, kid: str) -> RSAPublicKey | None:
        now = time.monotonic()
        if now < self._fresh_until and kid in self._keys:
            return self._keys[kid]
        async with self._refresh_lock:
            now = time.monotonic()
            if now >= self._refresh_after and (now >= self._fresh_until or kid not in self._keys):
                # Um kid desconhecido pode sinalizar rotação, mas não dispara um GET por token.
                self._refresh_after = now + 30
                try:
                    keys = await asyncio.wait_for(self._load_jwks(), timeout=4)
                except httpx.HTTPError, TimeoutError, ValueError:
                    keys = {}
                if keys:
                    self._keys = keys
                    self._fresh_until = time.monotonic() + 300
            return self._keys.get(kid) if time.monotonic() < self._fresh_until else None

    async def verify_token(self, token: str) -> AccessToken | None:
        verified = _VERIFIED_MCP_TOKEN.get()
        if verified is not None and verified.token == token:
            return verified
        if len(token) > 16_384:
            return None

        try:
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if (
                header.get("alg") != "RS256"
                or header.get("typ") not in ("at+jwt", "application/at+jwt")
                or header.get("crit")
                or not isinstance(kid, str)
                or not 0 < len(kid) <= 256
            ):
                return None
            key = await self._key_for(kid)
            if key is None:
                return None
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["iss", "aud", "exp", "iat", "sub", "client_id", "jti"]},
            )
        except jwt.InvalidTokenError, TypeError, OverflowError, ValueError:
            return None

        if claims["aud"] not in (self.audience, [self.audience]):
            return None
        issued, expires = claims["iat"], claims["exp"]
        if type(issued) is not int or type(expires) is not int:
            return None
        if not 0 < expires - issued <= self._max_age:
            return None
        client, subject = claims["client_id"], claims["sub"]
        if not isinstance(client, str) or client not in self._client_scopes or not subject.strip():
            return None
        scope = claims.get("scope")
        grants = (
            [_ACCESS_SCOPE, *self._client_scopes[client]]
            if isinstance(scope, str) and _ACCESS_SCOPE in scope.split(" ")
            else []
        )
        identity = json.dumps([self.issuer, client, subject], ensure_ascii=True)
        principal = "mcp-oauth:" + hashlib.sha256(identity.encode()).hexdigest()
        return AccessToken(
            token=token,
            client_id=client,
            subject=principal,
            claims={"sub": principal},
            scopes=grants,
            expires_at=expires,
        )


class MCPAgentOS(AgentOS):
    def _get_mcp_auth_provider(self) -> AuthProvider | None:
        # Agno inclui JWT e PAT como alternativas por padrão. Em modo OAuth, o
        # provedor exclusivo mantém a audiência obrigatória em todas as rotas FastMCP.
        if isinstance(self.mcp_auth, OAuthMCPAuth):
            return self.mcp_auth
        return super()._get_mcp_auth_provider()


class OAuthMCPMiddleware(BaseHTTPMiddleware):
    """Autentica a superfície MCP antes de usar a identidade em limites e auditoria."""

    def __init__(self, app: Any, verifier: OAuthMCPAuth) -> None:
        super().__init__(app)
        self._verifier = verifier

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if path != "/mcp" and not path.startswith("/mcp/"):
            return await call_next(request)

        credentials = request.headers.getlist("authorization")
        scheme, _, token = (credentials[0] if len(credentials) == 1 else "").partition(" ")
        verified = (
            await self._verifier.verify_token(token.strip()) if scheme.lower() == "bearer" else None
        )
        challenge = (
            f'Bearer resource_metadata="{self._verifier.metadata_url}", scope="{_ACCESS_SCOPE}"'
        )
        if verified is None:
            if credentials:
                challenge += ', error="invalid_token"'
            return JSONResponse(
                {"detail": "Token OAuth do MCP ausente ou inválido"},
                status_code=401,
                headers={"WWW-Authenticate": challenge},
            )
        if _ACCESS_SCOPE not in verified.scopes:
            return JSONResponse(
                {"detail": "Escopo OAuth do MCP insuficiente"},
                status_code=403,
                headers={"WWW-Authenticate": challenge + ', error="insufficient_scope"'},
            )

        request.state.oauth_mcp_verified = True
        auth_context = _VERIFIED_MCP_TOKEN.set(verified)
        actor_context = current_actor.set(verified.subject)
        try:
            return await call_next(request)
        finally:
            current_actor.reset(actor_context)
            _VERIFIED_MCP_TOKEN.reset(auth_context)
