"""Áudio do WhatsApp até o texto (ADR-0061): baixa da Meta, mede e transcreve na OpenAI.

O áudio só existe na memória deste processo: não vai para disco, banco nem log. Aqui fica o
que fala com os provedores e com o orçamento; a fila da conversa está em `voice.py`.
"""

import logging
import os
import re
from time import monotonic
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from openai import OpenAI, OpenAIError

from app.billing_source import billing_source, model_billing_label
from app.budget import BudgetGuardrail, cached_spend, hard_limit
from app.caller_budget import check_subject
from app.channels import providers
from app.instance_budget import check_cached_hard_stop
from app.models.channel import Channel
from app.models.config import AgentConfig
from app.person_budget import check_person
from app.settings import demo_replay
from app.side_usage import Caller, record_side_cost

logger = logging.getLogger(__name__)

# dólares por minuto de áudio (tabela pública da OpenAI em 2026-12-23). Só entra modelo com
# preço: sem ele o gasto não contaria nos orçamentos. Os `gpt-4o-transcribe` e o `whisper-1`
# ficam de fora porque a OpenAI os desliga em 2027-02-26
TRANSCRIPTION_PRICES: dict[str, float] = {"gpt-transcribe": 0.0045}

# a gravação de voz do WhatsApp é sempre Ogg com Opus, e é o formato cuja duração dá para
# medir sem dependência nova
ACCEPTED_MIME = "audio/ogg"
MAX_BYTES = 2 * 1024 * 1024
MAX_SECONDS = 300
MAX_TRANSCRIPT_CHARS = 20_000
# somados, ficam abaixo dos 120 s que a exclusão do titular espera pelo trabalho do canal
DOWNLOAD_TIMEOUT_S = 30.0
TRANSCRIPTION_TIMEOUT_S = 45.0

# host que a documentação da Meta mostra no `audio.url`. O token do canal só vai para ele
MEDIA_HOSTS = frozenset({"lookaside.fbsbx.com"})
_MEDIA_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")

OPUS_RATE = 48_000


class AudioError(RuntimeError):
    """O áudio não virou texto; a mensagem é um motivo curto, sem conteúdo do provedor."""


def available_models() -> list[str]:
    """Modelos que o owner pode escolher; nenhum sem a chave da OpenAI ou no modo demo."""
    if demo_replay() or not os.environ.get("OPENAI_API_KEY"):
        return []
    return list(TRANSCRIPTION_PRICES)


def model_of(channel: Channel) -> str | None:
    """Modelo ligado no canal e disponível agora; None vale como desligado."""
    model = channel.transcription_model
    return model if model in available_models() else None


def accepts(mime_type: str) -> bool:
    return mime_type.partition(";")[0].strip().lower() == ACCEPTED_MIME


def check_budgets(config: AgentConfig, user_id: str) -> None:
    """Os mesmos tetos do run, antes de gastar com a transcrição; levanta `InputCheckError`."""
    limit_usd = hard_limit(config)
    if limit_usd is not None:
        BudgetGuardrail(config.id, limit_usd).check_spend(cached_spend(config.id))
    check_subject(user_id)
    check_person()
    check_cached_hard_stop()


def _check_media_url(url: str) -> None:
    """Recusa endereço fora da Meta: o download leva o token do canal no cabeçalho."""
    parts = urlsplit(url)
    trusted = (
        parts.scheme == "https"
        and parts.hostname in MEDIA_HOSTS
        and parts.port in (None, 443)
        and parts.username is None
        and parts.password is None
    )
    if not trusted:
        # só o host: o resto do endereço dá acesso ao áudio
        logger.warning("canal: host de mídia recusado", extra={"host": parts.hostname})
        raise AudioError("endereço de mídia fora da Meta")


def download(creds: dict[str, str], media_id: str) -> bytes:
    """Áudio pelo id da mídia, com o teto de bytes conferido enquanto chega.

    O endereço vem de uma consulta à Graph API, e não do webhook: ele vale 5 minutos, e a
    retomada de uma mensagem parada passa disso.
    """
    if not _MEDIA_ID.fullmatch(media_id):
        raise AudioError("mídia sem id válido")
    headers = {"Authorization": f"Bearer {creds['access_token']}"}
    deadline = monotonic() + DOWNLOAD_TIMEOUT_S
    try:
        with providers._http() as client:
            media = client.get(
                f"{providers.graph_url()}/{media_id}",
                params={"phone_number_id": creds["phone_number_id"]},
                headers=headers,
            )
            info: Any = media.json() if media.status_code == 200 else None
            if not isinstance(info, dict):
                raise AudioError(f"a Meta não entregou o áudio ({media.status_code})")
            if not accepts(str(info.get("mime_type") or "")):
                raise AudioError("tipo de áudio não aceito")
            declared_size = info.get("file_size")
            if isinstance(declared_size, int | str) and int(declared_size) > MAX_BYTES:
                raise AudioError("áudio grande demais")
            url = str(info.get("url") or "")
            _check_media_url(url)
            # sem compressão: um corpo pequeno que se expande passaria do teto num pedaço só
            with client.stream(
                "GET",
                url,
                headers={**headers, "Accept-Encoding": "identity"},
                follow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    raise AudioError(f"a Meta não entregou o áudio ({response.status_code})")
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise AudioError("áudio comprimido na entrega")
                content = bytearray()
                for chunk in response.iter_raw():
                    content += chunk
                    if len(content) > MAX_BYTES:
                        raise AudioError("áudio grande demais")
                    if monotonic() > deadline:
                        raise AudioError("a entrega do áudio passou do prazo")
                return bytes(content)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        raise AudioError(f"download do áudio falhou: {type(exc).__name__}") from exc


def _packet_samples(packet: bytes) -> int:
    """Amostras de um pacote Opus, pelo primeiro byte (RFC 6716, seção 3.1)."""
    if not packet:
        return 0
    configuration, frame_code = packet[0] >> 3, packet[0] & 0b11
    if configuration < 12:
        frame_ms = (10.0, 20.0, 40.0, 60.0)[configuration % 4]
    elif configuration < 16:
        frame_ms = (10.0, 20.0)[configuration % 2]
    else:
        frame_ms = (2.5, 5.0, 10.0, 20.0)[configuration % 4]
    if frame_code == 0:
        frames = 1
    elif frame_code in (1, 2):
        frames = 2
    else:
        frames = packet[1] & 0x3F if len(packet) > 1 else 0
    return int(frames * frame_ms * OPUS_RATE / 1000)


def opus_seconds(content: bytes) -> float:
    """Duração de um Ogg Opus; `AudioError` quando o arquivo não é um.

    Conta os pacotes, além de ler a posição final que o arquivo declara, e fica com o maior:
    um arquivo que mente a duração não passa do teto. Fluxo múltiplo ou encadeado, que o
    WhatsApp não grava, é recusado. Para assim que passa de `MAX_SECONDS`.
    """
    broken = AudioError("arquivo de áudio inválido")
    position = packet_index = samples = declared = pre_skip = 0
    serial: bytes | None = None
    packet = bytearray()
    while position < len(content):
        header = content[position : position + 27]
        if len(header) < 27 or header[:4] != b"OggS":
            raise broken
        if serial is None:
            serial = header[14:18]
        elif header[14:18] != serial or header[5] & 0b10:
            raise broken
        sizes = content[position + 27 : position + 27 + header[26]]
        body = position + 27 + header[26]
        if len(sizes) < header[26] or body + sum(sizes) > len(content):
            raise broken
        for size in sizes:
            packet += content[body : body + size]
            body += size
            if size == 255:
                # segmento cheio: o pacote continua no próximo
                continue
            if packet_index == 0:
                if not packet.startswith(b"OpusHead") or len(packet) < 19:
                    raise broken
                pre_skip = int.from_bytes(packet[10:12], "little")
            elif packet_index > 1:
                # o segundo pacote são as etiquetas do arquivo
                samples += _packet_samples(bytes(packet))
            packet_index += 1
            packet.clear()
        granule = int.from_bytes(header[6:14], "little", signed=True)
        declared = max(declared, granule - pre_skip)
        if max(samples, declared) > MAX_SECONDS * OPUS_RATE:
            break
        position = body
    if max(samples, declared) <= 0:
        raise broken
    return max(samples, declared) / OPUS_RATE


def check_duration(content: bytes) -> float:
    seconds = opus_seconds(content)
    if seconds > MAX_SECONDS:
        raise AudioError("áudio longo demais")
    return seconds


def _client() -> OpenAI:
    """Sem nova tentativa: a primeira pode ter sido cobrada mesmo sem resposta."""
    return OpenAI(max_retries=0, timeout=TRANSCRIPTION_TIMEOUT_S)


def transcribe(model: str, content: bytes, seconds: float, caller: Caller) -> str:
    """Texto do áudio, com o custo gravado antes de qualquer outra coisa poder falhar."""
    try:
        with _client() as client:
            result = client.audio.transcriptions.create(
                model=model,
                file=("audio.ogg", content, ACCEPTED_MIME),
                response_format="json",
            )
    except OpenAIError as exc:
        raise AudioError(f"transcrição falhou: {type(exc).__name__}") from exc
    # a OpenAI cobra por minuto e informa os segundos; sem eles vale a duração medida
    billed_seconds = seconds
    if result.usage is not None and result.usage.type == "duration":
        billed_seconds = result.usage.seconds
    record_side_cost(
        caller,
        model,
        billed_seconds / 60 * TRANSCRIPTION_PRICES[model],
        provider=billing_source(model_billing_label("openai")),
    )
    text = result.text.strip()
    if not text:
        raise AudioError("nenhuma fala reconhecida")
    return text[:MAX_TRANSCRIPT_CHARS]


def caller_of(config: AgentConfig, user_id: str, message_id: UUID) -> Caller:
    """O custo é do agente do canal e entra no turno, cujo run tem o id da mensagem."""
    return Caller(config.id, user_id, str(message_id))
