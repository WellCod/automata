"""O `continue` só aprova a tool que estava pendente, com os mesmos argumentos (LLM-03).

A rota de continue do AgentOS monta `ToolExecution.from_dict` com o que vem no form e o
Agno troca a tool gravada pela do cliente, casando só pelo `tool_call_id`. Quem iniciou o
run podia aprovar a própria pendência com outro nome ou outros argumentos: a confirmação
humana não garantia que o executado era o que foi mostrado.
"""

import json
import re
from typing import Any
from uuid import UUID

from agno.models.response import ToolExecution
from agno.run.requirement import RunRequirement
from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest
from starlette.types import Message

from app.db import get_engine
from app.models.run import AgentRun

_CONTINUE = re.compile(r"^/(agents|teams)/[^/]+/runs/(?P<run_id>[^/]+)/continue/?$")
MAX_BODY = 1024 * 1024
_FORMS = ("application/x-www-form-urlencoded", "multipart/form-data")
MISMATCH = "A tool enviada não é a que estava pendente de aprovação neste run"


def _pending(run_id: str, config_id: UUID | None = None) -> list[dict[str, Any]] | None:
    """Tools pendentes gravadas no run; None quando o run não existe ou não tem pendência."""
    with Session(get_engine()) as session:
        query = select(AgentRun.pending_tools).where(
            AgentRun.run_id == run_id, AgentRun.status == "paused"
        )
        if config_id is not None:
            query = query.where(AgentRun.agent_config_id == config_id)
        rows = session.scalars(query.limit(1)).all()
    return rows[0] if rows and rows[0] else None


def mismatch(pending: list[dict[str, Any]], sent: list[Any]) -> bool:
    """Alguma tool enviada difere da pendente de mesmo `tool_call_id`, ou não existia."""
    pending_by_call_id = {tool.get("tool_call_id"): tool for tool in pending}
    seen: set[str] = set()
    for tool in sent:
        if not isinstance(tool, dict) or not isinstance(tool.get("tool_call_id"), str):
            return True
        call_id = tool["tool_call_id"]
        if call_id in seen:
            return True
        seen.add(call_id)
        original = pending_by_call_id.get(call_id)
        if original is None:
            return True
        if tool.get("tool_name") != original.get("tool_name"):
            return True
        if json.dumps(tool.get("tool_args"), sort_keys=True) != json.dumps(
            original.get("tool_args"), sort_keys=True
        ):
            return True
    return False


def restore_approvals(
    pending: list[dict[str, Any]] | None,
    decisions: list[RunRequirement],
    stored: list[RunRequirement],
) -> list[RunRequirement]:
    """Aplica só a decisão humana à chamada que o runtime registrou como pendente."""
    submitted = [
        decision.tool_execution.to_dict() if decision.tool_execution is not None else None
        for decision in decisions
    ]
    if pending is None or mismatch(pending, submitted):
        raise HTTPException(status_code=409, detail=MISMATCH)
    calls = {item["tool_call_id"]: item for item in pending}
    previous = {
        req.tool_execution.tool_call_id: req for req in stored if req.tool_execution is not None
    }
    result = []
    for decision in decisions:
        tool = decision.tool_execution
        if tool is None or not isinstance(tool.confirmed, bool):
            raise HTTPException(status_code=409, detail=MISMATCH)
        saved = previous.get(tool.tool_call_id)
        restored = ToolExecution.from_dict(calls[tool.tool_call_id])
        restored.confirmed = tool.confirmed
        restored.confirmation_note = tool.confirmation_note
        requirement = RunRequirement(tool_execution=restored, id=saved.id if saved else None)
        requirement.confirmation = restored.confirmed
        requirement.confirmation_note = restored.confirmation_note
        if saved:
            requirement.member_agent_id = saved.member_agent_id
            requirement.member_agent_name = saved.member_agent_name
            requirement.member_run_id = saved.member_run_id
        result.append(requirement)
    return result


def claim_approvals(
    run_id: str,
    config_id: UUID,
    decisions: list[RunRequirement],
    stored: list[RunRequirement],
) -> list[RunRequirement]:
    """Consome a geração de pendências antes da retomada, também entre réplicas."""
    with Session(get_engine()) as session, session.begin():
        run = session.scalar(
            select(AgentRun)
            .where(
                AgentRun.run_id == run_id,
                AgentRun.agent_config_id == config_id,
                AgentRun.status == "paused",
            )
            .limit(1)
            .with_for_update()
        )
        if run is None:
            raise HTTPException(status_code=409, detail=MISMATCH)
        approved = restore_approvals(run.pending_tools, decisions, stored)
        # A próxima pausa válida grava uma nova geração. Em falha ou queda, a decisão
        # anterior continua consumida porque o efeito externo pode ter sido executado.
        run.pending_tools = None
        return approved


class ContinueGuardMiddleware(BaseHTTPMiddleware):
    """Recusa com 409 o continue cuja tool não bate com a pendente gravada no run."""

    async def dispatch(self, request: Request, call_next: object) -> Response:
        match = _CONTINUE.match(request.url.path) if request.method == "POST" else None
        if match is not None:
            refused = await self._check(request, match.group("run_id"))
            if refused is not None:
                return refused
        response: Response = await call_next(request)  # type: ignore[operator]
        return response

    async def _check(self, request: Request, run_id: str) -> Response | None:
        """Resposta de recusa, ou None para o continue seguir até a rota do Agno.

        O continue sem decisões segue ao Agno. Cada decisão exige uma tool pendente gravada.
        """
        content_type = request.headers.get("content-type", "")
        if not content_type.startswith(_FORMS):
            return None
        content_length = request.headers.get("content-length", "")
        if not content_length.isdigit() or int(content_length) > MAX_BODY:
            return JSONResponse({"detail": "Corpo do continue grande demais"}, status_code=413)
        # o corpo fica em cache e a rota do Agno lê de novo; o form é lido de uma cópia
        body = await request.body()

        async def receive() -> Message:
            return {"type": "http.request", "body": body, "more_body": False}

        form_request = StarletteRequest(request.scope, receive)
        try:
            form = await form_request.form()
        except Exception:
            return JSONResponse({"detail": "Formulário do continue inválido"}, status_code=422)
        try:
            tools_fields = form.getlist("tools")
        finally:
            await form.close()
        if not tools_fields:
            return None
        if len(tools_fields) != 1 or not isinstance(tools_field := tools_fields[0], str):
            return JSONResponse({"detail": "Campo tools inválido"}, status_code=422)
        try:
            sent = json.loads(tools_field)
        except json.JSONDecodeError:
            return JSONResponse({"detail": "Campo tools inválido"}, status_code=422)
        if not isinstance(sent, list):
            return JSONResponse({"detail": "Campo tools inválido"}, status_code=422)
        if not sent:
            return None
        pending = await run_in_threadpool(_pending, run_id)
        if pending is None or mismatch(pending, sent):
            return JSONResponse({"detail": MISMATCH}, status_code=409)
        return None
