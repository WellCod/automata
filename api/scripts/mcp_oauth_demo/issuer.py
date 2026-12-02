"""Emissor OAuth em memória para a demonstração em loopback."""

import base64
import hashlib
import os
import re
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

ISSUER = os.environ.get("DEMO_OAUTH_ISSUER_URL", "http://127.0.0.1:9015")
RESOURCE = os.environ.get("DEMO_OAUTH_MCP_URL", "http://127.0.0.1:8015/mcp")
CLIENT_ID = "automata-mcp-local"
SCOPE = "mcp:access"
ACCESS_TOKEN_SECONDS = 120
REFRESH_GRANT_SECONDS = 600
MAX_REFRESH_GRANTS = 200
KID = "automata-oauth-local-" + secrets.token_hex(8)
CALLBACK = os.environ.get("DEMO_OAUTH_CALLBACK", "http://127.0.0.1:9415/callback")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
redirect_uris = {CALLBACK}
pending = {}
codes = {}


@dataclass(frozen=True)
class RefreshGrant:
    client_id: str
    subject: str
    resource: str
    scope: str
    expires_at: float


refresh_grants: dict[str, RefreshGrant] = {}


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def loopback_callback(uri):
    try:
        u = urlsplit(uri)
        return (
            u.scheme == "http"
            and u.hostname in ("127.0.0.1", "localhost", "::1")
            and u.port is not None
            and not (u.username or u.password or u.fragment)
        )
    except ValueError, AttributeError:
        return False


def expire():
    now = time.monotonic()
    for records in (pending, codes):
        for handle, (expires, _) in list(records.items()):
            if now > expires:
                records.pop(handle, None)
    for handle, grant in list(refresh_grants.items()):
        if now >= grant.expires_at:
            refresh_grants.pop(handle, None)


@app.get("/.well-known/oauth-authorization-server")
def metadata():
    return {
        "issuer": ISSUER,
        "authorization_endpoint": ISSUER + "/authorize",
        "token_endpoint": ISSUER + "/token",
        "registration_endpoint": ISSUER + "/register",
        "revocation_endpoint": ISSUER + "/revoke",
        "revocation_endpoint_auth_methods_supported": ["none"],
        "jwks_uri": ISSUER + "/jwks",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none"],
        "code_challenge_methods_supported": ["S256"],
        "scopes_supported": [SCOPE],
    }


@app.get("/jwks")
def jwks():
    return {
        "keys": [
            {
                **jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True),
                "kid": KID,
                "use": "sig",
                "alg": "RS256",
            }
        ]
    }


@app.post("/register", status_code=201)
async def register(request: Request):
    body = await request.json()
    uris = body.get("redirect_uris", [])
    if (
        not isinstance(uris, list)
        or not 1 <= len(uris) <= 5
        or not all(isinstance(uri, str) and loopback_callback(uri) for uri in uris)
        or len(redirect_uris) >= 100
    ):
        raise HTTPException(status_code=400, detail="Use um callback HTTP em loopback.")
    redirect_uris.update(uris)
    return {
        "client_id": CLIENT_ID,
        "redirect_uris": uris,
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "scope": SCOPE,
    }


@app.get("/authorize")
async def authorize(
    response_type: str,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    code_challenge_method: str,
    resource: str = RESOURCE,
    scope: str = SCOPE,
):
    expire()
    if (
        response_type != "code"
        or client_id != CLIENT_ID
        or redirect_uri not in redirect_uris
        or resource != RESOURCE
        or scope != SCOPE
        or code_challenge_method != "S256"
        or not state
        or len(state) > 512
        or not re.fullmatch(r"[A-Za-z0-9_-]{43}", code_challenge)
        or len(pending) >= 100
    ):
        raise HTTPException(status_code=400, detail="Parâmetros OAuth inválidos para a demo.")
    handle = secrets.token_urlsafe(32)
    pending[handle] = (time.monotonic() + 180, (redirect_uri, state, code_challenge))
    response = HTMLResponse(
        '<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="color-scheme" content="light dark"><title>OAuth local do Automata</title>'
        '<main style="max-width:32rem;margin:3rem auto;padding:1rem;font:1rem system-ui">'
        "<h1>Autorizar cliente MCP</h1><p>Você está usando a conta fictícia Demo MCP.</p>"
        "<p>O cliente poderá executar um agente de exemplo e renovar o acesso.</p>"
        '<form method="post" action="/authorize">'
        '<button type="submit" name="decision" value="allow">Autorizar demo</button> '
        '<button type="submit" name="decision" value="deny">Cancelar</button></form>'
        "</main></html>",
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": (
                "default-src 'none'; style-src 'unsafe-inline'; "
                "form-action 'self' http://127.0.0.1:* http://localhost:* http://[::1]:*; "
                "frame-ancestors 'none'"
            ),
            "Referrer-Policy": "same-origin",
        },
    )
    response.set_cookie("oauth_demo_consent", handle, max_age=180, httponly=True, samesite="strict")
    return response


@app.post("/authorize")
async def consent(request: Request):
    expire()
    if request.headers.get("origin") != ISSUER:
        raise HTTPException(status_code=403)
    form = await request.form()
    decision = form.get("decision", "allow")
    if decision not in ("allow", "deny"):
        raise HTTPException(status_code=400, detail="Decisão OAuth inválida.")
    transaction = pending.pop(request.cookies.get("oauth_demo_consent", ""), None)
    if transaction is None:
        raise HTTPException(status_code=400, detail="Autorização local expirada.")
    _, (uri, state, challenge) = transaction
    if decision == "allow":
        code = secrets.token_urlsafe(32)
        codes[code] = (time.monotonic() + 45, (uri, challenge))
        params = {"code": code, "state": state}
    else:
        params = {"error": "access_denied", "state": state}
    separator = "&" if urlsplit(uri).query else "?"
    response = RedirectResponse(uri + separator + urlencode(params), status_code=303)
    response.delete_cookie("oauth_demo_consent")
    return response


@app.post("/revoke")
async def revoke(request: Request):
    form = await request.form()
    expire()
    if form.get("client_id") != CLIENT_ID:
        return JSONResponse({"error": "invalid_client"}, status_code=400)
    token = form.get("token")
    if isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{64}", token):
        fingerprint = digest(token)
        grant = refresh_grants.get(fingerprint)
        if grant is not None and grant.client_id == CLIENT_ID:
            refresh_grants.pop(fingerprint)
    return Response(status_code=200, headers={"Cache-Control": "no-store"})


@app.post("/token")
async def token(request: Request):
    form = await request.form()
    expire()
    failure = JSONResponse(
        {"error": "invalid_grant"}, status_code=400, headers={"Cache-Control": "no-store"}
    )
    if form.get("client_id") != CLIENT_ID or form.get("resource", RESOURCE) != RESOURCE:
        return failure
    grant_type = form.get("grant_type")
    refresh_grant = None
    if grant_type == "authorization_code":
        code = form.get("code")
        verifier = form.get("code_verifier")
        transaction = codes.get(code) if isinstance(code, str) else None
        if (
            transaction is None
            or not isinstance(verifier, str)
            or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier)
        ):
            return failure
        _, (uri, challenge) = transaction
        derived = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        if form.get("redirect_uri") != uri or not secrets.compare_digest(challenge, derived):
            return failure
        if len(refresh_grants) >= MAX_REFRESH_GRANTS:
            return JSONResponse({"error": "temporarily_unavailable"}, status_code=503)
        codes.pop(code)
        refresh_grant = RefreshGrant(
            CLIENT_ID, "demo-mcp", RESOURCE, SCOPE, time.monotonic() + REFRESH_GRANT_SECONDS
        )
    elif grant_type == "refresh_token":
        supplied = form.get("refresh_token")
        if not isinstance(supplied, str) or not re.fullmatch(r"[A-Za-z0-9_-]{64}", supplied):
            return failure
        fingerprint = digest(supplied)
        refresh_grant = refresh_grants.get(fingerprint)
        if (
            refresh_grant is None
            or refresh_grant.expires_at <= time.monotonic()
            or form.get("client_id") != refresh_grant.client_id
            or form.get("resource", RESOURCE) != refresh_grant.resource
            or form.get("scope", SCOPE) != refresh_grant.scope
        ):
            return failure
        # Validação e rotação ficam juntas no mesmo loop, sem await entre elas.
        refresh_grants.pop(fingerprint)
    else:
        return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)

    now = int(time.time())
    access_token = jwt.encode(
        {
            "iss": ISSUER,
            "aud": refresh_grant.resource if refresh_grant else RESOURCE,
            "sub": refresh_grant.subject if refresh_grant else "demo-mcp",
            "client_id": CLIENT_ID,
            "iat": now,
            "exp": now + ACCESS_TOKEN_SECONDS,
            "jti": secrets.token_urlsafe(24),
            "scope": refresh_grant.scope if refresh_grant else SCOPE,
        },
        key,
        algorithm="RS256",
        headers={"typ": "at+jwt", "kid": KID},
    )
    body = {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_SECONDS,
        "scope": SCOPE,
    }
    if refresh_grant is not None:
        new_refresh_token = secrets.token_urlsafe(48)
        refresh_grants[digest(new_refresh_token)] = refresh_grant
        body["refresh_token"] = new_refresh_token
    return JSONResponse(body, headers={"Cache-Control": "no-store", "Pragma": "no-cache"})
