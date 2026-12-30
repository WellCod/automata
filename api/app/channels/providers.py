"""WhatsApp (Cloud API) e Slack (Events API): assinatura, leitura e envio (ADR-0044).

Cada provedor sabe conferir a assinatura do webhook, tirar do corpo as mensagens de
texto e mandar a resposta. A saída passa pelo `guarded_client`.
"""

import hashlib
import hmac
import logging
import re
import time
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx

from app.mcp.egress import guarded_client
from app.settings import get_settings

logger = logging.getLogger(__name__)

# a Meta desliga cada versão uns dois anos depois da seguinte; esta vale até 29/07/2028
GRAPH_VERSION = "v25.0"
SLACK_URL = "https://slack.com/api"
# fora das 24 horas depois da última mensagem do contato, a Meta só aceita modelo aprovado
WINDOW_CLOSED_CODE = 131047
WINDOW_CLOSED = "A janela de 24 horas está fechada."
# códigos da Meta que quem atende consegue resolver ou precisa entender
_KNOWN_CODES: dict[int | None, str] = {
    WINDOW_CLOSED_CODE: WINDOW_CLOSED,
    131026: "O número não recebe mensagens deste canal.",
    131049: "A Meta segurou a mensagem para não cansar o contato. Tente em outro dia.",
    131050: "A pessoa pediu à Meta para não receber mensagens de marketing desta empresa.",
    131062: "Esta mensagem só pode ser enviada a quem mostra o telefone.",
    132000: "As variáveis não batem com o modelo.",
    132001: "O modelo não existe neste idioma ou não está aprovado.",
    132012: "Uma variável está num formato que o modelo não aceita.",
    132015: "O modelo está pausado pela Meta por baixa qualidade.",
    132016: "O modelo foi desativado pela Meta.",
}
TIMEOUT_S = 15.0
# 5 minutos de tolerância no relógio do Slack, como a documentação dele pede
SLACK_MAX_AGE_S = 300
# teto de texto por mensagem de cada provedor; a resposta maior é cortada
WHATSAPP_MAX_TEXT = 4096
SLACK_MAX_TEXT = 3900

CREDENTIAL_FIELDS: dict[str, tuple[str, ...]] = {
    "whatsapp": ("access_token", "phone_number_id", "app_secret", "verify_token"),
    "slack": ("bot_token", "signing_secret"),
    # não há provedor: a página do visitante busca a resposta (ADR-0060)
    "web": (),
}


class SendError(RuntimeError):
    """O provedor recusou ou não respondeu; a mensagem fica `failed` com o motivo.

    `unconfirmed` é a falta de resposta: a mensagem pode ter saído.
    """

    def __init__(self, message: str, *, unconfirmed: bool = False) -> None:
        super().__init__(message)
        self.unconfirmed = unconfirmed


@dataclass(frozen=True)
class AudioRef:
    """Áudio citado no webhook: só o id e o tipo, nunca o conteúdo nem o endereço."""

    media_id: str
    mime_type: str


@dataclass(frozen=True)
class Inbound:
    """Mensagem recebida, já reduzida ao que o canal usa."""

    external_id: str
    conversation_key: str
    sender: str
    text: str | None
    # para responder na mesma thread do Slack
    reply_to: dict[str, str]
    audio: AudioRef | None = None
    # hora no provedor: o webhook atrasado não estica a janela de 24 horas
    sent_at: datetime | None = None
    # como o WhatsApp identificou a pessoa: um dos dois, ou os dois (ADR-0070)
    phone: str | None = None
    bsuid: str | None = None


@dataclass(frozen=True)
class Reaction:
    """Reação numa mensagem nossa, já lida como avaliação (ADR-0054)."""

    sender: str
    # id da mensagem no provedor, o que `send` devolveu
    message_id: str
    # good, bad ou nada, quando a reação deixou de existir
    rating: Literal["good", "bad"] | None
    # no Slack a reação retirada só desfaz a nota que ela mesma deu
    undoes: Literal["good", "bad"] | None = None
    # canal do Slack: o `ts` se repete entre canais
    room: str | None = None
    at: datetime | None = None
    phone: str | None = None
    bsuid: str | None = None


def _event_time(value: Any) -> datetime | None:
    """Hora do evento em segundos desde 1970, que os dois provedores mandam como texto."""
    try:
        return datetime.fromtimestamp(float(value), UTC)
    except TypeError, ValueError, OverflowError, OSError:
        return None


def graph_url() -> str:
    """Endereço da Graph API; em desenvolvimento pode ser o do simulador."""
    return f"{get_settings().whatsapp_api_url or 'https://graph.facebook.com'}/{GRAPH_VERSION}"


def _http() -> httpx.Client:
    simulator = urlsplit(get_settings().whatsapp_api_url).hostname
    return guarded_client(timeout=TIMEOUT_S, trusted_host=simulator)


def _hmac_ok(secret: str, message: bytes, expected: str) -> bool:
    """HMAC-SHA256 em hex confere com o recebido, em tempo constante."""
    digest = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    # em bytes: str fora do ASCII levanta TypeError no compare_digest e virava 500 (SEC-09)
    return hmac.compare_digest(digest.encode(), expected.encode("utf-8", "replace"))


# --- WhatsApp -----------------------------------------------------------------


def whatsapp_signature_ok(creds: dict[str, str], body: bytes, header: str | None) -> bool:
    """Confere o `X-Hub-Signature-256` da Meta sobre o corpo cru com o app secret."""
    if not header or not header.startswith("sha256="):
        return False
    return _hmac_ok(creds["app_secret"], body, header.removeprefix("sha256="))


def _whatsapp_values(
    payload: dict[str, Any], phone_number_id: str | None
) -> Iterator[dict[str, Any]]:
    """Blocos do webhook que são do número do canal.

    O app da Meta manda ao mesmo endereço os eventos de todos os números dele: sem a
    conferência, o agente responderia por um número quem escreveu a outro.
    """
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            destination = (value.get("metadata") or {}).get("phone_number_id")
            if phone_number_id and destination and str(destination) != phone_number_id:
                logger.warning("canal: evento de outro número do WhatsApp ignorado")
                continue
            yield value


def _whatsapp_person(message: dict[str, Any]) -> tuple[str | None, str | None]:
    """Telefone e id da Meta de quem mandou; só um deles é garantido (ADR-0070).

    O telefone falta para quem tem nome de usuário e não o mostra.
    """
    from app.channels.identity import BSUID

    phone = str(message.get("from") or "")
    bsuid = str(message.get("from_user_id") or "")
    return phone or None, bsuid if BSUID.fullmatch(bsuid) else None


def whatsapp_messages(payload: dict[str, Any], phone_number_id: str | None = None) -> list[Inbound]:
    """Mensagens de quem fala com o número do canal."""
    inbound_messages: list[Inbound] = []
    for value in _whatsapp_values(payload, phone_number_id):
        for message in value.get("messages") or []:
            message_id = str(message.get("id") or "")
            kind = message.get("type")
            # reação vai para `whatsapp_reactions`; `system` é aviso da Meta, como a troca de
            # número, e responder a ele mandaria à pessoa o pedido para escrever em texto
            if not message_id or kind in ("reaction", "system"):
                continue
            phone, bsuid = _whatsapp_person(message)
            sender = phone or bsuid
            if sender is None:
                # sem isto a mensagem some com 200 e ninguém fica sabendo
                logger.warning("canal: mensagem do WhatsApp sem remetente legível ignorada")
                continue
            # mídia, localização e afins entram com texto None
            body = (message.get("text") or {}).get("body") if kind == "text" else None
            if kind == "button":
                # toque na resposta rápida de um modelo de mensagem: o texto é o do botão
                body = (message.get("button") or {}).get("text")
            recording = (message.get("audio") or {}) if kind == "audio" else {}
            inbound_messages.append(
                Inbound(
                    external_id=message_id,
                    conversation_key=sender,
                    sender=sender,
                    text=str(body) if body else None,
                    reply_to={"to": phone} if phone else {"recipient": sender},
                    audio=(
                        AudioRef(str(recording["id"]), str(recording.get("mime_type") or ""))
                        if recording.get("id")
                        else None
                    ),
                    sent_at=_event_time(message.get("timestamp")),
                    phone=phone,
                    bsuid=bsuid,
                )
            )
    return inbound_messages


def _emoji_rating(emoji: str) -> Literal["good", "bad"] | None:
    """Polegar para cima ou para baixo em qualquer tom de pele; o resto não é nota."""
    if emoji.startswith("👍"):
        return "good"
    return "bad" if emoji.startswith("👎") else None


def whatsapp_reactions(
    payload: dict[str, Any], phone_number_id: str | None = None
) -> list[Reaction]:
    """Reações de quem fala com o número do canal.

    O WhatsApp guarda uma reação por pessoa e mensagem: outro emoji troca a anterior, e a
    retirada chega sem o campo `emoji`. Nos dois casos a nota deixa de valer.
    """
    reactions: list[Reaction] = []
    for value in _whatsapp_values(payload, phone_number_id):
        for message in value.get("messages") or []:
            reaction = message.get("reaction") or {}
            phone, bsuid = _whatsapp_person(message)
            sender, target = phone or bsuid, reaction.get("message_id")
            if message.get("type") != "reaction" or not sender or not target:
                continue
            reactions.append(
                Reaction(
                    sender=sender,
                    message_id=str(target),
                    rating=_emoji_rating(str(reaction.get("emoji") or "")),
                    at=_event_time(message.get("timestamp")),
                    phone=phone,
                    bsuid=bsuid,
                )
            )
    return reactions


def whatsapp_failures(
    payload: dict[str, Any], phone_number_id: str | None = None
) -> dict[str, str]:
    """Mensagens nossas que a Meta aceitou e depois não entregou: id e motivo."""
    failures: dict[str, str] = {}
    for value in _whatsapp_values(payload, phone_number_id):
        for status in value.get("statuses") or []:
            if status.get("status") != "failed" or not status.get("id"):
                continue
            code = ((status.get("errors") or [{}])[0] or {}).get("code")
            failures[str(status["id"])] = _whatsapp_reason(
                "WhatsApp não entregou", code if type(code) is int else None
            )
    return failures


def _whatsapp_reason(prefix: str, code: int | None) -> str:
    """Motivo legível a partir do código da Meta, sem reutilizar o texto recebido."""
    reason = f"{prefix} (código {code})" if code is not None else prefix
    return f"{reason}. {_KNOWN_CODES[code]}" if code in _KNOWN_CODES else reason


# **negrito** ou ***negrito*** do Markdown, na mesma linha e sem espaço junto dos asteriscos
_MARKDOWN_BOLD = re.compile(r"\*{2,3}(?=\S)([^*\n]+)(?<=\S)\*{2,3}")


def _single_star_bold(text: str) -> str:
    """Troca o negrito do Markdown, que o modelo escreve, pelo do WhatsApp e do Slack."""
    return _MARKDOWN_BOLD.sub(r"*\1*", text)


def whatsapp_send(creds: dict[str, str], reply_to: dict[str, str], text: str) -> str | None:
    """Envia texto pela Cloud API; devolve o id da mensagem no WhatsApp."""
    return _whatsapp_post(
        creds,
        reply_to,
        {"type": "text", "text": {"body": _single_star_bold(text)[:WHATSAPP_MAX_TEXT]}},
    )


def whatsapp_send_template(
    creds: dict[str, str], reply_to: dict[str, str], template: dict[str, Any]
) -> str | None:
    """Envia um modelo aprovado; `template` é o objeto da Cloud API, já conferido."""
    return _whatsapp_post(creds, reply_to, {"type": "template", "template": template})


def _whatsapp_post(
    creds: dict[str, str], reply_to: dict[str, str], message: dict[str, Any]
) -> str | None:
    """Manda a mensagem e traduz a recusa num motivo sem texto do provedor.

    `reply_to` traz o telefone em `to` ou o id da Meta em `recipient`, os nomes da Cloud API.
    """
    payload = {"messaging_product": "whatsapp", **reply_to, **message}
    try:
        with _http() as client:
            response = client.post(
                f"{graph_url()}/{creds['phone_number_id']}/messages",
                json=payload,
                headers={"Authorization": f"Bearer {creds['access_token']}"},
            )
    except (httpx.HTTPError, ValueError) as exc:
        # sem conexão nada saiu; depois dela, a Meta pode ter aceitado sem conseguir dizer
        never_left = isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, ValueError))
        raise SendError(
            f"WhatsApp fora do ar: {exc.__class__.__name__}", unconfirmed=not never_left
        ) from exc
    if response.status_code >= 400:
        code = None
        with suppress(AttributeError, ValueError):
            code = response.json().get("error", {}).get("code")
        # O motivo conhecido fica legível sem reutilizar o texto recebido.
        detail = f", código {code}" if type(code) is int else ""
        refusal = f"WhatsApp recusou ({response.status_code}{detail})"
        if type(code) is int and code in _KNOWN_CODES:
            refusal += f". {_KNOWN_CODES[code]}"
        raise SendError(refusal, unconfirmed=response.status_code >= 500)
    with suppress(AttributeError, IndexError, KeyError, TypeError, ValueError):
        return str(response.json()["messages"][0]["id"])
    return None


# --- Slack --------------------------------------------------------------------


def slack_signature_ok(
    creds: dict[str, str],
    body: bytes,
    timestamp: str | None,
    signature: str | None,
    now: float | None = None,
) -> bool:
    """Confere a assinatura v0 do Slack e recusa pedido velho, contra replay."""
    if not timestamp or not signature or not signature.startswith("v0="):
        return False
    try:
        age = abs((now or time.time()) - int(timestamp))
    except ValueError:
        return False
    if age > SLACK_MAX_AGE_S:
        return False
    signed_base = b"v0:" + timestamp.encode() + b":" + body
    return _hmac_ok(creds["signing_secret"], signed_base, signature.removeprefix("v0="))


# menção no começo do texto ("<@U123> sair"): é o endereço, não faz parte da mensagem
_LEADING_MENTIONS = re.compile(r"^(?:\s*<@[A-Z0-9]+(?:\|[^>]*)?>[\s,:]*)+")


# os três caracteres que o Slack reserva para menção, link e aviso ao canal
_SLACK_ESCAPES = (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"))
_CUT_ESCAPE = re.compile(r"&[a-z]*$")


def _slack_escape(text: str) -> str:
    """Texto que o Slack mostra como está, sem virar menção nem link com outro nome.

    Quem conversa pode fazer o agente repetir `<!channel>` ou `<https://...|rótulo>`.
    """
    for character, escaped in _SLACK_ESCAPES:
        text = text.replace(character, escaped)
    # o corte no tamanho máximo pode cair no meio de um escape
    return _CUT_ESCAPE.sub("", text[:SLACK_MAX_TEXT])


def _slack_unescape(text: str) -> str:
    # o "&" por último, para "&amp;lt;" voltar a ser o "&lt;" que a pessoa digitou
    for character, escaped in reversed(_SLACK_ESCAPES):
        text = text.replace(escaped, character)
    return text


def slack_messages(payload: dict[str, Any]) -> list[Inbound]:
    """Mensagem direta ou menção ao app; mensagem de bot (inclusive a nossa) fica de fora."""
    if payload.get("type") != "event_callback":
        return []
    event = payload.get("event") or {}
    if event.get("type") not in ("message", "app_mention"):
        return []
    if event.get("bot_id") or event.get("subtype"):
        return []
    user, channel, text = event.get("user"), event.get("channel"), event.get("text")
    if not user or not channel:
        return []
    # quem só menciona o app, sem mais nada, ainda recebe resposta
    text = _slack_unescape(_LEADING_MENTIONS.sub("", str(text)) or str(text)) if text else None
    is_dm = event.get("channel_type") == "im"
    message_ts = event.get("ts")
    thread = str(event.get("thread_ts") or message_ts or "")
    # mensagem direta é uma conversa só; em canal, cada thread é uma conversa
    conversation_key = str(channel) if is_dm else f"{channel}:{thread}"
    reply_target: dict[str, str] = {"channel": str(channel)}
    if not is_dm and thread:
        reply_target["thread_ts"] = thread
    return [
        Inbound(
            # message e app_mention da mesma mensagem compartilham canal e ts.
            external_id=(
                f"{channel}:{message_ts}"
                if message_ts
                else str(payload.get("event_id") or event.get("client_msg_id") or thread)
            ),
            conversation_key=conversation_key,
            sender=str(user),
            text=text,
            reply_to=reply_target,
        )
    ]


_SLACK_RATINGS: dict[str, Literal["good", "bad"]] = {
    "+1": "good",
    "thumbsup": "good",
    "-1": "bad",
    "thumbsdown": "bad",
}


def slack_reactions(payload: dict[str, Any]) -> list[Reaction]:
    """Polegar posto ou tirado de uma mensagem; as outras reações não dizem nada."""
    event = payload.get("event") or {}
    if payload.get("type") != "event_callback" or event.get("type") not in (
        "reaction_added",
        "reaction_removed",
    ):
        return []
    # o tom de pele vem depois do nome: `+1::skin-tone-3`
    rating = _SLACK_RATINGS.get(str(event.get("reaction") or "").partition("::")[0])
    item = event.get("item") or {}
    user, room, message_ts = event.get("user"), item.get("channel"), item.get("ts")
    if rating is None or item.get("type") != "message" or not user or not room or not message_ts:
        return []
    removed = event["type"] == "reaction_removed"
    return [
        Reaction(
            sender=str(user),
            message_id=str(message_ts),
            rating=None if removed else rating,
            undoes=rating if removed else None,
            room=str(room),
            at=_event_time(event.get("event_ts")),
        )
    ]


def slack_send(creds: dict[str, str], reply_to: dict[str, str], text: str) -> str | None:
    """Envia texto pelo chat.postMessage; devolve o `ts` da mensagem no Slack."""
    try:
        with _http() as client:
            response = client.post(
                f"{SLACK_URL}/chat.postMessage",
                json={**reply_to, "text": _slack_escape(_single_star_bold(text))},
                headers={"Authorization": f"Bearer {creds['bot_token']}"},
            )
    except (httpx.HTTPError, ValueError) as exc:
        raise SendError(f"Slack fora do ar: {exc.__class__.__name__}") from exc
    # o Slack responde 200 com `ok: false` quando recusa: o corpo é que decide
    response_body = response.json() if response.status_code < 500 else {}
    if response.status_code >= 400 or not response_body.get("ok"):
        raise SendError(f"Slack recusou ({response.status_code})")
    return str(response_body.get("ts")) if response_body.get("ts") else None


def send(kind: str, creds: dict[str, str], reply_to: dict[str, str], text: str) -> str | None:
    """Envia pelo provedor do canal; devolve o id da mensagem no provedor."""
    if kind == "whatsapp":
        return whatsapp_send(creds, reply_to, text)
    if kind == "web":
        # gravar a mensagem já é entregar: a página a lê do banco
        return None
    return slack_send(creds, reply_to, text)


def user_id(kind: str, sender: str) -> str:
    return f"{kind}:{sender}"
