"""Conversa inteira por sessão (ADR-0054): os turnos com versão, custo e avaliação."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from app.authz import Scope, require_scopes, sees_everyone
from app.db import SessionDep
from app.feedback import by_run as feedback_by_run
from app.knowledge.gaps import sources_by_run
from app.privacy import redact_text
from app.repositories.conversation import (
    MAX_TEXT_CHARS,
    Consumption,
    ConversationRepository,
    Texts,
)
from app.routers.runs import (
    RunFeedbackEntry,
    RunSourceEntry,
    can_rate,
    feedback_entries,
    source_entries,
)

router = APIRouter(
    prefix="/api/v1/sessions",
    tags=["sessions"],
    dependencies=[Depends(require_scopes(Scope.METRICS_READ))],
)

MAX_PAGE = 50


class SessionTurn(BaseModel):
    id: UUID
    run_id: str | None
    agent_config_id: UUID
    config_name: str
    kind: str
    # versão que respondeu; vazia nos runs de antes do canário
    version_number: int | None
    user_id: str
    status: str
    # vazios quando a conversa já saiu na retenção ou na exclusão do titular
    message: str | None
    answer: str | None
    # algum dos textos passou do teto e foi cortado
    truncated: bool
    duration_ms: int | None
    total_tokens: int
    cost: float | None
    # algum evento sem preço conhecido: o custo é o que se sabe
    cost_partial: bool
    feedback: list[RunFeedbackEntry]
    can_rate: bool
    # documentos das bases que embasaram a resposta
    sources: list[RunSourceEntry]
    created_at: datetime


class SessionDetail(BaseModel):
    session_id: str
    # whatsapp, slack ou web: as falas do atendente ficam na fila de conversas
    channel_kind: str | None
    total_turns: int
    started_at: datetime
    last_at: datetime
    total_tokens: int
    cost: float | None
    cost_partial: bool
    turns: list[SessionTurn]
    # passe em `before` para os turnos anteriores; vazio no começo da conversa
    next_before: UUID | None


def _not_found() -> HTTPException:
    """Mesma resposta para conversa inexistente e de outra pessoa."""
    return HTTPException(status_code=404, detail="Conversa não encontrada")


def _shown(text: str | None) -> str | None:
    """Texto do turno como na árvore de execução: cortado e com dado pessoal mascarado."""
    return None if text is None else redact_text(text[:MAX_TEXT_CHARS], personal=True)


@router.get("/{session_id}", response_model=SessionDetail)
def get_session_detail(
    session_id: str,
    request: Request,
    session: SessionDep,
    before: UUID | None = Query(default=None),  # noqa: B008
    limit: int = Query(default=20, ge=1, le=MAX_PAGE),
) -> SessionDetail:
    """Turnos da conversa, do mais novo ao mais antigo; quem não é owner vê só os próprios."""
    user_id = None if sees_everyone(request) else str(getattr(request.state, "user_id", None) or "")
    repo = ConversationRepository(session)
    totals = repo.totals(session_id, user_id)
    if totals is None:
        raise _not_found()
    found = repo.page(session_id, user_id, before=before, limit=limit)
    if found is None:
        raise _not_found()
    # o turno a mais só diz se há página seguinte
    runs, has_more = found[:limit], len(found) > limit
    run_ids = [run.run_id for run in runs if run.run_id]
    texts = repo.texts(run_ids)
    consumption = repo.consumption(run_ids)
    versions, configs = repo.versions(runs), repo.configs(runs)
    ratings = feedback_by_run(session, run_ids)
    sources = sources_by_run(session, run_ids)
    turns: list[SessionTurn] = []
    for run in runs:
        key = run.run_id or ""
        config = configs[run.agent_config_id]
        content = texts.get(key, Texts())
        used = consumption.get(key, Consumption())
        turns.append(
            SessionTurn(
                id=run.id,
                run_id=run.run_id,
                agent_config_id=config.id,
                config_name=config.name,
                kind=config.kind,
                version_number=versions.get(run.version_id) if run.version_id else None,
                user_id=run.user_id,
                status=run.status,
                message=_shown(content.message),
                answer=_shown(content.answer),
                truncated=any(
                    len(text or "") > MAX_TEXT_CHARS for text in (content.message, content.answer)
                ),
                duration_ms=run.duration_ms,
                total_tokens=used.tokens,
                cost=used.cost,
                cost_partial=used.partial,
                feedback=feedback_entries(ratings.get(key, []), request, run),
                can_rate=can_rate(request, config.kind, run),
                sources=source_entries(sources.get(key, []), request, run),
                created_at=run.created_at,
            )
        )
    return SessionDetail(
        session_id=session_id,
        channel_kind=repo.channel_kind(session_id),
        total_turns=totals.turns,
        started_at=totals.started_at,
        last_at=totals.last_at,
        total_tokens=totals.consumption.tokens,
        cost=totals.consumption.cost,
        cost_partial=totals.consumption.partial,
        turns=turns,
        next_before=runs[-1].id if has_more else None,
    )
