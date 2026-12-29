"""Sessão da conversa nova definida antes de o AgentOS montar o agente (ADR-0040, Fase 49).

O Agno chama a factory antes de gerar o `session_id` de uma conversa sem sessão, e o
canário sorteava a primeira mensagem à parte: a conversa trocava de versão no segundo
turno. Quando o form não traz `session_id`, este middleware gera um e põe em
`request.state.session_id`, que a rota de run do Agno usa no lugar do form.
"""

import json
import re
import uuid

from agno.os import utils as agno_form
from agno.os.job_queue import normalize_idempotency_key
from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, MutableHeaders
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest
from starlette.types import Message

from app.data_subjects import subject_hash
from app.integration_sessions import (
    END_USER_HEADER,
    check_integration_session,
    end_user_id,
    session_end_user,
)
from app.integrations import current_actor

# As rotas de run do Agno repassam ao `arun` todo campo do formulário que não conhecem, e o
# `run_id` era um deles: quem o escolhia gravava um run com o id do de outra pessoa. Na lista
# do próprio Agno o campo é descartado em qualquer rota e tamanho de corpo.
agno_form.INTERNAL_RUN_OPTIONS |= {"run_id"}

_RUN = re.compile(r"^/(agents|teams|workflows)/[^/]+/runs/?$")
_RUN_ACCESS = re.compile(r"^/(agents|teams|workflows)/[^/]+/runs/[^/]+(?:/.*)?$")
_IDEMPOTENCY_PREFIX = "automata-end-user:"
# corpo maior que isso (anexo grande) segue sem sessão gerada: não vale bufferizar aqui
MAX_BODY = 10 * 1024 * 1024
_FORMS = ("application/x-www-form-urlencoded", "multipart/form-data")


class SessionIdMiddleware(BaseHTTPMiddleware):
    """Gera o `session_id` da conversa nova antes de a rota de run do Agno montar o agente."""

    async def dispatch(self, request: Request, call_next: object) -> Response:
        path = request.url.path
        actor = current_actor.get()
        integration = actor if actor is not None and actor.startswith("integration:") else None
        if request.method == "POST" and _RUN.match(path):
            refused = await self._ensure_session(request, integration)
            if refused is not None:
                return refused

        if integration is not None and _RUN_ACCESS.match(path):
            headers = request.headers.getlist(END_USER_HEADER)
            try:
                if len(headers) > 1:
                    raise ValueError("Mais de um titular")
                end_user = end_user_id.validate_python(headers[0]) if headers else None
            except ValueError:
                return JSONResponse({"detail": "Titular da sessão inválido"}, status_code=422)
            token = session_end_user.set(end_user)
            try:
                session_id = request.query_params.get("session_id")
                if session_id:
                    await run_in_threadpool(check_integration_session, session_id)
                return await call_next(request)  # type: ignore[operator, no-any-return]
            except HTTPException as exc:
                return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
            finally:
                session_end_user.reset(token)
        response: Response = await call_next(request)  # type: ignore[operator]
        return response

    async def _ensure_session(self, request: Request, integration: str | None) -> Response | None:
        """Põe um `session_id` novo em `request.state` quando o form não traz um.

        Corpo que não é form, sem tamanho declarado ou maior que MAX_BODY segue sem
        sessão gerada, e o Agno gera a dele como antes.
        """
        key = request.headers.get("idempotency-key", "") if integration else ""
        content_type = request.headers.get("content-type", "")
        content_length = request.headers.get("content-length", "")
        if (
            not content_type.startswith(_FORMS)
            or not content_length.isdigit()
            or int(content_length) > MAX_BODY
        ):
            if key:
                return JSONResponse(
                    {"detail": "Formulário da integração inválido"}, status_code=422
                )
            return None
        # o corpo fica em cache e a rota do Agno lê de novo; o form é lido de uma cópia
        body = await request.body()

        async def receive() -> Message:
            return {"type": "http.request", "body": body, "more_body": False}

        form_request = StarletteRequest(request.scope, receive)
        try:
            form = await form_request.form()
        except Exception:
            if key:
                return JSONResponse(
                    {"detail": "Formulário da integração inválido"}, status_code=422
                )
            return None
        try:
            if (
                not getattr(request.state, "session_id", None)
                and not str(form.get("session_id") or "").strip()
            ):
                request.state.session_id = str(uuid.uuid4())
            if integration is not None and key:
                normalize_idempotency_key(key)
                _scope_idempotency_key(request, form, integration, key)
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        except ValueError:
            return JSONResponse({"detail": "Idempotency-Key ou titular inválido"}, status_code=422)
        finally:
            await form.close()
        return None


def _scope_idempotency_key(request: Request, form: FormData, actor: str, key: str) -> None:
    """Isola a deduplicação da fila, que o SDK indexa pelo sub do token."""
    if key.startswith(_IDEMPOTENCY_PREFIX):
        raise ValueError("Prefixo reservado")
    raw = form.get("factory_input")
    if raw is None:
        return
    if not isinstance(raw, str) or not isinstance(payload := json.loads(raw), dict):
        raise ValueError("Factory input inválido")
    if (end_user := payload.get("end_user")) is not None:
        end_user = end_user_id.validate_python(end_user)
        digest = subject_hash(json.dumps([actor, end_user, key], ensure_ascii=True))
        MutableHeaders(scope=request.scope)["idempotency-key"] = _IDEMPOTENCY_PREFIX + digest
