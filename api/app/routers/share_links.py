"""Links de teste de um agente, time ou workflow (ADR-0059), para quem edita."""

import logging
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from app.audit import note
from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.feedback import anonymized
from app.models.config import AgentConfig, AgentConfigVersion
from app.models.feedback import RunFeedback
from app.models.run import AgentRun
from app.models.share import ShareLink, ShareVisitor
from app.repositories.config import ConfigRepository
from app.routers.configs import require_mcp_version_policy
from app.schemas.share import (
    LinkStatus,
    ShareComment,
    ShareLinkCreated,
    ShareLinkInput,
    ShareLinkPreview,
    ShareLinkResponse,
    ShareTurnPage,
    ShareTurnResponse,
)
from app.settings import get_settings
from app.share import chat, links
from app.share.budget import spent

logger = logging.getLogger(__name__)


class ShareLinkRoute(APIRoute):
    """422 sem o valor recusado: o padrão devolveria a senha do link na resposta."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                fields = sorted({str(error["loc"][-1]) for error in exc.errors()})
                raise HTTPException(
                    status_code=422, detail=f"Confira os campos: {', '.join(fields)}"
                ) from exc

        return handle


# a leitura traz a conversa do visitante: nada aqui é de viewer nem de token de integração
router = APIRouter(
    prefix="/api/v1/configs/{config_id}/share-links",
    tags=["share-links"],
    dependencies=[Depends(require_scopes(Scope.CONFIGS_WRITE))],
    route_class=ShareLinkRoute,
)

MAX_PAGE = 50


def _config_or_404(session: Session, config_id: UUID) -> AgentConfig:
    config = ConfigRepository(session).get_config(config_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Config não encontrada")
    return config


def _link_or_404(session: Session, config_id: UUID, link_id: UUID) -> ShareLink:
    link = session.get(ShareLink, link_id)
    if link is None or link.config_id != config_id:
        raise HTTPException(status_code=404, detail="Link não encontrado")
    return link


def _status(link: ShareLink, spent_usd: float) -> LinkStatus:
    if link.revoked_at is not None:
        return "revoked"
    if link.expires_at <= datetime.now(UTC):
        return "expired"
    if link.messages_used >= link.max_messages or spent_usd >= float(link.max_cost_usd):
        return "exhausted"
    return "active"


def _response(session: Session, link: ShareLink) -> ShareLinkResponse:
    version = session.get(AgentConfigVersion, link.version_id)
    spent_usd = spent(session, link.id)
    visitors = session.scalar(
        select(func.count()).select_from(ShareVisitor).where(ShareVisitor.link_id == link.id)
    )
    comments = session.scalar(
        select(func.count())
        .select_from(RunFeedback)
        .join(AgentRun, AgentRun.run_id == RunFeedback.run_id)
        .where(
            AgentRun.share_link_id == link.id,
            AgentRun.parent_run_id.is_(None),
            RunFeedback.source == "share",
            RunFeedback.rating.is_not(None),
        )
    )
    return ShareLinkResponse(
        id=link.id,
        title=link.title,
        version_id=link.version_id,
        version_number=version.version_number if version is not None else 0,
        status=_status(link, spent_usd),
        has_password=link.password_hash is not None,
        max_messages=link.max_messages,
        messages_used=link.messages_used,
        max_cost_usd=float(link.max_cost_usd),
        spent_usd=spent_usd,
        visitors=int(visitors or 0),
        comments=int(comments or 0),
        accepted_tools=link.accepted_tools,
        created_at=link.created_at,
        expires_at=link.expires_at,
        revoked_at=link.revoked_at,
    )


@router.get("", response_model=list[ShareLinkResponse])
def list_links(config_id: UUID, session: SessionDep) -> list[ShareLinkResponse]:
    """Links do recurso, do mais novo ao mais antigo, sem o endereço."""
    _config_or_404(session, config_id)
    rows = session.scalars(
        select(ShareLink)
        .where(ShareLink.config_id == config_id)
        .order_by(ShareLink.created_at.desc())
        .limit(100)
    )
    return [_response(session, link) for link in rows]


@router.get("/preview", response_model=ShareLinkPreview)
def preview_link(
    config_id: UUID, version_id: UUID, request: Request, session: SessionDep
) -> ShareLinkPreview:
    """Ferramentas que o visitante alcançaria nesta versão, para o aceite antes de criar."""
    config = _config_or_404(session, config_id)
    try:
        found = links.preview(session, config_id, version_id)
    except links.LinkProblem as problem:
        raise HTTPException(status_code=problem.status, detail=str(problem)) from problem
    blocked_by = found.problem
    try:
        require_mcp_version_policy(request, config, version_id, session)
    except HTTPException as refusal:
        blocked_by = str(refusal.detail)
    return ShareLinkPreview(writes=found.writes, removed=found.removed, problem=blocked_by)


@router.post("", response_model=ShareLinkCreated, status_code=201)
def create_link(
    config_id: UUID, body: ShareLinkInput, request: Request, session: SessionDep
) -> ShareLinkCreated:
    """Cria o link de uma versão fixa. O endereço com o segredo só existe nesta resposta."""
    config = ConfigRepository(session).get_config_to_link(config_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Config não encontrada")
    # o link põe a versão na mão de quem não tem conta: vale a regra da publicação
    require_mcp_version_policy(request, config, body.version_id, session)
    try:
        link, secret = links.create(
            session,
            config,
            version_id=body.version_id,
            title=body.title,
            expires_in_days=body.expires_in_days,
            max_messages=body.max_messages,
            max_cost_usd=body.max_cost_usd,
            password=body.password,
            accepted_tools=body.accepted_tools,
            created_by=str(getattr(request.state, "user_id", None) or "panel"),
        )
    except links.LinkProblem as problem:
        raise HTTPException(status_code=problem.status, detail=str(problem)) from problem
    session.commit()
    created = _response(session, link)
    note(
        request,
        share_link_id=link.id,
        version_id=link.version_id,
        expires_at=link.expires_at.isoformat(),
        max_messages=link.max_messages,
        max_cost_usd=float(link.max_cost_usd),
        has_password=created.has_password,
        accepted_tools=link.accepted_tools,
    )
    logger.info("link de teste criado", extra={"link_id": str(link.id)})
    # sem PUBLIC_URL o endereço sai relativo e o painel completa com o próprio
    base = get_settings().public_url.rstrip("/")
    return ShareLinkCreated(**created.model_dump(), link=f"{base}/teste/{link.id}#{secret}")


@router.delete("/{link_id}", status_code=204)
def revoke_link(config_id: UUID, link_id: UUID, request: Request, session: SessionDep) -> Response:
    """Revoga na hora. As conversas e os comentários continuam para a equipe."""
    link = _link_or_404(session, config_id, link_id)
    links.revoke(session, link)
    note(request, share_link_id=link.id)
    session.commit()
    logger.info("link de teste revogado", extra={"link_id": str(link_id)})
    return Response(status_code=204)


@router.get("/{link_id}/turns", response_model=ShareTurnPage)
def list_turns(
    config_id: UUID,
    link_id: UUID,
    session: SessionDep,
    before: UUID | None = None,
    commented: bool = False,
    limit: int = Query(default=20, ge=1, le=MAX_PAGE),
) -> ShareTurnPage:
    """Mensagens dos visitantes com o comentário de cada uma, da mais nova à mais antiga.

    O visitante foi avisado de que a equipe lê; dado pessoal sai mascarado.
    """
    config = _config_or_404(session, config_id)
    _link_or_404(session, config_id, link_id)
    query = chat.runs_of(link_id)
    if commented:
        query = query.where(
            AgentRun.run_id.in_(
                select(RunFeedback.run_id).where(
                    RunFeedback.source == "share", RunFeedback.rating.is_not(None)
                )
            )
        )
    if before is not None:
        cursor = session.execute(
            select(AgentRun.created_at, AgentRun.id).where(
                AgentRun.id == before, AgentRun.share_link_id == link_id
            )
        ).first()
        if cursor is None:
            raise HTTPException(status_code=404, detail="Mensagem não encontrada")
        query = query.where(tuple_(AgentRun.created_at, AgentRun.id) < tuple_(*cursor))
    runs = session.scalars(
        query.order_by(AgentRun.created_at.desc(), AgentRun.id.desc()).limit(limit + 1)
    ).all()
    page = runs[:limit]
    turns = [
        ShareTurnResponse(
            id=turn.run.id,
            run_id=turn.run.run_id,
            visitor=None if anonymized(turn.run) else turn.run.user_id,
            status=turn.run.status,
            message=chat.shown(turn.message),
            answer=chat.shown(turn.answer),
            feedback=ShareComment.model_validate(turn.feedback, from_attributes=True)
            if turn.feedback is not None
            else None,
            can_become_case=config.kind != "workflow"
            and turn.run.status == "success"
            and turn.message is not None,
            created_at=turn.run.created_at,
        )
        for turn in chat.past_turns(session, page)
    ]
    return ShareTurnPage(turns=turns, next_before=page[-1].id if len(runs) > limit else None)
