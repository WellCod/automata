"""Mensagem recebida num canal até a resposta do agente (ADR-0044).

A rota pública só confere a assinatura e agenda este processamento: o provedor reenvia
o que não recebe 200 a tempo. Aqui a mensagem é gravada (o id externo único descarta o
reenvio), a conversa é achada ou criada e, com a conversa no bot, o agente responde.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from agno.run.cancel import acancel_run
from fastapi import HTTPException
from sqlalchemy import Float, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.channels import locks, providers
from app.data_subjects import erase_in_progress
from app.db import get_db, get_engine
from app.models.channel import Channel, ChannelConversation, ChannelMessage
from app.models.config import AgentConfig
from app.privacy import EXECUTION_ERROR, redact_text
from app.secrets import decrypt_json
from app.settings import get_settings

logger = logging.getLogger(__name__)

# respostas e motivos gravados nas mensagens e nas conversas do canal
ONLY_TEXT = "Por enquanto eu só entendo mensagens de texto."
REASON_KEYWORD = "pedido do cliente"
REASON_PAUSED = "confirmação de tool pendente"
HANDOFF_TOOL = "transferir_para_atendente"
LATE_REPLY = "a conversa passou para um atendente antes da resposta"
EXIT_MESSAGE = "Conversa encerrada. Os seus dados serão apagados."
FAILED = "Não consegui responder agora. Tente de novo em instantes."
# mensagens por minuto de uma pessoa num canal: um número não queima o orçamento do agente
PER_SENDER_LIMIT = 20
# status da mensagem recebida depois do processamento; a retomada de mensagem presa só pega
# `received`, então toda mensagem tratada precisa sair desse status
ANSWERED = "answered"
WAITING_ATTENDANT = "attendant"
PROCESSING = "processing"
CANCEL_REQUESTED = "cancel_requested"
RUN_TIMEOUT_S = 90
PROCESSING_EXPIRES = timedelta(seconds=RUN_TIMEOUT_S + 30)
ERASE_MESSAGE = "Os seus dados serão apagados."


@dataclass(frozen=True)
class Saved:
    """Mensagem recebida já gravada, com o estado da conversa no momento da gravação."""

    conversation_id: UUID
    user_id: str
    status: str
    message_id: UUID
    # o aviso de primeiro contato ainda não saiu nesta conversa
    first: bool = False


def _save_inbound(channel_id: UUID, kind: str, inbound: providers.Inbound) -> Saved | None:
    """Grava a mensagem recebida quando o titular pode continuar no canal."""
    sender = providers.user_id(kind, inbound.sender)
    with Session(get_engine()) as session:
        if erase_in_progress(session, sender):
            return None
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
        now = datetime.now(UTC)
        conversation.last_message_at = now
        first = conversation.welcomed_at is None
        if first:
            conversation.welcomed_at = now
        session.commit()
        return Saved(conversation.id, conversation.user_id, conversation.status, inserted, first)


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
        session.commit()
        return True


def wants_out(channel: Channel, text: str) -> bool:
    """Mensagem que é só a palavra de saída: "sair" no meio de uma frase não encerra."""
    folded = " ".join(_fold(text).split())
    return any(
        folded == " ".join(_fold(keyword).split()) for keyword in channel.exit_keywords or []
    )


def _erase_request(channel_id: UUID, user_id: str) -> UUID:
    from app.data_subjects import new_erase_request

    with Session(get_engine()) as session:
        return new_erase_request(session, user_id, f"channel:{channel_id}", "channel")


def _close_and_erase(request_id: UUID, conversation_id: UUID, user_id: str) -> None:
    """Encerra a conversa e apaga o titular, como um pedido de exclusão de origem canal."""
    from app.data_subjects import run_erase

    with Session(get_engine()) as session:
        conversation = session.get(ChannelConversation, conversation_id)
        if conversation is not None and conversation.user_id == user_id:
            conversation.status = "closed"
            conversation.assigned_to = None
        session.commit()
    run_erase(request_id, user_id)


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


def _responder(config: AgentConfig, session_id: str, user_id: str) -> Any:
    """O agente ou time do canal, montado como na rota: canário, guardrails, orçamento e
    memória, com o banco do Agno para o histórico da conversa."""
    from app.agents.factory import agent_from, load_team, load_version, team_from

    if config.kind == "team":
        target: Any = team_from(
            config.id, load_team(config.id, None, session_id, canary=True), memory_user=user_id
        )
    else:
        target = agent_from(
            config.id,
            load_version(config.id, None, session_id, canary=True),
            tracked=True,
            memory_user=user_id,
        )
    target.db = get_db()
    return target


def _text(run: Any) -> str:
    """Conteúdo da resposta do run como texto, vazio quando não houve."""
    content = getattr(run, "content", None)
    if content is None:
        return ""
    return content if isinstance(content, str) else str(content)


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


def _admit_model(message_id: UUID, subjects: tuple[str, ...]) -> bool:
    """Registra a admissão antes de chamar o modelo, mesmo se o worker cair depois."""
    with Session(get_engine()) as session:
        if any(erase_in_progress(session, subject) for subject in subjects):
            return False
        message = session.get(ChannelMessage, message_id, with_for_update=True)
        if message is None or message.status != PROCESSING:
            return False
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


async def _run_message(target: Any, saved: Saved, text: str, session_id: str, user_id: str) -> Any:
    run_id = str(saved.message_id)
    running = asyncio.create_task(
        target.arun(text, session_id=session_id, user_id=user_id, run_id=run_id, stream=False)
    )
    watching = asyncio.create_task(_cancel_if_erasing(saved.message_id))
    try:
        done, _ = await asyncio.wait(
            {running, watching}, timeout=RUN_TIMEOUT_S, return_when=asyncio.FIRST_COMPLETED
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


async def answer(
    channel: Channel,
    config: AgentConfig,
    saved: Saved,
    text: str,
    reply: dict[str, str],
    sender: str | None = None,
) -> None:
    """Roda o agente na sessão da conversa e manda a resposta, ou passa para atendente."""
    user_id = sender or saved.user_id
    # A exclusão de quem abriu a thread também alcança a conversa compartilhada.
    subjects = tuple(sorted({user_id, saved.user_id}))

    async def process() -> None:
        async with locks.claim(saved.message_id, subjects) as owned:
            if owned:
                await _answer(channel, config, saved, text, reply, user_id, subjects)

    # Uma tarefa de gravação em outra thread pode continuar após cancelar quem aguarda.
    worker = asyncio.create_task(process())
    try:
        await asyncio.shield(worker)
    except asyncio.CancelledError:
        await asyncio.shield(worker)
        raise


async def _answer(
    channel: Channel,
    config: AgentConfig,
    saved: Saved,
    text: str,
    reply: dict[str, str],
    user_id: str,
    subjects: tuple[str, ...],
) -> None:
    """Processa a mensagem enquanto o worker mantém a reserva no PostgreSQL."""
    session_id = str(saved.conversation_id)
    if not await asyncio.to_thread(_begin_message, saved.message_id, user_id):
        return
    asked: list[str] = []
    try:
        target = await asyncio.to_thread(_responder, config, session_id, user_id)
        if channel.handoff_enabled:
            # a tool só existe no run do canal, onde há para quem passar (ADR-0044)
            target.tools = [*(target.tools or []), _handoff_tool(asked)]
        if not await asyncio.to_thread(_admit_model, saved.message_id, subjects):
            await asyncio.to_thread(_mark, saved.message_id, "cancelled")
            return
        run = await _run_message(target, saved, text, session_id, user_id)
        if run is None or await asyncio.to_thread(_message_status, saved.message_id) != PROCESSING:
            await asyncio.to_thread(_mark, saved.message_id, "cancelled")
            return
    except Exception as exc:
        if await asyncio.to_thread(_message_status, saved.message_id) != PROCESSING:
            await asyncio.to_thread(_mark, saved.message_id, "cancelled")
            return
        logger.warning(
            "canal: agente falhou",
            extra={"channel_id": str(channel.id), "error_type": type(exc).__name__},
        )
        await asyncio.to_thread(_mark, saved.message_id, "failed", EXECUTION_ERROR)
        await asyncio.to_thread(deliver, channel, saved.conversation_id, reply, FAILED, "system")
        return
    content = redact_text(_text(run)).strip()
    paused = bool(getattr(run, "is_paused", False))
    run_id = getattr(run, "run_id", None)
    if content and not paused:
        # outra mensagem pode ter passado a conversa para uma pessoa enquanto o agente
        # pensava: a resposta fica registrada para o atendente, mas não sai
        if await asyncio.to_thread(_status, saved.conversation_id) != "bot":
            await asyncio.to_thread(
                record_outbound,
                channel.id,
                saved.conversation_id,
                "agent",
                content,
                status="ignored",
                error=LATE_REPLY,
                run_id=run_id,
                sender_id=user_id,
            )
        else:
            await asyncio.to_thread(
                deliver,
                channel,
                saved.conversation_id,
                reply,
                content,
                "agent",
                run_id,
                sender_id=user_id,
            )
    # run pausado esperando confirmação de tool não tem como seguir pelo canal
    reason = asked[0] if asked else (REASON_PAUSED if paused else None)
    if reason is not None and await asyncio.to_thread(handoff, saved.conversation_id, reason):
        await asyncio.to_thread(
            deliver, channel, saved.conversation_id, reply, channel.handoff_message, "system"
        )
    # sem isto a mensagem ficava `received` e a retomada respondia de novo depois de 2 minutos
    await asyncio.to_thread(_mark, saved.message_id, ANSWERED)


def _load(channel_id: UUID) -> tuple[Channel, AgentConfig] | None:
    """Canal ligado e o config que responde por ele, fora da sessão."""
    with Session(get_engine()) as session:
        channel = session.get(Channel, channel_id)
        if channel is None or not channel.enabled:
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


async def handle(channel_id: UUID, messages: list[providers.Inbound], limiter: Any = None) -> None:
    """Processa as mensagens de um webhook, uma de cada vez, na ordem em que chegaram."""
    loaded = await asyncio.to_thread(_load, channel_id)
    if loaded is None:
        return
    channel, config = loaded
    for inbound in messages:
        saved = await asyncio.to_thread(_save_inbound, channel.id, channel.kind, inbound)
        if saved is None:
            continue
        if limiter is not None:
            limit_reason = _over_limit(limiter, channel.id, inbound.sender)
            if limit_reason is not None:
                await asyncio.to_thread(_mark, saved.message_id, "ignored", limit_reason)
                continue
        if inbound.text is None:
            await asyncio.to_thread(_mark, saved.message_id, "ignored", "não é texto")
            await asyncio.to_thread(
                deliver, channel, saved.conversation_id, inbound.reply_to, ONLY_TEXT, "system"
            )
            continue
        if wants_out(channel, inbound.text):
            # a saída vale também com uma pessoa atendendo (ADR-0045)
            await asyncio.to_thread(_mark, saved.message_id, ANSWERED)
            sender = providers.user_id(channel.kind, inbound.sender)
            request_id = await asyncio.to_thread(_erase_request, channel.id, sender)
            try:
                await asyncio.to_thread(
                    deliver,
                    channel,
                    saved.conversation_id,
                    inbound.reply_to,
                    EXIT_MESSAGE if sender == saved.user_id else ERASE_MESSAGE,
                    "system",
                )
            finally:
                await asyncio.to_thread(_close_and_erase, request_id, saved.conversation_id, sender)
            continue
        if saved.status != "bot":
            # com uma pessoa atendendo, a mensagem espera na fila de conversas; marcada à
            # parte para o agente não respondê-la quando a conversa voltar ao bot
            await asyncio.to_thread(_mark, saved.message_id, WAITING_ATTENDANT)
            continue
        if saved.first and channel.welcome_message.strip():
            await asyncio.to_thread(
                deliver,
                channel,
                saved.conversation_id,
                inbound.reply_to,
                channel.welcome_message.strip(),
                "system",
            )
        if wants_human(channel, inbound.text):
            if await asyncio.to_thread(handoff, saved.conversation_id, REASON_KEYWORD):
                await asyncio.to_thread(
                    deliver,
                    channel,
                    saved.conversation_id,
                    inbound.reply_to,
                    channel.handoff_message,
                    "system",
                )
            await asyncio.to_thread(_mark, saved.message_id, WAITING_ATTENDANT)
            continue
        await answer(
            channel,
            config,
            saved,
            inbound.text,
            inbound.reply_to,
            sender=providers.user_id(channel.kind, inbound.sender),
        )


# mensagem recebida e não respondida: o processo caiu entre o 200 ao provedor e a resposta
STUCK_AFTER = timedelta(minutes=2)
STUCK_GIVE_UP = timedelta(hours=1)
RETRYING = "retrying"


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
                    ChannelMessage.status.in_([PROCESSING, RETRYING])
                    & (
                        func.coalesce(
                            ChannelMessage.meta["processing_since"].astext.cast(Float),
                            func.extract("epoch", ChannelMessage.created_at),
                        )
                        < (now - PROCESSING_EXPIRES).timestamp()
                    ),
                ),
                ChannelConversation.status == "bot",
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
            # Depois da admissão, uma queda deixa o resultado desconhecido. A retomada
            # automática poderia cobrar o modelo ou enviar a resposta duas vezes.
            if (message.meta or {}).get("model_started") or created_at < now - STUCK_GIVE_UP:
                message.status = "failed"
                message.error = "interrompida antes da resposta"
            else:
                message.status = RETRYING
                message.meta = {**(message.meta or {}), "processing_since": now.timestamp()}
                retry_ids.append(message_id)
        session.commit()
        return retry_ids


# canal, config, mensagem gravada, texto, destino da resposta e remetente
_Stuck = tuple[Channel, AgentConfig, Saved, str, dict[str, str], str]


def _stuck_context(message_id: UUID) -> _Stuck | None:
    """Remonta o que o `answer` precisa a partir da mensagem gravada."""
    with Session(get_engine()) as session:
        message = session.get(ChannelMessage, message_id)
        if message is None:
            return None
        conversation = session.get(ChannelConversation, message.conversation_id)
        if conversation is None:
            return None
        message_meta = message.meta or {}
        sender = str(message_meta.get("sender") or conversation.user_id)
        reply = dict(message_meta.get("reply_to") or {})
        saved = Saved(conversation.id, conversation.user_id, conversation.status, message.id)
        channel_id = conversation.channel_id
        text = message.text
    loaded = _load(channel_id)
    if loaded is None:
        return None
    channel, config = loaded
    return channel, config, saved, text, reply, sender


async def retry_stuck(now: datetime | None = None) -> int:
    """Rodada do poller: responde de novo a mensagem que ficou sem resposta (OPS-07)."""
    claimed = await asyncio.to_thread(_claim_stuck, now or datetime.now(UTC))
    for message_id in claimed:
        context = await asyncio.to_thread(_stuck_context, message_id)
        if context is None:
            await asyncio.to_thread(_mark, message_id, "failed", "canal ou conversa sumiu")
            continue
        channel, config, saved, text, reply, sender = context
        # o answer marca a mensagem como respondida, ou como falha se o agente falhar
        await answer(channel, config, saved, text, reply, sender=sender)
    return len(claimed)
