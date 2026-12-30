"""Mensagem recebida num canal até a resposta do agente (ADR-0044).

A rota pública confere a assinatura e grava a mensagem (`accept`) antes do 200: o id
externo único descarta o reenvio do provedor. O resto roda em segundo plano (`process`).
A tabela de mensagens é a fila (ADR-0051): uma conversa tem uma resposta por vez, e o que
chegou enquanto o agente pensava vira um turno só.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Coroutine, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID
from weakref import WeakKeyDictionary

from agno.run.base import RunStatus
from agno.run.cancel import acancel_run
from fastapi import HTTPException
from sqlalchemy import Float, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import outbound
from app.channels import activity, audio, budget, identity, locks, providers
from app.data_subjects import erase_in_progress
from app.db import get_db, get_engine
from app.models.channel import Channel, ChannelConversation, ChannelMessage
from app.models.config import AgentConfig
from app.models.run import AgentRun
from app.privacy import EXECUTION_ERROR, redact_text
from app.secrets import decrypt_json
from app.settings import get_settings
from app.spend_scope import current_person, person_in
from app.widget.visitors import remembers

logger = logging.getLogger(__name__)

# respostas e motivos gravados nas mensagens e nas conversas do canal
ONLY_TEXT = "Por enquanto eu só entendo mensagens de texto."
# vai junto do aviso de primeiro contato, ou sozinha para quem já o tinha recebido (ADR-0061)
AUDIO_NOTICE = (
    "Os áudios que você enviar são transcritos por um serviço de inteligência artificial da "
    "OpenAI. Não guardamos a gravação, só o texto."
)
REASON_KEYWORD = "pedido do cliente"
REASON_PAUSED = "confirmação de tool pendente"
HANDOFF_TOOL = "transferir_para_atendente"
LATE_REPLY = "a conversa passou para um atendente antes da resposta"
REVIEW_MESSAGE = (
    "A resposta ao seu pedido depende de uma conferência da equipe. "
    "Assim que ela terminar, eu respondo por aqui."
)
EXIT_MESSAGE = "Conversa encerrada. Os seus dados serão apagados."
FAILED = "Não consegui responder agora. Tente de novo em instantes."
# mensagens por minuto de uma pessoa num canal: um número não queima o orçamento do agente
PER_SENDER_LIMIT = 20
# status da mensagem recebida depois do processamento; a retomada de mensagem presa só pega
# `received`, então toda mensagem tratada precisa sair desse status
ANSWERED = "answered"
WAITING_ATTENDANT = "attendant"
PROCESSING = "processing"
# áudio a caminho de virar texto: segura a fila da conversa (ADR-0061)
TRANSCRIBING = "transcribing"
# o workflow parou numa revisão humana: a resposta sai depois da decisão (ADR-0057)
IN_REVIEW = "review"
CANCEL_REQUESTED = "cancel_requested"
RUN_TIMEOUT_S = 90
# workflow soma as etapas; a trava da mensagem impede a retomada de correr junto
WORKFLOW_TIMEOUT_S = 300
PROCESSING_EXPIRES = timedelta(seconds=RUN_TIMEOUT_S + 30)
ERASE_MESSAGE = "Os seus dados serão apagados."
UNDELIVERED = "failed"
# pedidos tratados na entrada, na frente do limite e da fila
EXIT = "exit"
HUMAN = "human"
# pedidos de uma pessoa atendidos na hora; os seguintes esperam a retomada do poller
COMMANDS_PER_HOUR = 5
# mensagens seguidas da mesma pessoa que viram um turno só
MAX_BATCH = 20
# falas do atendente que o agente recebe ao retomar a conversa
MAX_ATTENDANT_MESSAGES = 20
MAX_ATTENDANT_CHARS = 4000
ATTENDANT_NOTE = (
    "Nesta conversa, uma pessoa da equipe já falou com o cliente. O que ela disse vale: "
    "não contradiga nem peça de novo o que já foi combinado. Mensagens dela, da mais "
    "antiga para a mais nova:"
)


@dataclass(frozen=True)
class Saved:
    """Mensagem recebida já gravada, com o estado da conversa no momento da gravação."""

    conversation_id: UUID
    user_id: str
    status: str
    message_id: UUID


@dataclass(frozen=True)
class Accepted:
    """Mensagem gravada antes do 200 ao provedor, com o pedido que ela faz (saída, atendente)."""

    saved: Saved
    inbound: providers.Inbound
    command: str | None


@dataclass(frozen=True)
class Turn:
    """Mensagens seguidas de uma pessoa respondidas juntas; a primeira dá o id do run."""

    saved: Saved
    others: tuple[UUID, ...]
    text: str
    reply_to: dict[str, str]
    sender: str


def _save_inbound(
    channel_id: UUID, kind: str, inbound: providers.Inbound, command: str | None = None
) -> Saved | None:
    """Grava a mensagem recebida quando o titular pode continuar no canal.

    `command` fica gravado para a retomada cumprir o pedido se o processo cair antes.
    """
    sender = providers.user_id(kind, inbound.sender)
    with Session(get_engine()) as session:
        if erase_in_progress(session, sender):
            return None
        if kind == "whatsapp":
            identity.remember(session, inbound)
        conversation = session.scalars(
            select(ChannelConversation)
            .where(
                ChannelConversation.channel_id == channel_id,
                ChannelConversation.external_id == inbound.conversation_key,
            )
            .with_for_update()
        ).first()
        if conversation is None:
            # duas mensagens da mesma pessoa nova ao mesmo tempo: a segunda acha a conversa
            session.execute(
                insert(ChannelConversation)
                .values(
                    channel_id=channel_id,
                    external_id=inbound.conversation_key,
                    user_id=sender,
                    status="bot",
                )
                .on_conflict_do_nothing(index_elements=["channel_id", "external_id"])
            )
            conversation = session.scalars(
                select(ChannelConversation)
                .where(
                    ChannelConversation.channel_id == channel_id,
                    ChannelConversation.external_id == inbound.conversation_key,
                )
                .with_for_update()
            ).one()
        inserted = session.execute(
            insert(ChannelMessage)
            .values(
                channel_id=channel_id,
                conversation_id=conversation.id,
                external_id=inbound.external_id,
                direction="in",
                author="customer",
                text=inbound.text or "",
                status="received",
                # em thread do Slack quem fala pode não ser quem abriu a conversa (LLM-04)
                meta={
                    "reply_to": inbound.reply_to,
                    "sender": sender,
                    **({"sent_at": inbound.sent_at.timestamp()} if inbound.sent_at else {}),
                    **({"command": command} if command else {}),
                    **(
                        {"audio": {"id": inbound.audio.media_id}, "from_audio": True}
                        if inbound.audio
                        else {}
                    ),
                },
            )
            .on_conflict_do_nothing(
                index_elements=["channel_id", "external_id"],
                index_where=ChannelMessage.external_id.is_not(None),
            )
            .returning(ChannelMessage.id)
        ).scalar_one_or_none()
        if inserted is None:
            session.rollback()
            return None
        # conversa encerrada volta ao bot na mensagem nova
        if conversation.status == "closed":
            conversation.status = "bot"
            conversation.assigned_to = None
            conversation.handoff_reason = None
        conversation.last_message_at = datetime.now(UTC)
        activity.record(
            session, conversation.id, channel_id, handed_off=conversation.status == "human"
        )
        session.commit()
        return Saved(conversation.id, conversation.user_id, conversation.status, inserted)


def record_outbound(
    channel_id: UUID,
    conversation_id: UUID,
    author: str,
    text: str,
    *,
    status: str,
    error: str | None = None,
    external_id: str | None = None,
    run_id: str | None = None,
    sender_id: str | None = None,
) -> UUID:
    """Grava a mensagem de saída e atualiza a última atividade da conversa."""
    with Session(get_engine()) as session:
        # o prefixo separa o id do provedor na saída do id da mensagem recebida
        outbound = ChannelMessage(
            channel_id=channel_id,
            conversation_id=conversation_id,
            external_id=f"out:{external_id}" if external_id else None,
            direction="out",
            author=author,
            text=text,
            status=status,
            error=error,
            run_id=run_id,
            meta={"sender": sender_id} if sender_id else None,
        )
        session.add(outbound)
        conversation = session.get(ChannelConversation, conversation_id)
        if conversation is not None:
            conversation.last_message_at = datetime.now(UTC)
        session.commit()
        return outbound.id


def _mark(message_id: UUID, status: str, error: str | None = None) -> None:
    """Atualiza o status da mensagem recebida, com o motivo quando há."""
    with Session(get_engine()) as session:
        message = session.get(ChannelMessage, message_id)
        if message is not None:
            message.status = status
            message.error = error
            session.commit()


def deliver(
    channel: Channel,
    conversation_id: UUID,
    reply_to: dict[str, str],
    text: str,
    author: str,
    run_id: str | None = None,
    *,
    sender_id: str | None = None,
) -> tuple[bool, str | None]:
    """Manda pelo provedor e grava a mensagem de saída, enviada ou com o motivo da falha."""
    creds = decrypt_json(channel.credentials_encrypted)
    try:
        external_message_id = providers.send(channel.kind, creds, reply_to, text)
    except providers.SendError as exc:
        record_outbound(
            channel.id,
            conversation_id,
            author,
            text,
            status="failed",
            error=str(exc),
            run_id=run_id,
            sender_id=sender_id,
        )
        return False, str(exc)
    record_outbound(
        channel.id,
        conversation_id,
        author,
        text,
        status="sent",
        external_id=external_message_id,
        run_id=run_id,
        sender_id=sender_id,
    )
    return True, None


def _claim_notices(conversation_id: UUID, transcribes: bool) -> tuple[bool, bool]:
    """Reserva o aviso de primeiro contato e o da transcrição, os que ainda não saíram."""
    with Session(get_engine()) as session:
        conversation = session.get(ChannelConversation, conversation_id, with_for_update=True)
        if conversation is None:
            return False, False
        first_contact = conversation.welcomed_at is None
        about_audio = transcribes and conversation.audio_notice_at is None
        now = datetime.now(UTC)
        if first_contact:
            conversation.welcomed_at = now
        if about_audio:
            conversation.audio_notice_at = now
        session.commit()
        return first_contact, about_audio


def _forget_notices(conversation_id: UUID, first_contact: bool, about_audio: bool) -> None:
    with Session(get_engine()) as session:
        conversation = session.get(ChannelConversation, conversation_id)
        if conversation is not None:
            if first_contact:
                conversation.welcomed_at = None
            if about_audio:
                conversation.audio_notice_at = None
            session.commit()


def _welcome(channel: Channel, conversation_id: UUID, reply_to: dict[str, str]) -> bool:
    """Avisa que é um assistente automático antes da primeira resposta, seja ela qual for.

    Com a transcrição ligada, diz também que o áudio é transcrito, uma vez por conversa, a
    quem já conversava antes inclusive (ADR-0061). False quando um aviso devido não saiu.

    Antes o aviso contava como dado na gravação da mensagem: se a primeira fosse um áudio
    ou batesse no limite, ele nunca saía. Envio recusado libera o aviso para a próxima.
    """
    welcome = channel.welcome_message.strip()
    if not welcome:
        # o owner apagou o aviso e assumiu a transparência (ADR-0045), áudio incluído
        return True
    first_contact, about_audio = _claim_notices(
        conversation_id, transcribes=audio.model_of(channel) is not None
    )
    parts = [welcome] * first_contact + [AUDIO_NOTICE] * about_audio
    if not parts:
        return True
    delivered, _ = deliver(channel, conversation_id, reply_to, "\n\n".join(parts), "system")
    if not delivered:
        _forget_notices(conversation_id, first_contact, about_audio)
    return delivered


def mark_undelivered(channel_id: UUID, failures: dict[str, str]) -> None:
    """Troca para falha a mensagem que o provedor aceitou e depois não entregou."""
    with Session(get_engine()) as session:
        for external_id, reason in failures.items():
            message = session.scalar(
                select(ChannelMessage).where(
                    ChannelMessage.channel_id == channel_id,
                    ChannelMessage.external_id == f"out:{external_id}",
                )
            )
            if message is not None:
                message.status = UNDELIVERED
                message.error = reason
        session.commit()


def _status(conversation_id: UUID) -> str | None:
    """Status atual da conversa (bot, human ou closed); None quando ela sumiu."""
    with Session(get_engine()) as session:
        conversation = session.get(ChannelConversation, conversation_id)
        return conversation.status if conversation is not None else None


def handoff(conversation_id: UUID, reason: str, assigned_to: str | None = None) -> bool:
    """Passa a conversa para uma pessoa; False quando ela já estava com uma."""
    with Session(get_engine()) as session:
        conversation = session.get(ChannelConversation, conversation_id, with_for_update=True)
        if conversation is None or conversation.status == "human":
            return False
        conversation.status = "human"
        conversation.handoff_reason = reason[:255]
        conversation.assigned_to = assigned_to
        activity.record(session, conversation.id, conversation.channel_id, handed_off=True)
        channel = session.get(Channel, conversation.channel_id)
        has_delivery = channel is not None and announce_handoff(session, conversation, channel)
        session.commit()
    if has_delivery:
        outbound.wake()
    return True


def announce_handoff(session: Session, conversation: ChannelConversation, channel: Channel) -> bool:
    """Evento da passagem para as integrações (ADR-0057); True quando há o que entregar.

    Quem chama confirma a transação e acorda a entrega.
    """
    has_delivery = False
    with outbound.guarded(session, outbound.HANDED_OFF):
        has_delivery = outbound.emit_handoff(
            session,
            config_id=channel.config_id,
            channel_id=channel.id,
            conversation_id=conversation.id,
        )
    return has_delivery


def wants_out(channel: Channel, text: str) -> bool:
    """Mensagem que é só a palavra de saída: "sair" no meio de uma frase não encerra."""
    folded = " ".join(_fold(text).split())
    return any(
        folded == " ".join(_fold(keyword).split()) for keyword in channel.exit_keywords or []
    )


def _erase_request(channel_id: UUID, user_id: str) -> tuple[UUID, list[str]] | None:
    """Registra a exclusão da pessoa e devolve o pedido e todos os ids dela (ADR-0070).

    None com uma exclusão dela já em andamento: enquanto ela dura, nenhuma mensagem nova da
    pessoa é gravada, então a mensagem deste pedido também sai nela.
    """
    from app.data_subjects import new_erase_request

    with Session(get_engine()) as session:
        user_ids = identity.with_linked(session, [user_id])
        # em ordem, como no pedido: cada id segura uma trava até o fim da sessão
        if all(erase_in_progress(session, each) for each in sorted(user_ids)):
            return None
        request_id = new_erase_request(session, user_ids, f"channel:{channel_id}", "channel")
        return request_id, user_ids


def _close_and_erase(
    request_id: UUID, conversation_id: UUID, user_id: str, user_ids: list[str]
) -> None:
    """Encerra a conversa e apaga o titular, como um pedido de exclusão de origem canal."""
    from app.data_subjects import run_erase

    with Session(get_engine()) as session:
        conversation = session.get(ChannelConversation, conversation_id)
        if conversation is not None and conversation.user_id == user_id:
            conversation.status = "closed"
            conversation.assigned_to = None
        session.commit()
    run_erase(request_id, *user_ids)


def wants_human(channel: Channel, text: str) -> bool:
    """Palavra do canal na mensagem, sem diferença de caixa e acento."""
    if not channel.handoff_enabled or not channel.handoff_keywords:
        return False
    words = set(_fold(text).split())
    for keyword in channel.handoff_keywords:
        folded = _fold(keyword)
        if (" " in folded and folded in _fold(text)) or folded in words:
            return True
    return False


def _fold(text: str) -> str:
    """Minúsculo, sem acento e com pontuação trocada por espaço, para comparar palavras."""
    import unicodedata

    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return "".join(char if char.isalnum() or char.isspace() else " " for char in plain)


def _handoff_tool(asked: list[str]) -> Any:
    """Tool de passagem para atendente; o motivo pedido pelo modelo vai para `asked`."""

    # o nome e o parâmetro `motivo` são lidos pelo Agno e descritos ao modelo: não renomear
    def transferir_para_atendente(motivo: str) -> str:
        """Passa a conversa para uma pessoa da equipe. Use quando o cliente pedir para
        falar com alguém, quando você não puder resolver ou quando o assunto pedir uma
        pessoa. `motivo` é uma frase curta com o porquê.
        """
        asked.append(motivo.strip() or "transferido pelo agente")
        return "Conversa transferida. Avise o cliente que uma pessoa da equipe vai responder."

    return transferir_para_atendente


def _responder(
    config: AgentConfig, session_id: str, user_id: str, max_run_cost_usd: float | None = None
) -> Any:
    """O agente, time ou workflow do canal, montado como na rota: canário, guardrails,
    orçamento e memória, com o banco do Agno para o histórico da conversa.

    `max_run_cost_usd` é o que o teto do canal ainda deixa esta resposta gastar.
    """
    from app.agents.factory import SuiteOverrides, agent_from, load_team, load_version, team_from
    from app.agents.workflow_factory import load_workflow, workflow_from

    limits = (
        SuiteOverrides(max_run_cost_usd=max_run_cost_usd) if max_run_cost_usd is not None else None
    )
    # o visitante anônimo do site não volta com o mesmo id: não há o que lembrar dele
    memory_user = user_id if remembers(user_id) else None

    if config.kind == "workflow":
        # canário e memória não existem no workflow: as etapas seguem a versão vigente
        workflow = workflow_from(
            config.id, load_workflow(config.id, None, suite=limits), memory_user
        )
        workflow.db = get_db()
        return workflow
    if config.kind == "team":
        target: Any = team_from(
            config.id,
            load_team(config.id, None, session_id, canary=True, suite=limits),
            memory_user=memory_user,
        )
    else:
        target = agent_from(
            config.id,
            load_version(config.id, None, session_id, canary=True, suite=limits),
            tracked=True,
            memory_user=memory_user,
        )
    target.db = get_db()
    return target


def _text(run: Any) -> str:
    """Conteúdo da resposta do run como texto, vazio quando não houve."""
    content = getattr(run, "content", None)
    if content is None:
        return ""
    return content if isinstance(content, str) else str(content)


def _was_blocked(run_id: str) -> bool:
    """Se o run parou num guardrail ou orçamento, e não numa falha."""
    with Session(get_engine()) as session:
        status = session.scalar(
            select(AgentRun.status).where(
                AgentRun.run_id == run_id, AgentRun.parent_run_id.is_(None)
            )
        )
    return status == "blocked"


def _begin_message(message_id: UUID, user_id: str) -> bool:
    """Admite mensagem gravada somente fora de uma exclusão pendente ou em curso."""
    with Session(get_engine()) as session:
        if erase_in_progress(session, user_id):
            return False
        row = session.get(ChannelMessage, message_id, with_for_update=True)
        if row is None or row.status not in {"received", RETRYING}:
            return False
        row.status = PROCESSING
        row.meta = {**(row.meta or {}), "processing_since": datetime.now(UTC).timestamp()}
        session.commit()
        return True


def _admit_model(message_ids: tuple[UUID, ...], subjects: tuple[str, ...]) -> bool:
    """Registra a admissão antes de chamar o modelo, mesmo se o worker cair depois.

    Vale para o turno inteiro: sem a marca nas mensagens juntadas, a retomada responderia
    de novo o que a resposta interrompida já podia ter coberto.
    """
    with Session(get_engine()) as session:
        if any(erase_in_progress(session, subject) for subject in subjects):
            return False
        first = session.get(ChannelMessage, message_ids[0], with_for_update=True)
        if first is None or first.status != PROCESSING:
            return False
        for message_id in message_ids:
            message = session.get(ChannelMessage, message_id, with_for_update=True)
            if message is not None:
                message.meta = {**(message.meta or {}), "model_started": True}
        session.commit()
        return True


def _message_status(message_id: UUID) -> str | None:
    with Session(get_engine()) as session:
        row = session.get(ChannelMessage, message_id)
        return row.status if row is not None else None


async def _cancel_if_erasing(message_id: UUID) -> None:
    while await asyncio.to_thread(_message_status, message_id) == PROCESSING:
        await asyncio.sleep(0.25)


async def _run_message(
    target: Any,
    saved: Saved,
    text: str,
    session_id: str,
    user_id: str,
    timeout_s: float = RUN_TIMEOUT_S,
) -> Any:
    run_id = str(saved.message_id)
    running = asyncio.create_task(
        target.arun(text, session_id=session_id, user_id=user_id, run_id=run_id, stream=False)
    )
    watching = asyncio.create_task(_cancel_if_erasing(saved.message_id))
    try:
        done, _ = await asyncio.wait(
            {running, watching}, timeout=timeout_s, return_when=asyncio.FIRST_COMPLETED
        )
        if running in done and watching not in done:
            return running.result()
        # Cancelar a tarefa Python faz o Agno gravar em uma tarefa destacada.
        # O cancelamento cooperativo mantém a gravação dentro da execução aguardada.
        await acancel_run(run_id)
        if watching in done:
            watching.result()
            return None
        raise TimeoutError("prazo de execução do canal excedido")
    finally:
        watching.cancel()
        await asyncio.gather(running, watching, return_exceptions=True)


def request_cancellation(user_id: str) -> None:
    """Sinaliza runs do titular e de conversas que ele abriu antes da exclusão."""
    with Session(get_engine()) as session:
        rows = session.scalars(
            select(ChannelMessage)
            .join(ChannelConversation, ChannelConversation.id == ChannelMessage.conversation_id)
            .where(
                or_(
                    ChannelMessage.meta["sender"].astext == user_id,
                    ChannelConversation.user_id == user_id,
                ),
                ChannelMessage.status == PROCESSING,
            )
            .with_for_update(of=ChannelMessage)
        ).all()
        for row in rows:
            row.status = CANCEL_REQUESTED
        session.commit()


@dataclass
class _Slots:
    """Vagas de resposta de um processo: as de todos e a parte de cada canal."""

    shared: asyncio.Semaphore
    by_channel: dict[UUID, asyncio.Semaphore] = field(default_factory=dict)


_slots: WeakKeyDictionary[asyncio.AbstractEventLoop, _Slots] = WeakKeyDictionary()


def channel_share(total: int) -> int:
    """Vagas que um canal pode ocupar sozinho: três quartos, e nunca todas a partir de duas."""
    return max(1, total - max(1, total // 4))


@asynccontextmanager
async def slot(channel_id: UUID) -> AsyncIterator[None]:
    """Vaga de resposta deste processo: cada uma usa uma conexão extra e chama o modelo.

    A do canal vem antes: quem espera por ela não segura a de todos. Sem isso, um visitante
    do chat do site com conversas longas parava também o WhatsApp e o Slack.
    """
    total = get_settings().channel_max_concurrent
    loop = asyncio.get_running_loop()
    slots = _slots.setdefault(loop, _Slots(asyncio.Semaphore(total)))
    own = slots.by_channel.setdefault(channel_id, asyncio.Semaphore(channel_share(total)))
    async with own, slots.shared:
        yield


async def finish_if_cancelled[Result](work: Coroutine[Any, Any, Result]) -> Result:
    """Espera o trabalho terminar mesmo se quem aguarda for cancelado.

    Uma gravação em outra thread continua depois do cancelamento, e a trava não pode ser
    solta antes dela.
    """
    worker = asyncio.create_task(work)
    try:
        return await asyncio.shield(worker)
    except asyncio.CancelledError:
        await asyncio.shield(worker)
        raise


async def answer(
    channel: Channel,
    config: AgentConfig,
    saved: Saved,
    text: str,
    reply: dict[str, str],
    sender: str | None = None,
    others: tuple[UUID, ...] = (),
) -> bool:
    """Roda o agente na sessão da conversa e manda a resposta, ou passa para atendente.

    `others` são as mensagens seguintes já juntadas em `text`. False quando a conversa
    está com outro worker ou o titular está sendo apagado: a mensagem segue na fila.
    """
    user_id = sender or saved.user_id
    message_ids = (saved.message_id, *others)
    # A exclusão de quem abriu a thread também alcança a conversa compartilhada.
    subjects = tuple(sorted({user_id, saved.user_id}))

    async def process() -> bool:
        async with (
            slot(channel.id),
            locks.claim(saved.conversation_id, message_ids, subjects) as owned,
        ):
            if not owned:
                return False
            return await _answer(channel, config, saved, text, reply, user_id, subjects, others)

    return await finish_if_cancelled(process())


def _begin_turn(message_ids: tuple[UUID, ...], user_id: str) -> bool:
    """Admite a primeira mensagem e as juntadas a ela; a primeira decide o turno."""
    if not _begin_message(message_ids[0], user_id):
        return False
    for message_id in message_ids[1:]:
        _begin_message(message_id, user_id)
    return True


def _mark_turn(message_ids: tuple[UUID, ...], status: str, error: str | None = None) -> None:
    for message_id in message_ids:
        _mark(message_id, status, error)


def _attendant_context(conversation_id: UUID) -> str | None:
    """O que a equipe disse ao cliente, para o agente continuar de onde ela parou.

    Entra no contexto do sistema, com dado pessoal mascarado: não passa pelo guardrail de
    entrada, que examina a mensagem do cliente. As falas do cliente ficam de fora, porque
    texto de terceiro não deve ganhar o peso das instruções.
    """
    from app.evals.suggest import masked

    with Session(get_engine()) as session:
        texts = session.scalars(
            select(ChannelMessage.text)
            .where(
                ChannelMessage.conversation_id == conversation_id,
                ChannelMessage.author.startswith("attendant:"),
                ChannelMessage.status == "sent",
            )
            .order_by(ChannelMessage.created_at.desc())
            .limit(MAX_ATTENDANT_MESSAGES)
        ).all()
    if not texts:
        return None
    lines = "\n".join(f"- {masked(text)}" for text in reversed(texts))
    # o fim é o mais recente: é ele que fica quando passa do teto
    return f"{ATTENDANT_NOTE}\n{lines[-MAX_ATTENDANT_CHARS:]}"


def _step_executors(steps: Any) -> list[Any]:
    """Agentes e times das etapas do workflow, em qualquer nível da árvore."""
    executors: list[Any] = []
    for node in steps or []:
        executor = getattr(node, "agent", None) or getattr(node, "team", None)
        if executor is not None:
            executors.append(executor)
        for branch in ("steps", "else_steps", "choices"):
            nested = getattr(node, branch, None)
            if isinstance(nested, list):
                executors += _step_executors(nested)
    return executors


def reply_or_record(
    channel: Channel,
    conversation_id: UUID,
    reply_to: dict[str, str],
    content: str,
    run_id: str | None,
    user_id: str,
) -> None:
    """Manda a resposta ou, com uma pessoa já atendendo, só a registra para ela.

    Outra mensagem pode ter passado a conversa adiante enquanto o agente pensava.
    """
    if _status(conversation_id) == "bot":
        deliver(channel, conversation_id, reply_to, content, "agent", run_id, sender_id=user_id)
        return
    record_outbound(
        channel.id,
        conversation_id,
        "agent",
        content,
        status="ignored",
        error=LATE_REPLY,
        run_id=run_id,
        sender_id=user_id,
    )


def _hold_for_review(message_id: UUID, reply_to: dict[str, str]) -> None:
    """Deixa a mensagem à espera da decisão, com o endereço da resposta do turno."""
    with Session(get_engine()) as session:
        message = session.get(ChannelMessage, message_id, with_for_update=True)
        if message is not None and message.status == PROCESSING:
            message.status = IN_REVIEW
            message.meta = {**(message.meta or {}), "reply_to": reply_to}
            session.commit()


async def _wait_for_review(
    channel: Channel, saved: Saved, reply_to: dict[str, str], others: tuple[UUID, ...]
) -> None:
    """Workflow parado numa revisão: avisa a pessoa e deixa a resposta para a decisão.

    A marca vem antes do aviso: uma queda no meio custa o aviso, nunca a resposta.
    """
    await asyncio.to_thread(_hold_for_review, saved.message_id, reply_to)
    await asyncio.to_thread(_mark_turn, others, ANSWERED)
    if await asyncio.to_thread(_status, saved.conversation_id) == "bot":
        await asyncio.to_thread(
            deliver, channel, saved.conversation_id, reply_to, REVIEW_MESSAGE, "system"
        )


async def _answer(
    channel: Channel,
    config: AgentConfig,
    saved: Saved,
    text: str,
    reply: dict[str, str],
    user_id: str,
    subjects: tuple[str, ...],
    others: tuple[UUID, ...] = (),
) -> bool:
    """Processa o turno enquanto o worker mantém a reserva no PostgreSQL.

    False quando nada foi admitido; qualquer outro desfecho deixa as mensagens marcadas.
    """
    session_id = str(saved.conversation_id)
    message_ids = (saved.message_id, *others)
    # a espera por vaga pode ter sido longa: uma pessoa pode ter assumido nesse meio tempo
    if await asyncio.to_thread(_status, saved.conversation_id) != "bot":
        return False
    if not await asyncio.to_thread(_begin_turn, message_ids, user_id):
        return False
    # o canal também pode ter sido desligado, ou trocado de agente, durante a espera
    loaded = await asyncio.to_thread(_load, channel.id)
    if loaded is None:
        await asyncio.to_thread(_mark_turn, message_ids, "cancelled", CHANNEL_OFF)
        return True
    channel, config = loaded
    asked: list[str] = []
    try:
        await asyncio.to_thread(_welcome, channel, saved.conversation_id, reply)
        max_run_cost_usd = (
            await asyncio.to_thread(budget.reserve, channel.id, saved.message_id)
            if channel.web_settings
            else None
        )
        target = await asyncio.to_thread(_responder, config, session_id, user_id, max_run_cost_usd)
        attendant_context = await asyncio.to_thread(_attendant_context, saved.conversation_id)
        is_workflow = config.kind == "workflow"
        if attendant_context:
            for responder in _step_executors(target.steps) if is_workflow else [target]:
                parts = [getattr(responder, "additional_context", None), attendant_context]
                responder.additional_context = "\n\n".join(part for part in parts if part)
        if channel.handoff_enabled and not is_workflow:
            # a tool só existe no run do canal, onde há para quem passar (ADR-0044); no
            # workflow, uma etapa não decide a conversa toda: vale a palavra do cliente
            target.tools = [*(target.tools or []), _handoff_tool(asked)]
        if not await asyncio.to_thread(_admit_model, message_ids, subjects):
            await asyncio.to_thread(_mark_turn, message_ids, "cancelled")
            return True
        # o remetente vem do webhook assinado: é dele o gasto deste turno (ADR-0065)
        current_person.set(person_in("channel", channel.id, user_id))
        timeout_s = WORKFLOW_TIMEOUT_S if is_workflow else RUN_TIMEOUT_S
        run = await _run_message(target, saved, text, session_id, user_id, timeout_s)
        if run is None or await asyncio.to_thread(_message_status, saved.message_id) != PROCESSING:
            await asyncio.to_thread(_mark_turn, message_ids, "cancelled")
            return True
        over_budget = is_workflow and target.automata_budget and target.automata_budget.block
        if is_workflow and run.status == RunStatus.error and not over_budget:
            # o texto do run com erro é interno; o cliente recebe o aviso de falha. O do
            # orçamento é escrito para quem lê e sai como resposta, igual ao do agente
            raise RuntimeError("workflow terminou com erro")
        if run.status == RunStatus.error and not await asyncio.to_thread(_was_blocked, run.run_id):
            # o Agno devolve o erro do provedor como resposta, com detalhe interno. Bloqueio de
            # guardrail também termina em erro, mas o texto dele é escrito para quem lê
            raise RuntimeError("run terminou com erro")
    except Exception as exc:
        if await asyncio.to_thread(_message_status, saved.message_id) != PROCESSING:
            await asyncio.to_thread(_mark_turn, message_ids, "cancelled")
            return True
        logger.warning(
            "canal: agente falhou",
            extra={"channel_id": str(channel.id), "error_type": type(exc).__name__},
        )
        await asyncio.to_thread(_mark_turn, message_ids, "failed", EXECUTION_ERROR)
        # quem já fala com uma pessoa não recebe um pedido para tentar de novo
        if await asyncio.to_thread(_status, saved.conversation_id) == "bot":
            await asyncio.to_thread(
                deliver, channel, saved.conversation_id, reply, FAILED, "system"
            )
        return True
    content = redact_text(_text(run)).strip()
    paused = bool(getattr(run, "is_paused", False))
    run_id = getattr(run, "run_id", None)
    if paused and getattr(run, "step_requirements", None):
        await _wait_for_review(channel, saved, reply, others)
        return True
    if content and not paused:
        await asyncio.to_thread(
            reply_or_record, channel, saved.conversation_id, reply, content, run_id, user_id
        )
    # run pausado esperando confirmação de tool não tem como seguir pelo canal
    reason = asked[0] if asked else (REASON_PAUSED if paused else None)
    if reason is not None and await asyncio.to_thread(handoff, saved.conversation_id, reason):
        await asyncio.to_thread(
            deliver, channel, saved.conversation_id, reply, channel.handoff_message, "system"
        )
    # sem isto a mensagem ficava `received` e a retomada respondia de novo depois de 2 minutos
    await asyncio.to_thread(_mark_turn, message_ids, ANSWERED)
    return True


def _load(
    channel_id: UUID, *, include_disabled: bool = False
) -> tuple[Channel, AgentConfig] | None:
    """Canal ligado e o config que responde por ele, fora da sessão.

    `include_disabled` é só para cumprir o que a pessoa pediu antes de o canal ser desligado.
    """
    with Session(get_engine()) as session:
        channel = session.get(Channel, channel_id)
        if channel is None or not (channel.enabled or include_disabled):
            return None
        config = session.get(AgentConfig, channel.config_id)
        if config is None:
            return None
        session.expunge(channel)
        session.expunge(config)
        return channel, config


def _over_limit(limiter: Any, channel_id: UUID, sender: str) -> str | None:
    """Motivo da recusa quando a pessoa passou do limite do canal; None quando pode seguir."""
    try:
        limiter.check(f"channel:{channel_id}:{sender}", limit=PER_SENDER_LIMIT)
    except HTTPException:
        # só o 429 é limite; outra falha marcava a mensagem com motivo falso (OPS-06)
        return "limite por minuto"
    daily = get_settings().channel_daily_limit_per_sender
    if daily > 0:
        try:
            # 20 por minuto ainda davam 28.800 por dia a um número só (LLM-05)
            limiter.check(f"channel-day:{channel_id}:{sender}", limit=daily, window=86400)
        except HTTPException:
            return "limite por dia"
    return None


def _repeats_command(limiter: Any, channel_id: UUID, sender: str) -> bool:
    """Se a pessoa já fez muitos pedidos nesta hora.

    Cada saída cria um pedido de exclusão e apaga em várias tabelas, e a passagem para
    atendente avisa as integrações: repetidas, enchiam a lista de titulares.
    """
    try:
        limiter.check(
            f"channel-command:{channel_id}:{sender}", limit=COMMANDS_PER_HOUR, window=3600
        )
    except HTTPException:
        return True
    return False


def without_media_id(message: ChannelMessage) -> dict[str, Any]:
    """O id dá acesso ao áudio na Meta: some assim que ele deixa de ser preciso (ADR-0061)."""
    return {key: value for key, value in (message.meta or {}).items() if key != "audio"}


def _ignore_over_limit(message_id: UUID, reason: str) -> None:
    """Descarta a mensagem acima do limite, se nenhum turno já a levou.

    Trocar o status de uma mensagem em processamento cancelaria a resposta do turno todo.
    """
    with Session(get_engine()) as session:
        message = session.get(ChannelMessage, message_id, with_for_update=True)
        if message is not None and message.status == "received":
            message.status = "ignored"
            message.error = reason
            message.meta = without_media_id(message)
            session.commit()


def accept(channel_id: UUID, messages: Sequence[providers.Inbound]) -> list[Accepted]:
    """Grava as mensagens antes do 200 ao provedor; a repetida e a de titular em exclusão saem."""
    loaded = _load(channel_id)
    if loaded is None:
        return []
    channel, _ = loaded
    accepted: list[Accepted] = []
    transcribes = audio.model_of(channel) is not None
    for inbound in messages:
        if inbound.audio and not (transcribes and audio.accepts(inbound.audio.mime_type)):
            # desligado ou em formato que não medimos: segue como qualquer mídia
            inbound = replace(inbound, audio=None)
        if channel.kind == "whatsapp":
            with Session(get_engine()) as session:
                inbound = identity.resolved(session, inbound)
        command = _command(channel, inbound.text)
        saved = _save_inbound(channel.id, channel.kind, inbound, command)
        if saved is not None:
            accepted.append(Accepted(saved, inbound, command))
    return accepted


def _command(channel: Channel, text: str | None) -> str | None:
    """Pedido de saída ou de atendente, reconhecido pelas palavras do canal."""
    if text is None:
        return None
    if wants_out(channel, text):
        return EXIT
    return HUMAN if wants_human(channel, text) else None


async def handle(
    channel_id: UUID, messages: Sequence[providers.Inbound], limiter: Any = None
) -> None:
    """Grava e processa as mensagens de um webhook."""
    accepted = await asyncio.to_thread(accept, channel_id, messages)
    await process(channel_id, accepted, limiter)


async def process(channel_id: UUID, accepted: Sequence[Accepted], limiter: Any = None) -> None:
    """Trata as mensagens já gravadas: pedidos na hora, o resto pela fila da conversa."""
    from app.channels import voice

    loaded = await asyncio.to_thread(_load, channel_id)
    if loaded is None:
        return
    channel, config = loaded
    # um webhook pode trazer várias mensagens: o pedido não espera as respostas às outras
    for item in sorted(accepted, key=lambda entry: entry.command is None):
        saved, inbound = item.saved, item.inbound
        sender = providers.user_id(channel.kind, inbound.sender)
        # saída e pedido de atendente valem mesmo acima do limite de mensagens e com o agente
        # ocupado. O repetido fica gravado, e a retomada o cumpre em minutos: nenhum se perde
        if (
            item.command is not None
            and limiter is not None
            and await asyncio.to_thread(_repeats_command, limiter, channel.id, inbound.sender)
        ):
            continue
        if item.command == EXIT:
            await _exit(channel, saved, inbound.reply_to, sender)
            continue
        if item.command == HUMAN:
            await _to_human(channel, saved, inbound.reply_to)
            continue
        if await asyncio.to_thread(_message_status, saved.message_id) is None:
            # apagada pela saída da mesma pessoa, tratada antes
            continue
        if limiter is not None:
            # o limitador fala com o Redis de forma síncrona: fora do event loop
            limit_reason = await asyncio.to_thread(_over_limit, limiter, channel.id, inbound.sender)
            if limit_reason is not None:
                await asyncio.to_thread(_ignore_over_limit, saved.message_id, limit_reason)
                if inbound.audio is not None:
                    # o que chegou depois do áudio esperava por ele na fila
                    await drain(channel, config, saved.conversation_id)
                continue
        if inbound.audio is not None:
            await voice.handle(channel, config, saved, inbound.reply_to, sender)
            continue
        if inbound.text is None:
            await asyncio.to_thread(_mark, saved.message_id, "ignored", "não é texto")
            await asyncio.to_thread(_welcome, channel, saved.conversation_id, inbound.reply_to)
            await asyncio.to_thread(
                deliver, channel, saved.conversation_id, inbound.reply_to, ONLY_TEXT, "system"
            )
            continue
        await drain(channel, config, saved.conversation_id)


async def _exit(channel: Channel, saved: Saved, reply_to: dict[str, str], sender: str) -> None:
    """Encerra e apaga; vale também com uma pessoa atendendo (ADR-0045)."""
    if await asyncio.to_thread(_message_status, saved.message_id) is None:
        # outra saída da mesma pessoa já apagou esta mensagem com o resto
        return
    requested = await asyncio.to_thread(_erase_request, channel.id, sender)
    if requested is None:
        return
    request_id, user_ids = requested
    # só depois de o pedido existir: numa queda antes disso, a retomada o cumpre
    await asyncio.to_thread(_mark, saved.message_id, ANSWERED)
    try:
        await asyncio.to_thread(
            deliver,
            channel,
            saved.conversation_id,
            reply_to,
            EXIT_MESSAGE if sender == saved.user_id else ERASE_MESSAGE,
            "system",
        )
    finally:
        await asyncio.to_thread(
            _close_and_erase, request_id, saved.conversation_id, sender, user_ids
        )


async def _to_human(channel: Channel, saved: Saved, reply_to: dict[str, str]) -> None:
    """Passa a conversa a uma pessoa; quem já está sendo atendido não recebe o aviso de novo."""
    if await asyncio.to_thread(handoff, saved.conversation_id, REASON_KEYWORD):
        await asyncio.to_thread(_welcome, channel, saved.conversation_id, reply_to)
        await asyncio.to_thread(
            deliver, channel, saved.conversation_id, reply_to, channel.handoff_message, "system"
        )
    await asyncio.to_thread(_mark, saved.message_id, WAITING_ATTENDANT)


def _next_turn(conversation_id: UUID) -> Turn | None:
    """Mensagens na fila da conversa, as seguidas da mesma pessoa juntas num turno.

    Com uma pessoa atendendo, a fila vai para ela: marcada à parte, a mensagem não é
    respondida pelo agente quando a conversa voltar a ele. O áudio ainda sem texto segura o
    que veio depois dele.
    """
    with Session(get_engine()) as session:
        conversation = session.get(ChannelConversation, conversation_id)
        if conversation is None:
            return None
        waiting = session.scalars(
            select(ChannelMessage)
            .where(
                ChannelMessage.conversation_id == conversation_id,
                ChannelMessage.direction == "in",
                ChannelMessage.status.in_(["received", RETRYING, TRANSCRIBING]),
                ChannelMessage.meta["command"].astext.is_(None),
                or_(ChannelMessage.text != "", ChannelMessage.meta["audio"].astext.is_not(None)),
            )
            .order_by(ChannelMessage.created_at, ChannelMessage.id)
            .limit(MAX_BATCH)
        ).all()
        # quem escreveu depois do áudio espera a transcrição, que volta a esta fila no fim
        untranscribed = next(
            (index for index, message in enumerate(waiting) if not message.text), len(waiting)
        )
        waiting = waiting[:untranscribed]
        if not waiting:
            return None
        if conversation.status != "bot":
            for message in waiting:
                message.status = WAITING_ATTENDANT
            session.commit()
            return None

        def sender_of(message: ChannelMessage) -> str:
            return str((message.meta or {}).get("sender") or conversation.user_id)

        first = waiting[0]
        together = []
        for message in waiting:
            # na thread do Slack, cada pessoa roda com a própria identidade
            if sender_of(message) != sender_of(first):
                break
            together.append(message)
        return Turn(
            saved=Saved(conversation.id, conversation.user_id, conversation.status, first.id),
            others=tuple(message.id for message in together[1:]),
            text="\n".join(message.text for message in together),
            reply_to=dict((together[-1].meta or {}).get("reply_to") or {}),
            sender=sender_of(first),
        )


async def drain(channel: Channel, config: AgentConfig, conversation_id: UUID) -> None:
    """Responde a fila da conversa até esvaziar.

    Se outro worker já está na conversa, sai: ele confere a fila de novo depois de soltar
    a reserva, e a mensagem já estava gravada antes desta tentativa. Só sai quando a fila
    continua no mesmo ponto: o turno pode ter sido respondido por outro durante a espera por
    vaga, e a mensagem seguinte ficaria sem ninguém até a retomada.
    """
    refused: UUID | None = None
    while (turn := await asyncio.to_thread(_next_turn, conversation_id)) is not None:
        if turn.saved.message_id == refused:
            return
        progressed = await answer(
            channel, config, turn.saved, turn.text, turn.reply_to, turn.sender, turn.others
        )
        refused = None if progressed else turn.saved.message_id


# mensagem recebida e não respondida: o processo caiu entre o 200 ao provedor e a resposta
STUCK_AFTER = timedelta(minutes=2)
STUCK_GIVE_UP = timedelta(hours=1)
RETRYING = "retrying"
CHANNEL_OFF = "canal desligado antes da resposta"


def _claim_stuck(now: datetime) -> list[UUID]:
    """Marca as mensagens presas para uma rodada só, mesmo com réplicas (SKIP LOCKED)."""
    with Session(get_engine()) as session:
        rows = session.execute(
            select(ChannelMessage.id, ChannelMessage.created_at)
            .join(ChannelConversation, ChannelConversation.id == ChannelMessage.conversation_id)
            .where(
                ChannelMessage.direction == "in",
                or_(
                    (ChannelMessage.status == "received")
                    & (ChannelMessage.created_at < now - STUCK_AFTER),
                    ChannelMessage.status.in_([PROCESSING, RETRYING, TRANSCRIBING])
                    & (
                        func.coalesce(
                            ChannelMessage.meta["processing_since"].astext.cast(Float),
                            func.extract("epoch", ChannelMessage.created_at),
                        )
                        < (now - PROCESSING_EXPIRES).timestamp()
                    ),
                ),
            )
            .with_for_update(of=ChannelMessage, skip_locked=True)
            # lote por rodada do poller: o resto fica para a próxima
            .limit(20)
        ).all()
        retry_ids: list[UUID] = []
        for message_id, created_at in rows:
            if not session.scalar(
                select(func.pg_try_advisory_xact_lock(locks.message_lock_id(message_id)))
            ):
                continue
            message = session.get(ChannelMessage, message_id)
            if message is None:
                continue
            meta = message.meta or {}
            # pedido de saída ou de atendente não caduca: repetir não custa nem duplica
            expired = created_at < now - STUCK_GIVE_UP and not meta.get("command")
            # Depois da admissão, uma queda deixa o resultado desconhecido. A retomada
            # automática poderia cobrar o modelo ou enviar a resposta duas vezes.
            if meta.get("model_started") or expired:
                message.status = "failed"
                message.error = "interrompida antes da resposta"
                message.meta = without_media_id(message)
            else:
                message.status = RETRYING
                message.meta = {**(message.meta or {}), "processing_since": now.timestamp()}
                retry_ids.append(message_id)
        session.commit()
        return retry_ids


def _stuck_context(message_id: UUID) -> tuple[Channel, AgentConfig, Accepted] | None:
    """Remonta a mensagem gravada como se tivesse acabado de chegar."""
    with Session(get_engine()) as session:
        message = session.get(ChannelMessage, message_id)
        if message is None:
            return None
        conversation = session.get(ChannelConversation, message.conversation_id)
        if conversation is None:
            return None
        meta = message.meta or {}
        inbound = providers.Inbound(
            external_id=message.external_id or "",
            conversation_key=conversation.external_id,
            sender=str(meta.get("sender") or conversation.user_id),
            text=message.text,
            reply_to=dict(meta.get("reply_to") or {}),
            # o tipo já foi aceito na entrada
            audio=(
                providers.AudioRef(str(meta["audio"]["id"]), audio.ACCEPTED_MIME)
                if meta.get("audio")
                else None
            ),
        )
        saved = Saved(conversation.id, conversation.user_id, conversation.status, message.id)
        channel_id = conversation.channel_id
    # a saída é um pedido de exclusão: desligar o canal não a cancela
    loaded = _load(channel_id, include_disabled=meta.get("command") == EXIT)
    if loaded is None:
        return None
    return *loaded, Accepted(saved, inbound, meta.get("command"))


async def retry_stuck(now: datetime | None = None) -> int:
    """Rodada do poller: responde de novo a mensagem que ficou sem resposta (OPS-07)."""
    from app.channels import voice

    claimed = await asyncio.to_thread(_claim_stuck, now or datetime.now(UTC))

    async def resume(message_id: UUID) -> None:
        context = await asyncio.to_thread(_stuck_context, message_id)
        if context is None:
            await asyncio.to_thread(_mark, message_id, "failed", "canal ou conversa sumiu")
            return
        channel, config, item = context
        if item.command == EXIT:
            await _exit(channel, item.saved, item.inbound.reply_to, item.inbound.sender)
        elif item.command == HUMAN:
            await _to_human(channel, item.saved, item.inbound.reply_to)
        elif item.inbound.audio is not None:
            await voice.handle(
                channel, config, item.saved, item.inbound.reply_to, item.inbound.sender
            )
        elif not item.inbound.text:
            await asyncio.to_thread(_mark, message_id, "ignored", "não é texto")
        else:
            await drain(channel, config, item.saved.conversation_id)

    results = await asyncio.gather(*map(resume, claimed), return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            logger.warning("canal: retomada falhou", extra={"error_type": type(result).__name__})
    return len(claimed)
