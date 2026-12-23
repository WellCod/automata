"""Avaliação de uma resposta pelo painel ou pelo integrador (ADR-0054)."""

from typing import Annotated, Self

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app import feedback
from app.authz import can_run, require_any_run, sees_conversation
from app.db import SessionDep
from app.integration_sessions import end_user_id, owns_session
from app.models.config import AgentConfig
from app.models.run import AgentRun

router = APIRouter(
    prefix="/api/v1/runs", tags=["feedback"], dependencies=[Depends(require_any_run)]
)

EndUserHeader = Annotated[
    str | None,
    Header(
        alias="X-Automata-End-User",
        description="Pessoa atrás do token, quando a conversa foi aberta com end_user",
    ),
]


class FeedbackInput(BaseModel):
    rating: feedback.Rating
    reason: feedback.Reason | None = Field(default=None, description="Só com nota ruim")
    comment: str | None = Field(default=None, max_length=feedback.MAX_COMMENT_CHARS)

    @model_validator(mode="after")
    def motivo_so_em_nota_ruim(self) -> Self:
        if self.reason is not None and self.rating != "bad":
            raise ValueError("Motivo só vale para nota ruim")
        return self


class FeedbackResult(BaseModel):
    run_id: str
    rating: feedback.Rating


def _not_found() -> HTTPException:
    """Mesma resposta para run inexistente, de outra pessoa, de teste ou etapa interna."""
    return HTTPException(status_code=404, detail="Resposta não encontrada")


def _rater(
    session: Session, request: Request, run_id: str, end_user: str | None
) -> tuple[AgentRun, str]:
    """O run e quem o avalia, só quando a pessoa pode avaliar aquela resposta."""
    actor = str(getattr(request.state, "user_id", None) or "panel")
    integration = actor.startswith("integration:")
    if integration and end_user is not None:
        try:
            end_user = end_user_id.validate_python(end_user)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Titular da sessão inválido") from exc
    run = feedback.rateable_run(session, run_id)
    if run is None:
        raise _not_found()
    config = session.get(AgentConfig, run.agent_config_id)
    if config is None or not can_run(request, config.kind, str(config.id)):
        raise _not_found()
    if integration:
        if run.user_id != actor or not owns_session(session, run.session_id, actor, end_user):
            raise _not_found()
        return run, f"{actor}:{end_user}" if end_user else actor
    if not sees_conversation(request, run.user_id):
        raise _not_found()
    return run, actor


@router.post("/{run_id}/feedback", response_model=FeedbackResult)
def rate_run(
    run_id: str,
    body: FeedbackInput,
    request: Request,
    session: SessionDep,
    end_user: EndUserHeader = None,
) -> FeedbackResult:
    """Avalia a resposta como boa ou ruim; mandar de novo troca a avaliação anterior."""
    run, rated_by = _rater(session, request, run_id, end_user)
    if run.status in feedback.UNFINISHED:
        raise HTTPException(status_code=409, detail="Esta execução não tem resposta para avaliar")
    integration = rated_by.startswith("integration:")
    try:
        feedback.save(
            session,
            run,
            rated_by=rated_by,
            own=integration or run.user_id == rated_by,
            source="integration" if integration else "panel",
            verdict=feedback.Verdict(body.rating, body.reason, body.comment),
        )
    except feedback.SubjectBeingErased as exc:
        raise HTTPException(
            status_code=409, detail="Os dados desta pessoa estão sendo apagados"
        ) from exc
    session.commit()
    return FeedbackResult(run_id=run_id, rating=body.rating)


@router.delete("/{run_id}/feedback", status_code=204)
def undo_rating(
    run_id: str, request: Request, session: SessionDep, end_user: EndUserHeader = None
) -> None:
    """Desfaz a própria avaliação."""
    _, rated_by = _rater(session, request, run_id, end_user)
    feedback.remove(session, run_id, rated_by)
    session.commit()
