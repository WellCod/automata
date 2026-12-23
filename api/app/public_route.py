"""Peças comuns das rotas públicas de conversa: link de teste (ADR-0059) e chat do site (ADR-0060).

O visitante não tem JWT. Ele prova quem é com uma credencial sorteada aqui, guardada só como
hash e mandada num cabeçalho, nunca na URL.
"""

import hashlib
import hmac
import secrets
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

# a maior mensagem aceita, em UTF-8 e com o JSON em volta
MAX_BODY = 64 * 1024


class PublicRefused(Exception):
    """Recusa que o visitante pode ler; `code` é o que a página usa para decidir a tela."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def new_secret() -> str:
    """Segredo de 256 bits, que só existe na resposta de quem o pediu."""
    return secrets.token_urlsafe(32)


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8", "replace")).hexdigest()


# comparado quando não há registro, para o tempo não dizer qual id existe
_NOTHING = digest(new_secret())


def matches(stored_digest: str | None, secret: str) -> bool:
    """Se o segredo é o do hash guardado, em tempo constante; sem hash, nunca."""
    same = hmac.compare_digest(stored_digest or _NOTHING, digest(secret))
    return same and stored_digest is not None


async def _read_bounded(request: Request) -> None:
    """Lê o corpo até o teto e o deixa pronto para o FastAPI, que não limita tamanho."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY:
            raise PublicRefused(413, "too_long", "Mensagem grande demais.")
        chunks.append(chunk)
    request._body = b"".join(chunks)


class PublicRoute(APIRoute):
    """Recusa no formato que a página entende, sem repetir o que foi enviado."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            headers = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"}
            try:
                await _read_bounded(request)
                response = await handler(request)
            except PublicRefused as refused:
                detail = {"code": refused.code, "message": refused.message}
                return JSONResponse({"detail": detail}, refused.status, headers=headers)
            except RequestValidationError:
                # o 422 padrão devolveria o segredo ou a senha que veio no corpo
                detail = {"code": "invalid", "message": "Confira o que foi enviado."}
                return JSONResponse({"detail": detail}, 422, headers=headers)
            except HTTPException as exc:
                if exc.status_code != 429:
                    raise
                detail = {"code": "slow_down", "message": "Muitas tentativas. Aguarde um minuto."}
                return JSONResponse({"detail": detail}, 429, headers=headers)
            response.headers.update(headers)
            return response

        return handle
