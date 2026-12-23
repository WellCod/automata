"""Conversa do visitante do link de teste (ADR-0059), no app externo, fora do JWT.

Quem chama é o painel, em nome do navegador. O segredo do link e a senha chegam no corpo, e a
credencial do visitante, num cabeçalho: nada disso passa pela URL, que vai para o log.
"""

from collections.abc import Callable, Coroutine
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.db import SessionDep
from app.feedback import UNFINISHED, SubjectBeingErased, Verdict, save
from app.models.share import ShareLink, ShareVisitor
from app.proxy import known_client_ip
from app.schemas.share import (
    ShareComment,
    VisitorConversation,
    VisitorFeedbackInput,
    VisitorMessageInput,
    VisitorOpened,
    VisitorOpenInput,
    VisitorReply,
    VisitorTurn,
)
from app.share import chat, links

# a maior mensagem aceita, em UTF-8 e com o JSON em volta
MAX_BODY = 64 * 1024
HISTORY_TURNS = 100

# por minuto. O do link vem depois de o segredo ou a credencial conferir: quem só sabe o id
# do link não consegue esgotar a cota de quem tem o endereço
OPEN_PER_IP = 20
OPEN_PER_LINK = 30
PASSWORD_PER_IP = 5
PASSWORD_PER_LINK = 15
MESSAGES_PER_IP = 20
MESSAGES_PER_LINK = 30
READS_PER_IP = 120


async def _read_bounded(request: Request) -> None:
    """Lê o corpo até o teto e o deixa pronto para o FastAPI, que não limita tamanho."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY:
            raise links.ShareRefused(413, "too_long", "Mensagem grande demais.")
        chunks.append(chunk)
    request._body = b"".join(chunks)


class SharePublicRoute(APIRoute):
    """Recusa no formato que a página entende, sem repetir o que foi enviado."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            headers = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"}
            try:
                await _read_bounded(request)
                response = await handler(request)
            except links.ShareRefused as refused:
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


router = APIRouter(prefix="/share/{link_id}", tags=["share"], route_class=SharePublicRoute)


def _limit(request: Request, action: str, *, per_ip: int, link: tuple[UUID, int] | None) -> None:
    """Limite por IP e, depois de a pessoa provar que tem o link, pelo link inteiro.

    Sem IP confiável (painel sem CLIENT_IP_HEADER) sobra só o do link: limitar pelo IP do
    painel travaria todos os visitantes juntos.
    """
    limiter = request.app.state.rate_limiter
    ip = known_client_ip(request)
    if link is None:
        if ip is not None:
            limiter.check(f"share-{action}:{ip}", limit=per_ip)
        return
    link_id, per_link = link
    limiter.check(f"share-{action}:link:{link_id}", limit=per_link)


def _conversation(session: Session, link: ShareLink, visitor: ShareVisitor) -> VisitorConversation:
    turns: list[VisitorTurn] = []
    for turn in chat.history(session, link.id, visitor.user_id, HISTORY_TURNS):
        status, text = chat.visible_reply(turn.run.status, turn.run.blocked_by, turn.answer)
        turns.append(
            VisitorTurn(
                run_id=turn.run.run_id or "",
                status=status,
                text=text,
                message=turn.message or "",
                feedback=ShareComment.model_validate(turn.feedback, from_attributes=True)
                if turn.feedback is not None
                else None,
            )
        )
    return VisitorConversation(
        title=link.title,
        code=visitor.user_id,
        expires_at=link.expires_at,
        messages_left=max(link.max_messages - link.messages_used, 0),
        turns=turns,
    )


@router.post("/open", response_model=VisitorOpened)
def open_link(
    link_id: UUID, body: VisitorOpenInput, request: Request, session: SessionDep
) -> VisitorOpened:
    """Troca o segredo do link, e a senha quando há, por um visitante novo."""
    _limit(request, "open", per_ip=OPEN_PER_IP, link=None)
    link = links.check_secret(session, link_id, body.secret)
    _limit(request, "open", per_ip=OPEN_PER_IP, link=(link_id, OPEN_PER_LINK))
    if link.password_hash is not None and body.password:
        _limit(request, "password", per_ip=PASSWORD_PER_IP, link=None)
        _limit(request, "password", per_ip=PASSWORD_PER_IP, link=(link_id, PASSWORD_PER_LINK))
    links.check_password(link, body.password)
    visitor, credential = links.enter(session, link_id)
    session.commit()
    conversation = _conversation(session, link, visitor)
    return VisitorOpened(**conversation.model_dump(), credential=credential)


@router.get("/conversation", response_model=VisitorConversation)
def read_conversation(
    link_id: UUID, request: Request, session: SessionDep, x_share_visitor: str = Header(default="")
) -> VisitorConversation:
    """A conversa do próprio visitante, para a página recarregada."""
    _limit(request, "read", per_ip=READS_PER_IP, link=None)
    link, visitor = links.identify(session, link_id, x_share_visitor)
    return _conversation(session, link, visitor)


@router.post("/messages", response_model=VisitorReply)
async def send_message(
    link_id: UUID,
    body: VisitorMessageInput,
    request: Request,
    x_share_visitor: str = Header(default=""),
) -> VisitorReply:
    """Responde uma mensagem. A reserva sai antes do run e não volta se ele falhar."""

    def admit() -> links.Turn:
        _limit(request, "message", per_ip=MESSAGES_PER_IP, link=None)
        return links.reserve(
            link_id,
            x_share_visitor,
            lambda: _limit(
                request, "message", per_ip=MESSAGES_PER_IP, link=(link_id, MESSAGES_PER_LINK)
            ),
        )

    turn = await run_in_threadpool(admit)
    reply = await chat.answer(turn, body.text)
    return VisitorReply(run_id=reply.run_id, status=reply.status, text=reply.text)


@router.put("/messages/{run_id}/feedback", status_code=204)
def comment_answer(
    link_id: UUID,
    run_id: UUID,
    body: VisitorFeedbackInput,
    request: Request,
    session: SessionDep,
    x_share_visitor: str = Header(default=""),
) -> Response:
    """Nota e comentário de uma resposta da própria conversa; o novo troca o anterior."""
    _limit(request, "message", per_ip=MESSAGES_PER_IP, link=None)
    link, visitor = links.identify(session, link_id, x_share_visitor)
    _limit(request, "comment", per_ip=MESSAGES_PER_IP, link=(link_id, MESSAGES_PER_LINK))
    run = session.scalars(chat.run_of_visitor(link.id, visitor.user_id, str(run_id))).first()
    if run is None or run.status in UNFINISHED:
        raise links.ShareRefused(404, "not_found", "Resposta não encontrada.")
    try:
        save(
            session,
            run,
            rated_by=visitor.user_id,
            own=True,
            source="share",
            verdict=Verdict(body.rating, body.reason, body.comment),
        )
    except SubjectBeingErased as exc:
        raise links.unavailable() from exc
    session.commit()
    return Response(status_code=204)
