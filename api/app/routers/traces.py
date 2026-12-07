"""Árvore de execução de um run: líder → membros → modelo e tools.

Lê os spans que o tracing do AgentOS grava no banco e devolve em formato
tipado para o painel; as rotas /traces do Agno ficam fora do OpenAPI que
gera os tipos do client.
"""

from datetime import datetime
from typing import Any

from agno.os.routers.traces.schemas import TraceDetail
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.authz import Scope, require_scopes, sees_everyone
from app.db import get_engine
from app.privacy import EXECUTION_ERROR, redact_text
from app.repositories.run import RunRepository
from app.repositories.user import emails_by_id

router = APIRouter(
    prefix="/api/v1/runs",
    tags=["traces"],
    dependencies=[Depends(require_scopes(Scope.METRICS_READ))],
)


class TraceSpan(BaseModel):
    id: str
    name: str
    # AGENT, TEAM, LLM, TOOL…
    type: str
    duration: str
    status: str
    start_time: datetime
    end_time: datetime
    input: str | None = None
    output: str | None = None
    error: str | None = None
    spans: list[TraceSpan] = Field(default_factory=list)

    @field_validator("spans", mode="before")
    @classmethod
    def folha_sem_filhos(cls, child_spans: Any) -> Any:
        # o Agno manda None nas folhas
        return child_spans or []


class RunTrace(BaseModel):
    trace_id: str
    run_id: str | None
    status: str
    duration: str
    total_spans: int
    error_count: int
    error_type: str | None = None
    error_request_id: str | None = None
    tree: list[TraceSpan]


def _load(db: Any, run_id: str) -> TraceDetail | None:
    """Trace do run com os spans montados em árvore; roda em thread (o banco do Agno é síncrono)."""
    trace = db.get_trace(run_id=run_id)
    if trace is None:
        return None
    return TraceDetail.from_trace_and_spans(trace, db.get_spans(trace_id=trace.trace_id))


def _load_error_diagnostics(run_id: str, user_id: str) -> tuple[str | None, str | None]:
    with Session(get_engine()) as session:
        return RunRepository(session).error_diagnostics(run_id, user_id)


@router.get("/{run_id}/trace", response_model=RunTrace)
async def get_run_trace(run_id: str, request: Request) -> RunTrace:
    """Árvore de execução do run para o painel; 404 com o tracing desligado."""
    db = getattr(request.app.state, "agno_db", None)
    if db is None:
        raise HTTPException(status_code=404, detail="Tracing desligado")
    detail = await run_in_threadpool(_load, db, run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Trace não encontrado para este run")
    # trace traz entrada e saída da conversa: mesma regra do Agno, só o dono ou admin
    owner = detail.user_id == getattr(request.state, "user_id", None)
    if not sees_everyone(request) and not owner:
        raise HTTPException(status_code=403, detail="Permissão insuficiente")
    error_type = error_request_id = None
    if sees_everyone(request) and detail.user_id:
        error_type, error_request_id = await run_in_threadpool(
            _load_error_diagnostics, run_id, detail.user_id
        )
    trace_data = detail.model_dump()
    return RunTrace(
        trace_id=trace_data["trace_id"],
        run_id=trace_data.get("run_id"),
        status=trace_data["status"],
        duration=trace_data["duration"],
        total_spans=trace_data["total_spans"],
        error_count=trace_data["error_count"],
        error_type=error_type,
        error_request_id=error_request_id,
        tree=[_public_span(node) for node in trace_data["tree"]],
    )


def _public_span(node: dict[str, Any]) -> TraceSpan:
    children = [_public_span(child) for child in node.get("spans") or []]
    data = dict(node)
    for key in ("name", "input", "output"):
        if isinstance(data.get(key), str):
            data[key] = redact_text(data[key], personal=True)
    data["error"] = EXECUTION_ERROR if node.get("error") else None
    return TraceSpan.model_validate({**data, "spans": children})


class ReviewEntry(BaseModel):
    step_id: str
    step_name: str | None = None
    decision: str
    by: str
    at: datetime
    feedback: str | None = None
    before: str | None = None
    after: str | None = None


@router.get("/{run_id}/reviews", response_model=list[ReviewEntry])
def get_run_reviews(run_id: str, request: Request) -> list[ReviewEntry]:
    """Decisões humanas do run do workflow (ADR-0028), na ordem em que aconteceram.

    O antes e depois da edição é conteúdo da conversa: mesma regra do trace, só o
    dono do run ou o owner.
    """
    with Session(get_engine()) as session:
        run_reviews = RunRepository(session).reviews(run_id)
        if run_reviews is None:
            raise HTTPException(status_code=404, detail="Run não encontrado")
        owner_id, entries = run_reviews
        if not sees_everyone(request) and owner_id != getattr(request.state, "user_id", None):
            raise HTTPException(status_code=403, detail="Permissão insuficiente")
        # o registro guarda o id, que não muda; o painel mostra o e-mail de agora
        emails = _emails(session, {str(entry.get("by")) for entry in entries})
    return [
        ReviewEntry.model_validate(
            {**entry, "by": emails.get(str(entry.get("by")), entry.get("by"))}
        )
        for entry in entries
    ]


_emails = emails_by_id
