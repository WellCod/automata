"""Mensagem de áudio na fila da conversa, até virar texto ou recusa (ADR-0061).

Enquanto o áudio é transcrito, o que a pessoa escreveu depois dele espera: responder fora de
ordem é responder sem saber do que ela falou. O texto pronto segue como mensagem comum, então
guardrails, palavra de saída, passagem para atendente e limites são os mesmos.
"""

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from agno.exceptions import InputCheckError
from sqlalchemy.orm import Session

from app.channels import audio, locks, service
from app.data_subjects import erase_in_progress
from app.db import get_engine
from app.models.channel import Channel, ChannelMessage
from app.models.config import AgentConfig
from app.secrets import decrypt_json
from app.spend_scope import current_person, person_in

logger = logging.getLogger(__name__)

NOT_TRANSCRIBED = "áudio não transcrito"


class _Abandoned(Exception):
    """A exclusão do titular começou, ou outro worker tratou a mensagem: nada mais a fazer."""


async def handle(
    channel: Channel,
    config: AgentConfig,
    saved: service.Saved,
    reply_to: dict[str, str],
    sender: str,
) -> None:
    """Transcreve a mensagem e a devolve à fila da conversa."""

    async def process() -> bool:
        # a trava da mensagem impede a retomada de correr junto; a do titular segura a
        # exclusão até o áudio sair da memória
        async with (
            service.slot(channel.id),
            locks.claim(None, (saved.message_id,), (sender,)) as owned,
        ):
            if not owned:
                return False
            return await asyncio.to_thread(_process, channel, config, saved, reply_to, sender)

    if not await service.finish_if_cancelled(process()):
        return
    # recusado ou transcrito, o áudio não segura mais quem estava atrás dele
    command = await asyncio.to_thread(_command_of, saved.message_id)
    if command == service.EXIT:
        await service._exit(channel, saved, reply_to, sender)
        return
    if command == service.HUMAN:
        await service._to_human(channel, saved, reply_to)
    await service.drain(channel, config, saved.conversation_id)


def _command_of(message_id: UUID) -> str | None:
    """Pedido dito no áudio, já gravado com a transcrição."""
    with Session(get_engine()) as session:
        message = session.get(ChannelMessage, message_id)
        if message is None or message.status != "received":
            return None
        return (message.meta or {}).get("command")


def _process(
    channel: Channel,
    config: AgentConfig,
    saved: service.Saved,
    reply_to: dict[str, str],
    sender: str,
) -> bool:
    """Roda inteiro numa thread. True quando a mensagem saiu da espera pela transcrição."""
    pending = _begin(saved.message_id, sender)
    if pending is None:
        return False
    # a espera por vaga pode ter sido longa: o canal pode ter sido desligado nesse meio tempo
    loaded = service._load(channel.id)
    if loaded is None:
        _drop(saved.message_id, "cancelled", service.CHANNEL_OFF)
        return True
    channel, config = loaded
    notified = service._welcome(channel, saved.conversation_id, reply_to)
    try:
        # vale só nesta thread, que tem uma cópia do contexto (ADR-0065)
        current_person.set(person_in("channel", channel.id, sender))
        model = audio.model_of(channel)
        if model is None:
            raise audio.AudioError("transcrição desligada")
        if pending.get("transcription_started"):
            # a primeira chamada pode ter sido cobrada: a queda não paga a segunda
            raise audio.AudioError("interrompida antes do texto")
        if not notified:
            # a voz não vai a outro provedor sem a pessoa ter sido avisada
            raise audio.AudioError("o aviso da transcrição não saiu")
        audio.check_budgets(config, sender)
        content = audio.download(
            decrypt_json(channel.credentials_encrypted), str(pending["audio"]["id"])
        )
        seconds = audio.check_duration(content)
        _admit_transcription(saved.message_id, sender)
        text = audio.transcribe(
            model, content, seconds, audio.caller_of(config, sender, saved.message_id)
        )
        _keep_text(channel, saved.message_id, text)
    except _Abandoned:
        return False
    except InputCheckError as exc:
        # a mensagem do orçamento é escrita para quem conversa, como na resposta do agente
        _refuse(channel, saved, reply_to, "orçamento esgotado", str(exc))
    except audio.AudioError as exc:
        _refuse(channel, saved, reply_to, str(exc), service.ONLY_TEXT)
    except Exception as exc:
        logger.warning(
            "canal: transcrição falhou",
            extra={"channel_id": str(channel.id), "error_type": type(exc).__name__},
        )
        _refuse(channel, saved, reply_to, "falha interna", service.ONLY_TEXT)
    return True


def _begin(message_id: UUID, sender: str) -> dict[str, Any] | None:
    """Reserva a mensagem e devolve o que ela guarda; None quando não há o que transcrever."""
    with Session(get_engine()) as session:
        if erase_in_progress(session, sender):
            return None
        message = session.get(ChannelMessage, message_id, with_for_update=True)
        if message is None or message.status not in ("received", service.RETRYING):
            return None
        meta = dict(message.meta or {})
        if not meta.get("audio"):
            return None
        message.status = service.TRANSCRIBING
        message.meta = {**meta, "processing_since": datetime.now(UTC).timestamp()}
        session.commit()
        return meta


def _waiting_text(session: Session, message_id: UUID) -> ChannelMessage:
    message = session.get(ChannelMessage, message_id, with_for_update=True)
    if message is None or message.status != service.TRANSCRIBING:
        raise _Abandoned
    return message


def _admit_transcription(message_id: UUID, sender: str) -> None:
    """Marca antes de chamar a OpenAI, para uma queda não repetir a cobrança."""
    with Session(get_engine()) as session:
        erasing = erase_in_progress(session, sender)
        message = _waiting_text(session, message_id)
        if erasing:
            message.status = "cancelled"
        else:
            message.meta = {**(message.meta or {}), "transcription_started": True}
        session.commit()
    if erasing:
        raise _Abandoned


def _keep_text(channel: Channel, message_id: UUID, text: str) -> None:
    """A mensagem passa a ser o texto e volta a `received`, como se tivesse sido digitada."""
    command = service._command(channel, text)
    with Session(get_engine()) as session:
        message = _waiting_text(session, message_id)
        message.text = text
        message.status = "received"
        requested = {"command": command} if command else {}
        message.meta = {**service.without_media_id(message), **requested}
        session.commit()


def _drop(message_id: UUID, status: str, error: str) -> bool:
    """Encerra a mensagem sem texto e esquece o áudio; False quando outro já a tratou."""
    with Session(get_engine()) as session:
        message = session.get(ChannelMessage, message_id, with_for_update=True)
        if message is None or message.status != service.TRANSCRIBING:
            return False
        message.status = status
        message.error = error
        message.meta = service.without_media_id(message)
        session.commit()
        return True


def _refuse(
    channel: Channel,
    saved: service.Saved,
    reply_to: dict[str, str],
    reason: str,
    answer: str,
) -> None:
    if _drop(saved.message_id, "ignored", f"{NOT_TRANSCRIBED}: {reason}"):
        service.deliver(channel, saved.conversation_id, reply_to, answer, "system")
