"""Quem pode decidir uma aprovação de ferramenta (ADR-0050).

Sem política, cada um decide o que pediu e o owner decide tudo. Com política, decide quem foi
designado e o owner. O AgentOS só aceita o `continue` do dono do run: para quem pode decidir
por outra pessoa, este middleware apresenta o dono à rota durante a chamada. Por isso ele só
deixa passar a decisão em si, sem nada que leia ou altere o resto da conversa.
"""

import json
import re
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest
from starlette.types import Message

from app.authz import scopes_enforced, sees_everyone
from app.db import get_engine
from app.job_queue import release_paused
from app.models.run import AgentRun
from app.schemas.config import ApproverPolicy

_CONTINUE = re.compile(
    r"^/(?P<component>agents|teams|workflows)/(?P<config_id>[^/]+)"
    r"/runs/(?P<run_id>[^/]+)/continue/?$"
)
_DECISION_FIELD = {"agents": "tools", "teams": "requirements", "workflows": "step_requirements"}
_FORMS = ("application/x-www-form-urlencoded", "multipart/form-data")
NOT_APPROVER = "Quem decide esta aprovação é a pessoa designada na configuração do agente"
ONLY_DECISION = "Com aprovador designado, o continue leva só a decisão, sem stream nem background"

# run cuja decisão este middleware conferiu; outro caminho até o run (o /mcp, a fila) não o
# preenche, e `claim_approvals` recusa
decision_checked: ContextVar[str | None] = ContextVar("decision_checked", default=None)


@dataclass(frozen=True)
class Decider:
    """Quem está decidindo, pelos scopes do token (a troca de papel corta a sessão)."""

    user_id: str
    is_owner: bool
    # quem roda agentes: o viewer não decide, nem designado
    can_run: bool


def decider_of(request: Request) -> Decider:
    """Decisor da request; app sem autenticação (testes) decide como owner."""
    user_id = str(getattr(request.state, "user_id", None) or "")
    scopes = getattr(request.state, "scopes", None) or []
    return Decider(
        user_id=user_id,
        is_owner=sees_everyone(request),
        # token de integração fala por um sistema, não por uma pessoa designável
        can_run="agents:run" in scopes and not user_id.startswith("integration:"),
    )


def policies_of(pending_tools: list[dict[str, Any]] | None) -> list[ApproverPolicy]:
    """Políticas gravadas na pausa; a decisão vale para todas as tools, então valem todas."""
    return [
        ApproverPolicy.model_validate(tool["approvers"])
        for tool in pending_tools or []
        if tool.get("approvers")
    ]


def can_decide(policies: Iterable[ApproverPolicy], decider: Decider, requester: str) -> bool:
    """Se a pessoa decide o run pedido por `requester`."""
    policies = list(policies)
    if not policies:
        return decider.is_owner or decider.user_id == requester
    return all(_allows(policy, decider, requester) for policy in policies)


def _allows(policy: ApproverPolicy, decider: Decider, requester: str) -> bool:
    if policy.block_requester and decider.user_id == requester:
        return False
    # o owner decide sempre: aprovador que saiu da empresa não deixa o run sem saída
    if decider.is_owner:
        return True
    return decider.can_run and (
        "editor" in policy.roles or decider.user_id in {str(user_id) for user_id in policy.user_ids}
    )


@dataclass(frozen=True)
class _PausedRun:
    requester: str
    policies: list[ApproverPolicy]


def _paused_run(config_id: str, run_id: str) -> _PausedRun | None:
    """Run pausado deste config; None quando não existe, e a rota do Agno responde por isso."""
    try:
        config_uuid = UUID(config_id)
    except ValueError:
        return None
    with Session(get_engine()) as session:
        run = session.scalar(
            select(AgentRun)
            .where(
                AgentRun.run_id == run_id,
                AgentRun.agent_config_id == config_uuid,
                AgentRun.status == "paused",
            )
            .limit(1)
        )
        return _PausedRun(run.user_id, policies_of(run.pending_tools)) if run is not None else None


async def _form_fields(request: Request) -> dict[str, str] | None:
    """Campos do form, lidos de uma cópia do corpo; None se não é form ou repete campo."""
    if not request.headers.get("content-type", "").startswith(_FORMS):
        return None
    # o ContinueGuard, por fora, já limitou o tamanho do corpo
    body = await request.body()

    async def receive() -> Message:
        return {"type": "http.request", "body": body, "more_body": False}

    try:
        form = await StarletteRequest(request.scope, receive).form()
    except Exception:
        return None
    try:
        items = form.multi_items()
        if len({name for name, _ in items}) != len(items):
            return None
        return {name: value if isinstance(value, str) else "" for name, value in items}
    finally:
        await form.close()


def _is_only_decision(fields: dict[str, str] | None, component: str, *, foreign: bool) -> bool:
    """Só a decisão, a sessão e o modo de resposta.

    `input`, `fork` e `regenerate` mudariam a conversa, e `background` responderia fora desta
    request. Por outra pessoa também não há stream, que mostraria a conversa dela.
    """
    if fields is None or not fields.get(_DECISION_FIELD[component]):
        return False
    if fields.keys() - {_DECISION_FIELD[component], "session_id", "stream"}:
        return False
    return not foreign or fields.get("stream", "").lower() == "false"


async def _outcome_only(response: Response, run_id: str) -> Response:
    """Troca o run inteiro pelo desfecho: a conversa é de quem pediu, não de quem aprovou."""
    if response.status_code != 200:
        return response
    chunks = [chunk async for chunk in response.body_iterator]  # type: ignore[attr-defined]
    try:
        status = json.loads(b"".join(chunks)).get("status")
    except ValueError, AttributeError:
        status = None
    return JSONResponse({"run_id": run_id, "status": status})


class ApproverMiddleware(BaseHTTPMiddleware):
    """Confere quem decide e apresenta o dono do run ao AgentOS quando é outra pessoa.

    Roda dentro do JWT do AgentOS, que preenche o usuário e os scopes da request.
    """

    async def dispatch(self, request: Request, call_next: object) -> Response:
        match = _CONTINUE.match(request.url.path) if request.method == "POST" else None
        run = (
            await run_in_threadpool(_paused_run, match["config_id"], match["run_id"])
            if match is not None
            else None
        )
        if match is None or run is None:
            return await call_next(request)  # type: ignore[operator, no-any-return]

        decider = decider_of(request)
        allowed = not scopes_enforced(request) or can_decide(run.policies, decider, run.requester)
        foreign = scopes_enforced(request) and decider.user_id != run.requester
        if not allowed and run.policies:
            return JSONResponse({"detail": NOT_APPROVER}, status_code=403)
        if allowed:
            await run_in_threadpool(release_paused, match["run_id"])
        if not run.policies and not (allowed and foreign):
            # o próprio dono, ou alguém sem direito: o AgentOS já trata os dois
            return await call_next(request)  # type: ignore[operator, no-any-return]
        fields = await _form_fields(request)
        if not _is_only_decision(
            fields, match["component"], foreign=foreign and not decider.is_owner
        ):
            if run.policies:
                return JSONResponse({"detail": ONLY_DECISION}, status_code=422)
            return await call_next(request)  # type: ignore[operator, no-any-return]

        checked = decision_checked.set(match["run_id"])
        original_user = getattr(request.state, "user_id", None)
        if foreign:
            request.state.user_id = run.requester
        try:
            response: Response = await call_next(request)  # type: ignore[operator]
        finally:
            # a trilha de auditoria lê o usuário depois da resposta: tem de ser quem decidiu
            request.state.user_id = original_user
            decision_checked.reset(checked)
        if foreign and not decider.is_owner:
            return await _outcome_only(response, match["run_id"])
        return response
