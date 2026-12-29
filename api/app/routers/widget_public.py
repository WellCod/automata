"""Conversa do chat do site (ADR-0060), no app externo, fora do JWT.

Quem chama é o painel, em nome do navegador. A credencial do visitante chega num cabeçalho e
nunca passa pela URL, que vai para o log.
"""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import feedback
from app.channels import service
from app.channels.providers import Inbound
from app.db import SessionDep, get_engine
from app.models.channel import ChannelMessage
from app.models.widget import WidgetVisitor
from app.proxy import client_network, known_client_ip
from app.public_route import PublicRefused, PublicRoute
from app.schemas.widget import (
    WebSettings,
    WidgetConversation,
    WidgetFeedbackInput,
    WidgetFrame,
    WidgetFrameInput,
    WidgetMessageInput,
    WidgetOpened,
    WidgetSent,
    WidgetSessionInput,
    text_color,
)
from app.widget import chat, visitors

# por minuto. Os do canal vêm depois da origem ou da credencial: o id do canal é público, e
# quem só o conhece não esgota a cota de quem está conversando
FRAMES_PER_IP = 240
SESSIONS_PER_IP = 20
SESSIONS_PER_CHANNEL = 300
MESSAGES_PER_IP = 60
MESSAGES_PER_VISITOR = service.PER_SENDER_LIMIT
MESSAGES_PER_CHANNEL = 120
READS_PER_IP = 600
READS_PER_VISITOR = 60
DAY_S = 86_400
# parte do limite diário do canal que os anônimos de uma mesma rede podem usar
ANONYMOUS_NETWORK_SHARE = 4

router = APIRouter(prefix="/widget/{channel_id}", tags=["widget"], route_class=PublicRoute)


def _limit(request: Request, key: str, limit: int) -> None:
    request.app.state.rate_limiter.check(f"widget-{key}", limit=limit)


def _limit_ip(request: Request, action: str, limit: int) -> None:
    """Sem IP confiável (painel sem CLIENT_IP_HEADER) não há limite por IP: o do painel
    travaria todos os visitantes juntos. Sobram o do visitante e o do canal."""
    ip = known_client_ip(request)
    if ip is not None:
        _limit(request, f"{action}:ip:{client_network(ip)}", limit)


def _limit_day(request: Request, key: str, limit: int) -> None:
    try:
        request.app.state.rate_limiter.check(f"widget-day:{key}", limit=limit, window=DAY_S)
    except HTTPException as exc:
        if exc.status_code != 429:
            raise
        raise PublicRefused(
            429, "daily_limit", "O limite de mensagens de hoje foi atingido. Volte amanhã."
        ) from exc


def _limit_anonymous_network(request: Request, channel_id: UUID, settings: WebSettings) -> None:
    """Quanto os anônimos de uma rede usam do dia do canal.

    O anônimo abre outra sessão quando quer, e com ela o limite por visitante recomeça: sem
    esta conta, um só deixava o chat fora do ar para todos até o dia seguinte. Nunca fica
    abaixo do que o owner deu a um visitante.
    """
    ip = known_client_ip(request)
    if ip is None:
        return
    share = max(
        settings.daily_messages // ANONYMOUS_NETWORK_SHARE, settings.daily_messages_per_visitor
    )
    _limit_day(request, f"network:{channel_id}:{client_network(ip)}", share)


def _limit_message(request: Request, visitor: WidgetVisitor, settings: WebSettings) -> None:
    """Limites da mensagem, do mais estreito ao mais largo."""
    channel_id = visitor.channel_id
    # a pessoa identificada tem um limite só, mesmo com vários aparelhos
    _limit(request, f"message:{visitor.user_id}", MESSAGES_PER_VISITOR)
    _limit(request, f"message:channel:{channel_id}", MESSAGES_PER_CHANNEL)
    _limit_day(request, visitor.user_id, settings.daily_messages_per_visitor)
    if not visitor.identified:
        _limit_anonymous_network(request, channel_id, settings)
    # por último: a mensagem recusada antes não conta no limite que é de todos
    _limit_day(request, f"channel:{channel_id}", settings.daily_messages)


@router.post("/frame", response_model=WidgetFrame)
def open_frame(
    channel_id: UUID, body: WidgetFrameInput, request: Request, session: SessionDep
) -> WidgetFrame:
    """Aparência e sites que podem enquadrar, só para uma origem da lista do canal."""
    _limit_ip(request, "frame", FRAMES_PER_IP)
    site = visitors.live_channel(session, channel_id)
    if not visitors.origin_allowed(site.settings, body.origin):
        raise visitors.not_found()
    return WidgetFrame(
        title=site.settings.title,
        color=site.settings.color,
        text_color=text_color(site.settings.color),
        position=site.settings.position,
        origins=visitors.allowed_origins(site.settings),
        ticket=visitors.issue_ticket(channel_id, body.origin),
    )


@router.post("/session", response_model=WidgetOpened)
def open_session(
    channel_id: UUID,
    body: WidgetSessionInput,
    request: Request,
    session: SessionDep,
    x_widget_visitor: str = Header(default=""),
) -> WidgetOpened:
    """Abre a sessão, anônima ou da pessoa que o site assinou, e fecha a que veio no cabeçalho.

    A conversa anônima não passa para a pessoa identificada: num aparelho dividido, ela
    levaria a conversa de outra.
    """
    _limit_ip(request, "session", SESSIONS_PER_IP)
    site = visitors.live_channel(session, channel_id)
    visitors.check_ticket(site, body.ticket)
    _limit(request, f"session:channel:{channel_id}", SESSIONS_PER_CHANNEL)
    visitor, credential = visitors.enter(session, site, body.identity)
    if x_widget_visitor:
        visitors.leave(session, channel_id, x_widget_visitor)
    session.commit()
    conversation = chat.view(session, site.settings, visitor)
    return WidgetOpened(**conversation.model_dump(), credential=credential)


@router.get("/conversation", response_model=WidgetConversation)
def read_conversation(
    channel_id: UUID, request: Request, session: SessionDep, x_widget_visitor: str = Header("")
) -> WidgetConversation:
    """A conversa do próprio visitante; a página repete a leitura para ver a resposta."""
    _limit_ip(request, "read", READS_PER_IP)
    site = visitors.live_channel(session, channel_id)
    visitor = visitors.identify(session, channel_id, x_widget_visitor)
    _limit(request, f"read:{visitor.id}", READS_PER_VISITOR)
    return chat.view(session, site.settings, visitor)


def _already_saved(channel_id: UUID, external_id: str) -> bool:
    with Session(get_engine()) as session:
        found = select(ChannelMessage.id).where(
            ChannelMessage.channel_id == channel_id, ChannelMessage.external_id == external_id
        )
        return session.scalar(found) is not None


@router.post("/messages", response_model=WidgetSent, status_code=202)
async def send_message(
    channel_id: UUID,
    body: WidgetMessageInput,
    request: Request,
    background: BackgroundTasks,
    x_widget_visitor: str = Header(default=""),
) -> WidgetSent:
    """Grava a mensagem na fila do canal e responde em segundo plano, como um webhook."""

    def admit() -> list[service.Accepted]:
        _limit_ip(request, "message", MESSAGES_PER_IP)
        with Session(get_engine(), expire_on_commit=False) as session:
            site = visitors.live_channel(session, channel_id)
            visitor = visitors.identify(session, channel_id, x_widget_visitor)
            # o id do cliente só vale dentro da sessão dele: o de outro não o bloqueia
            external_id = f"{visitor.id}:{body.client_id}"
            if _already_saved(channel_id, external_id):
                return []
            _limit_message(request, visitor, site.settings)
            visitor.last_seen_at = datetime.now(UTC)
            session.commit()
        key = chat.conversation_key(visitor)
        inbound = Inbound(
            external_id=external_id,
            conversation_key=key,
            sender=key,
            text=body.text,
            reply_to={"visitor": key},
        )
        accepted = service.accept(channel_id, [inbound])
        if not accepted and not _already_saved(channel_id, external_id):
            # o titular está sendo apagado
            raise visitors.ended()
        return accepted

    accepted = await run_in_threadpool(admit)
    if accepted:
        # os limites já foram conferidos na entrada: aqui não há outro
        background.add_task(service.process, channel_id, accepted)
    return WidgetSent(ended=any(item.command == service.EXIT for item in accepted))


@router.put("/messages/{message_id}/feedback", status_code=204)
def rate_answer(
    channel_id: UUID,
    message_id: UUID,
    body: WidgetFeedbackInput,
    request: Request,
    session: SessionDep,
    x_widget_visitor: str = Header(default=""),
) -> Response:
    """Nota de uma resposta da própria conversa; a nova troca a anterior."""
    _limit_ip(request, "message", MESSAGES_PER_IP)
    visitors.live_channel(session, channel_id)
    visitor = visitors.identify(session, channel_id, x_widget_visitor)
    _limit(request, f"rate:{visitor.user_id}", MESSAGES_PER_VISITOR)
    run_id = chat.rated_run_id(session, visitor, message_id)
    run = feedback.rateable_run(session, run_id) if run_id else None
    if run is None or run.user_id != visitor.user_id or run.status in feedback.UNFINISHED:
        raise PublicRefused(404, "not_found", "Resposta não encontrada.")
    try:
        feedback.save(
            session,
            run,
            rated_by=visitor.user_id,
            own=True,
            source="channel",
            verdict=feedback.Verdict(body.rating),
        )
    except feedback.SubjectBeingErased as exc:
        raise visitors.ended() from exc
    session.commit()
    return Response(status_code=204)
