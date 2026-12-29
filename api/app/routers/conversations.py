"""Conversas dos canais para quem atende (ADR-0044): assumir, responder, devolver ao
agente e encerrar. Owner e editor (`conversations:handle`)."""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from starlette.concurrency import run_in_threadpool

from app import outbound
from app.audit import note
from app.authz import Scope, require_scopes
from app.channels import activity, locks, providers, service, templates, window
from app.data_subjects import erase_in_progress
from app.db import SessionDep
from app.models.channel import Channel, ChannelConversation, ChannelMessage
from app.repositories.user import emails_by_id
from app.secrets import decrypt_json
from app.widget.visitors import is_listening

router = APIRouter(
    prefix="/api/v1/conversations",
    tags=["conversations"],
    dependencies=[Depends(require_scopes(Scope.CONVERSATIONS_HANDLE))],
)

Status = Literal["bot", "human", "closed"]
MAX_MESSAGES = 200
LEAVING = "Esta pessoa pediu para sair. O canal não a procura mais"


class ConversationSummary(BaseModel):
    id: UUID
    channel_id: UUID
    channel_name: str
    channel_kind: str
    user_id: str
    status: str
    assigned_to: str | None
    assigned_label: str | None
    handoff_reason: str | None
    last_message: str | None
    last_message_at: datetime


class MessageResponse(BaseModel):
    id: UUID
    direction: str
    author: str
    author_label: str | None
    text: str
    status: str
    error: str | None
    created_at: datetime
    # o texto veio de um áudio transcrito, ou o áudio ainda está sem texto (ADR-0061)
    from_audio: bool = False
    # nome do modelo aprovado, quando a mensagem saiu de um
    template: str | None = None


class ConversationDetail(ConversationSummary):
    messages: list[MessageResponse]
    # falso no WhatsApp com a janela de 24 horas fechada: só modelo de mensagem sai
    free_text_allowed: bool
    # fim da janela; vazio no Slack e no site, que não têm uma, e com ela fechada
    window_closes_at: datetime | None
    # o canal tem a conta do WhatsApp Business, de onde os modelos são lidos
    templates_available: bool
    # no chat do site a resposta só é vista com a página do visitante ainda aberta na sessão;
    # nos outros canais ela chega ao aplicativo da pessoa
    visitor_reachable: bool


class ReplyInput(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class TemplateVariable(BaseModel):
    key: str
    part: Literal["header", "body"]
    name: str
    example: str | None


class MessageTemplate(BaseModel):
    name: str
    language: str
    category: str
    header: str | None
    body: str
    footer: str | None
    buttons: list[str]
    variables: list[TemplateVariable]
    # motivo de não dar para enviar por aqui
    unsupported: str | None


class TemplateList(BaseModel):
    templates: list[MessageTemplate]
    # a conta tem mais modelos do que a leitura alcança
    truncated: bool


class TemplateInput(BaseModel):
    # o mesmo id não manda duas vezes: a tela gera um por preenchimento
    request_id: UUID
    name: str = Field(min_length=1, max_length=512)
    language: str = Field(min_length=1, max_length=16)
    # chave da variável -> texto; a quantidade e o tamanho são conferidos contra o modelo
    values: dict[Annotated[str, Field(max_length=80)], Annotated[str, Field(max_length=1024)]] = (
        Field(default_factory=dict, max_length=100)
    )


def _actor(request: Request) -> str:
    """Quem fez a ação; "panel" quando a requisição não traz usuário."""
    return str(getattr(request.state, "user_id", None) or "panel")


def _summaries(
    session: SessionDep, rows: list[tuple[ChannelConversation, Channel]]
) -> list[ConversationSummary]:
    """Resumo de cada conversa com a última mensagem e o e-mail de quem atende."""
    conversation_ids = [conversation.id for conversation, _ in rows]
    last_text_by_conversation: dict[UUID, str] = {}
    if conversation_ids:
        # última mensagem de cada conversa numa consulta só: numera por conversa, da mais
        # nova para a mais velha, e fica com a primeira
        ranked_messages = (
            select(
                ChannelMessage.conversation_id,
                ChannelMessage.text,
                func.row_number()
                .over(
                    partition_by=ChannelMessage.conversation_id,
                    order_by=desc(ChannelMessage.created_at),
                )
                .label("n"),
            )
            .where(ChannelMessage.conversation_id.in_(conversation_ids))
            .subquery()
        )
        last_text_by_conversation = {
            conversation_id: text
            for conversation_id, text in session.execute(
                select(ranked_messages.c.conversation_id, ranked_messages.c.text).where(
                    ranked_messages.c.n == 1
                )
            )
        }
    labels = emails_by_id(
        session, {conversation.assigned_to for conversation, _ in rows if conversation.assigned_to}
    )
    return [
        ConversationSummary(
            id=conversation.id,
            channel_id=channel.id,
            channel_name=channel.name,
            channel_kind=channel.kind,
            user_id=conversation.user_id,
            status=conversation.status,
            assigned_to=conversation.assigned_to,
            assigned_label=labels.get(conversation.assigned_to)
            if conversation.assigned_to
            else None,
            handoff_reason=conversation.handoff_reason,
            last_message=(last_text_by_conversation.get(conversation.id) or "")[:200] or None,
            last_message_at=conversation.last_message_at,
        )
        for conversation, channel in rows
    ]


def _load(
    session: SessionDep, conversation_id: UUID, lock: bool = False
) -> tuple[ChannelConversation, Channel]:
    """Conversa e canal dela; com `lock`, trava a conversa contra duas ações ao mesmo tempo."""
    conversation = session.get(ChannelConversation, conversation_id, with_for_update=lock)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    channel = session.get(Channel, conversation.channel_id)
    assert channel is not None
    return conversation, channel


def _detail(
    session: SessionDep, conversation: ChannelConversation, channel: Channel
) -> ConversationDetail:
    """Resumo mais as últimas mensagens em ordem cronológica, com o e-mail do atendente."""
    (summary,) = _summaries(session, [(conversation, channel)])
    messages = list(
        session.scalars(
            select(ChannelMessage)
            .where(ChannelMessage.conversation_id == conversation.id)
            .order_by(desc(ChannelMessage.created_at))
            .limit(MAX_MESSAGES)
        )
    )[::-1]
    # mensagem do atendente vem com autor `attendant:<user_id>`
    attendants = {
        message.author.removeprefix("attendant:")
        for message in messages
        if message.author.startswith("attendant:")
    }
    labels = emails_by_id(session, attendants)
    is_whatsapp = channel.kind == "whatsapp"
    closes_at = window.closes_at(session, conversation.id) if is_whatsapp else None
    return ConversationDetail(
        **summary.model_dump(),
        free_text_allowed=not is_whatsapp or closes_at is not None,
        window_closes_at=closes_at,
        templates_available=is_whatsapp and channel.business_account_id is not None,
        visitor_reachable=channel.kind != "web" or is_listening(session, conversation.user_id),
        messages=[
            MessageResponse(
                id=message.id,
                direction=message.direction,
                author=message.author,
                author_label=labels.get(message.author.removeprefix("attendant:"))
                if message.author.startswith("attendant:")
                else None,
                text=message.text,
                status=message.status,
                error=message.error,
                created_at=message.created_at,
                from_audio=bool((message.meta or {}).get("from_audio")),
                template=((message.meta or {}).get("template") or {}).get("name"),
            )
            for message in messages
        ],
    )


@router.get("", response_model=list[ConversationSummary])
def list_conversations(
    session: SessionDep,
    status: Status | None = None,
    channel_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ConversationSummary]:
    """Conversas por status e canal: as com atendente, da que espera há mais tempo à mais nova.

    As outras vêm da mais recente à mais antiga.
    """
    query = select(ChannelConversation, Channel).join(
        Channel, Channel.id == ChannelConversation.channel_id
    )
    if status:
        query = query.where(ChannelConversation.status == status)
    if channel_id:
        query = query.where(ChannelConversation.channel_id == channel_id)
    # com o corte do `limit`, a ordem inversa escondia justamente quem mais esperava
    order = (
        ChannelConversation.last_message_at.asc()
        if status == "human"
        else ChannelConversation.last_message_at.desc()
    )
    rows = session.execute(query.order_by(order).limit(limit)).all()
    return _summaries(session, [(conversation, channel) for conversation, channel in rows])


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: UUID, session: SessionDep) -> ConversationDetail:
    conversation, channel = _load(session, conversation_id)
    return _detail(session, conversation, channel)


@router.post("/{conversation_id}/take", response_model=ConversationDetail)
def take(conversation_id: UUID, request: Request, session: SessionDep) -> ConversationDetail:
    """O atendente assume: o agente para de responder até a conversa ser devolvida."""
    conversation, channel = _load(session, conversation_id, lock=True)
    note(request, status_before=conversation.status, status_after="human")
    # trocar de atendente não é uma passagem nova
    was_with_person = conversation.status == "human"
    conversation.status = "human"
    conversation.assigned_to = _actor(request)
    conversation.handoff_reason = conversation.handoff_reason or "assumida no painel"
    activity.record(session, conversation.id, conversation.channel_id, handed_off=True)
    has_delivery = not was_with_person and service.announce_handoff(session, conversation, channel)
    session.commit()
    if has_delivery:
        outbound.wake()
    return _detail(session, conversation, channel)


@router.post("/{conversation_id}/release", response_model=ConversationDetail)
def release(conversation_id: UUID, request: Request, session: SessionDep) -> ConversationDetail:
    """Devolve ao agente: a próxima mensagem do cliente é respondida por ele."""
    conversation, channel = _load(session, conversation_id, lock=True)
    note(request, status_before=conversation.status, status_after="bot")
    conversation.status = "bot"
    conversation.assigned_to = None
    conversation.handoff_reason = None
    session.commit()
    return _detail(session, conversation, channel)


@router.post("/{conversation_id}/close", response_model=ConversationDetail)
def close(conversation_id: UUID, request: Request, session: SessionDep) -> ConversationDetail:
    """Encerra a conversa, registrando o status anterior na trilha."""
    conversation, channel = _load(session, conversation_id, lock=True)
    note(request, status_before=conversation.status, status_after="closed")
    conversation.status = "closed"
    session.commit()
    return _detail(session, conversation, channel)


def _assign_if_free(session: SessionDep, conversation: ChannelConversation, actor: str) -> None:
    """Fica com a conversa sem dono; 409 se outra pessoa chegou primeiro."""
    session.refresh(conversation, with_for_update=True)
    if conversation.assigned_to not in (None, actor):
        session.rollback()
        raise HTTPException(
            status_code=409, detail="Outra pessoa está atendendo. Assuma a conversa para responder"
        )
    conversation.assigned_to = actor
    session.commit()


def _require_handling(conversation: ChannelConversation, actor: str) -> None:
    """Só quem está com a conversa fala por ela."""
    if conversation.status != "human":
        raise HTTPException(status_code=409, detail="Assuma a conversa antes de responder")
    if conversation.assigned_to not in (None, actor):
        # dois atendentes no mesmo cliente se atropelam; assumir troca de mãos às claras
        raise HTTPException(
            status_code=409, detail="Outra pessoa está atendendo. Assuma a conversa para responder"
        )


@router.post("/{conversation_id}/reply", response_model=ConversationDetail)
async def reply(
    conversation_id: UUID, body: ReplyInput, request: Request, session: SessionDep
) -> ConversationDetail:
    """Resposta do atendente ao cliente pelo canal; só com a conversa assumida."""
    # a sessão é síncrona: cada acesso ao banco vai para a thread, fora do event loop
    conversation, channel = await run_in_threadpool(_load, session, conversation_id)
    actor = _actor(request)
    _require_handling(conversation, actor)
    if conversation.assigned_to is None:
        # antes do envio, para o segundo atendente já ser recusado
        await run_in_threadpool(_assign_if_free, session, conversation, actor)
    last_in = await run_in_threadpool(window.last_inbound, session, conversation.id)
    # o destino da resposta (telefone ou canal do Slack) vem da última mensagem recebida
    reply_to = (last_in.meta or {}).get("reply_to") if last_in is not None else None
    if not reply_to:
        raise HTTPException(status_code=409, detail="A conversa não tem mensagem do cliente")
    if channel.kind == "whatsapp" and not await run_in_threadpool(
        window.closes_at, session, conversation.id
    ):
        raise HTTPException(status_code=409, detail=window.CLOSED_MESSAGE)
    delivered, error = await run_in_threadpool(
        service.deliver,
        channel,
        conversation.id,
        reply_to,
        body.text.strip(),
        f"attendant:{actor}",
        # numa thread do Slack a resposta é de quem falou por último, e não de quem a abriu
        sender_id=(last_in.meta or {}).get("sender") if last_in is not None else None,
    )
    if not delivered:
        if error and error.endswith(providers.WINDOW_CLOSED):
            # a conta da Meta fechou antes da nossa: o detalhe seguinte já vem com a janela fechada
            raise HTTPException(status_code=409, detail=window.CLOSED_MESSAGE)
        raise HTTPException(status_code=502, detail=f"O canal recusou a resposta: {error}")
    # a mensagem enviada foi gravada em outra sessão; recarrega para o detalhe trazê-la
    session.expire_all()
    return await run_in_threadpool(_detail, session, conversation, channel)


def _account_or_409(channel: Channel) -> str:
    if channel.kind != "whatsapp":
        raise HTTPException(status_code=409, detail="Só o WhatsApp tem modelos de mensagem")
    if channel.business_account_id is None:
        raise HTTPException(
            status_code=409,
            detail="Falta o ID da conta do WhatsApp Business no canal. O owner preenche em Canais",
        )
    return channel.business_account_id


@router.get("/{conversation_id}/templates", response_model=TemplateList)
def list_templates(conversation_id: UUID, session: SessionDep) -> TemplateList:
    """Modelos de mensagem aprovados na Meta, lidos agora da conta do canal."""
    _, channel = _load(session, conversation_id)
    account_id = _account_or_409(channel)
    credentials = decrypt_json(channel.credentials_encrypted)
    # devolve a conexão antes de esperar pela Meta
    session.commit()
    try:
        found, truncated = templates.fetch(credentials, account_id)
    except templates.TemplatesUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return TemplateList(
        templates=[MessageTemplate.model_validate(asdict(item)) for item in found],
        truncated=truncated,
    )


@router.post("/{conversation_id}/template", response_model=ConversationDetail)
def send_template(
    conversation_id: UUID, body: TemplateInput, request: Request, session: SessionDep
) -> ConversationDetail:
    """Manda um modelo aprovado com as variáveis preenchidas; só com a conversa assumida.

    Vale dentro e fora da janela de 24 horas. Repetir o mesmo `request_id` não manda de novo.
    """
    conversation, channel = _load(session, conversation_id)
    actor = _actor(request)
    _require_handling(conversation, actor)
    account_id = _account_or_409(channel)
    credentials = decrypt_json(channel.credentials_encrypted)
    user_id = conversation.user_id
    # como na resposta livre: telefone ou id da Meta, o que a última mensagem trouxe
    last_in = window.last_inbound(session, conversation.id)
    reply_to = dict((last_in.meta or {}).get("reply_to") or {}) if last_in is not None else {}
    if not reply_to:
        raise HTTPException(status_code=409, detail="A conversa não tem mensagem do cliente")
    # o texto das variáveis fica só na conversa: ele é dado da pessoa
    note(request, template=body.name, language=body.language, variables=len(body.values))
    session.commit()
    try:
        found, _ = templates.fetch(credentials, account_id, name=body.name)
        template = templates.find(found, body.name, body.language)
        if template is None:
            raise HTTPException(status_code=409, detail="O modelo não está mais aprovado na Meta")
        message, text = templates.fill(template, body.values)
    except templates.TemplatesUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except templates.InvalidValues as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # a exclusão pedida agora espera o envio terminar; a que já começou o impede
    with locks.hold_subject(user_id) as allowed:
        if not allowed or erase_in_progress(session, user_id):
            raise HTTPException(status_code=409, detail=LEAVING)
        # de novo com a conversa travada: a espera pela Meta deu tempo de outra pessoa assumir
        conversation, _ = _load(session, conversation_id, lock=True)
        _require_handling(conversation, actor)
        if templates.asked_to_leave(session, conversation_id):
            raise HTTPException(status_code=409, detail=LEAVING)
        conversation.assigned_to = actor
        try:
            message_id = templates.claim(
                session,
                conversation,
                request_id=body.request_id,
                author=f"attendant:{actor}",
                template=template,
                text=text,
            )
        except templates.SendRefused as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if message_id is not None:
            try:
                external_id = providers.whatsapp_send_template(credentials, reply_to, message)
            except providers.SendError as exc:
                templates.finish(session, message_id, None, exc)
                raise HTTPException(
                    status_code=502, detail=f"O canal recusou o modelo: {exc}"
                ) from exc
            templates.finish(session, message_id, external_id, None)
    session.expire_all()
    conversation, channel = _load(session, conversation_id)
    return _detail(session, conversation, channel)
