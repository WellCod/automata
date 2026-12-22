"""O `continue` só aprova a tool que estava pendente, com os mesmos argumentos (LLM-03).

A rota de continue do AgentOS monta `ToolExecution.from_dict` com o que vem no form e o
Agno troca a tool gravada pela do cliente, casando só pelo `tool_call_id`. Quem iniciou o
run podia aprovar a própria pendência com outro nome ou outros argumentos: a confirmação
humana não garantia que o executado era o que foi mostrado.
"""

import json
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from agno.models.response import ToolExecution
from agno.run.requirement import RunRequirement
from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest
from starlette.types import Message

from app.agents.review_timeout import STOP_APPROVAL_TIMEOUT, is_expired
from app.approvers import NOT_APPROVER, decision_checked, policies_of
from app.db import get_engine
from app.integrations import current_actor
from app.models.run import AgentRun

_CONTINUE = re.compile(r"^/(?P<component>agents|teams)/[^/]+/runs/(?P<run_id>[^/]+)/continue/?$")
MAX_BODY = 1024 * 1024
_FORMS = ("application/x-www-form-urlencoded", "multipart/form-data")
APPROVAL_KEPT = (
    "Servidor MCP fora do ar: nada foi executado e a aprovação continua pendente. Tente de novo."
)
EXPIRED = "O prazo desta aprovação venceu: o run é cancelado sem decisão"
UNDECIDED = "Este run espera uma decisão humana: envie a aprovação ou a recusa da tool"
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


def _any_expired(pending: list[dict[str, Any]] | None) -> bool:
    """O poller cancela o run vencido só na rodada seguinte: até lá, a decisão não vale mais."""
    now = datetime.now(UTC)
    return any(is_expired(tool, now) for tool in pending or [])


def refuse_undecided(run_id: str, config_id: UUID | None = None) -> None:
    """409 no continue sem decisão de um run pausado ou cancelado porque o prazo venceu.

    O Agno trataria como recusa (agente) ou pausaria de novo (time). No time, a pausa nova
    traria de volta uma aprovação já consumida, e a mesma tool poderia rodar duas vezes.
    O vencimento muda só o `agent_run`: na sessão do Agno o run segue pausado, e a pausa nova
    daria outro prazo inteiro à aprovação vencida.
    """
    with Session(get_engine()) as session:
        query = select(AgentRun.status).where(
            AgentRun.run_id == run_id,
            or_(AgentRun.status == "paused", AgentRun.stop_reason == STOP_APPROVAL_TIMEOUT),
        )
        if config_id is not None:
            query = query.where(AgentRun.agent_config_id == config_id)
        status = session.scalar(query.limit(1))
    if status is not None:
        raise HTTPException(status_code=409, detail=UNDECIDED if status == "paused" else EXPIRED)


def requirement_origin(requirement: RunRequirement) -> dict[str, str | None]:
    """De onde veio o requisito: o id dele e, em time, o membro e o run que pararam."""
    return {
        "id": requirement.id,
        "member_agent_id": requirement.member_agent_id,
        "member_agent_name": requirement.member_agent_name,
        "member_run_id": requirement.member_run_id,
    }


# o id da chamada é do provedor: dois membros podem repetir o mesmo, e o run os separa
CallKey = tuple[str | None, str | None]


def _call_key(tool: dict[str, Any]) -> CallKey:
    # o formulário é do cliente: formato inesperado vira chave que nenhuma pendência tem
    origin = tool.get("requirement")
    member_run_id = origin.get("member_run_id") if isinstance(origin, dict) else None
    return tool.get("tool_call_id"), None if member_run_id is None else str(member_run_id)


def _sent_tool(requirement: Any) -> dict[str, Any] | None:
    """Requisito do time (JSON do form) no formato em que a pendência é gravada."""
    if not isinstance(requirement, dict) or not isinstance(requirement.get("tool_execution"), dict):
        return None
    return {**requirement["tool_execution"], "requirement": requirement}


def mismatch(pending: list[dict[str, Any]], sent: list[Any]) -> bool:
    """Alguma tool enviada difere da pendente de mesma chamada, ou não existia."""
    pending_by_call = {_call_key(tool): tool for tool in pending}
    seen: set[CallKey] = set()
    for tool in sent:
        if not isinstance(tool, dict) or not isinstance(tool.get("tool_call_id"), str):
            return True
        call = _call_key(tool)
        if call in seen:
            return True
        seen.add(call)
        original = pending_by_call.get(call)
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
        {**decision.tool_execution.to_dict(), "requirement": requirement_origin(decision)}
        if decision.tool_execution is not None
        else None
        for decision in decisions
    ]
    if pending is None or mismatch(pending, submitted):
        raise HTTPException(status_code=409, detail=MISMATCH)
    calls = {_call_key(item): item for item in pending}
    previous = {
        (req.tool_execution.tool_call_id, req.member_run_id): req
        for req in stored
        if req.tool_execution is not None
    }
    result = []
    for decision in decisions:
        tool = decision.tool_execution
        if tool is None or not isinstance(tool.confirmed, bool):
            raise HTTPException(status_code=409, detail=MISMATCH)
        call = (tool.tool_call_id, decision.member_run_id)
        saved = previous.get(call)
        restored = ToolExecution.from_dict(calls[call])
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


def _decision_entries(decided: list[RunRequirement]) -> list[dict[str, Any]]:
    """Linhas do registro de decisões: quem decidiu cada tool, sem os argumentos dela."""
    return [
        {
            "step_id": str(tool.tool_call_id),
            "step_name": tool.tool_name,
            "decision": "approved" if tool.confirmed else "rejected",
            "by": current_actor.get() or "desconhecido",
            "at": datetime.now(UTC).isoformat(),
        }
        for requirement in decided
        if (tool := requirement.tool_execution) is not None and tool.confirmed is not None
    ]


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
        if _any_expired(run.pending_tools):
            raise HTTPException(status_code=409, detail=EXPIRED)
        if policies_of(run.pending_tools) and decision_checked.get() != run_id:
            # chegou por um caminho em que ninguém conferiu quem decide, como o /mcp
            raise HTTPException(status_code=403, detail=NOT_APPROVER)
        approved = restore_approvals(run.pending_tools, decisions, stored)
        run.review_log = [*(run.review_log or []), *_decision_entries(approved)]
        # A próxima pausa válida grava uma nova geração. Em falha ou queda, a decisão
        # anterior continua consumida porque o efeito externo pode ter sido executado.
        run.pending_tools = None
        return approved


class ContinueGuardMiddleware(BaseHTTPMiddleware):
    """Recusa com 409 o continue cuja tool não bate com a pendente gravada no run."""

    async def dispatch(self, request: Request, call_next: object) -> Response:
        match = _CONTINUE.match(request.url.path) if request.method == "POST" else None
        if match is not None:
            # a rota de times do AgentOS lê `requirements`; a de agentes, `tools`
            field = "requirements" if match.group("component") == "teams" else "tools"
            refused = await self._check(request, match.group("run_id"), field)
            if refused is not None:
                return refused
        response: Response = await call_next(request)  # type: ignore[operator]
        return response

    async def _check(self, request: Request, run_id: str, field: str) -> Response | None:
        """Resposta de recusa, ou None para o continue seguir até a rota do Agno.

        Cada decisão exige uma tool pendente gravada. Sem decisão, só passa o continue de
        run que não está pausado nem venceu, ou o que cria outro run (`fork`, `regenerate`).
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
            decisions_fields = form.getlist(field)
            wrong_field = field == "requirements" and bool(form.getlist("tools"))
            new_run = any(
                str(form.get(name) or "").lower() in ("true", "1", "yes", "on")
                for name in ("fork", "regenerate")
            )
        finally:
            await form.close()
        invalid = JSONResponse({"detail": f"Campo {field} inválido"}, status_code=422)
        if wrong_field:
            # o Agno ignoraria a decisão e pausaria de novo, com 200: parecia ter dado certo
            detail = "A decisão de um time vai no campo requirements"
            return JSONResponse({"detail": detail}, status_code=422)
        if decisions_fields in ([], [""], ["[]"]):
            if not new_run:
                try:
                    await run_in_threadpool(refuse_undecided, run_id)
                except HTTPException as exc:
                    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
            return None
        if len(decisions_fields) != 1 or not isinstance(
            decisions_field := decisions_fields[0], str
        ):
            return invalid
        try:
            sent = json.loads(decisions_field)
        except json.JSONDecodeError:
            return invalid
        if not isinstance(sent, list):
            return invalid
        if not sent:
            return invalid
        if field == "requirements":
            sent = [_sent_tool(requirement) for requirement in sent]
        pending = await run_in_threadpool(_pending, run_id)
        if pending is None or mismatch(pending, sent):
            return JSONResponse({"detail": MISMATCH}, status_code=409)
        if _any_expired(pending):
            return JSONResponse({"detail": EXPIRED}, status_code=409)
        return None
