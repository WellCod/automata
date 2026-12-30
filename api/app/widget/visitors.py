"""Quem fala pelo chat do site (ADR-0060): prova da origem, identidade assinada e sessão."""

import base64
import binascii
import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.data_subjects import erase_in_progress
from app.models.channel import Channel
from app.models.widget import WidgetVisitor
from app.public_route import PublicRefused, digest, matches, new_secret
from app.schemas.widget import LOCAL_ORIGIN, WebSettings
from app.secrets import SecretsKeyMissing, decrypt_json, encrypt_json
from app.settings import get_settings

KIND = "web"
SESSION_LIFETIME = timedelta(hours=12)
# a página aberta e parada ainda abre a sessão; a origem é conferida de novo nessa hora
TICKET_LIFETIME = timedelta(hours=1)
IDENTITY_LIFETIME_S = 600
# relógio do servidor do site adiantado em relação ao nosso
CLOCK_SKEW_S = 30
IDENTITY_KEY = "identity_key"
_SIGNED_PREFIX = "automata-widget"
_IDENTITY = re.compile(
    r"(?P<signed>v1\.(?P<expires>[0-9]{1,12})\.[A-Za-z0-9_-]{16,64}\.(?P<person>[A-Za-z0-9_-]{1,300}))"
    r"\.(?P<signature>[0-9a-f]{64})"
)
# sem ":", que separa as partes do id do visitante
_PERSON = re.compile(r"[A-Za-z0-9_.@+-]{1,128}")


@dataclass(frozen=True)
class SiteChannel:
    """Canal do site ligado, com as opções dele lidas."""

    channel: Channel
    settings: WebSettings


def not_found() -> PublicRefused:
    """Mesma resposta para canal inexistente, desligado, de outro tipo ou site não liberado."""
    return PublicRefused(404, "unavailable", "Este atendimento não está disponível.")


def ended() -> PublicRefused:
    """Mesma resposta para credencial errada, de outro canal, vencida ou de quem saiu."""
    return PublicRefused(401, "ended", "Esta conversa terminou. Comece uma nova.")


def _identity_refused() -> PublicRefused:
    # sem dizer o que não bateu: a página do site só precisa pedir uma assinatura nova
    return PublicRefused(403, "identity_refused", "Não foi possível confirmar quem você é.")


def live_channel(session: Session, channel_id: UUID) -> SiteChannel:
    channel = session.get(Channel, channel_id)
    if channel is None or channel.kind != KIND or not channel.enabled or not channel.web_settings:
        raise not_found()
    return SiteChannel(channel, WebSettings.model_validate(channel.web_settings))


def origin_allowed(settings: WebSettings, origin: str) -> bool:
    """Se o site está na lista. Endereço local só vale em desenvolvimento, mesmo listado."""
    if LOCAL_ORIGIN.fullmatch(origin) and not get_settings().docs_enabled:
        return False
    return origin in settings.origins


def allowed_origins(settings: WebSettings) -> list[str]:
    return [origin for origin in settings.origins if origin_allowed(settings, origin)]


def issue_ticket(channel_id: UUID, origin: str) -> str:
    """Prova curta de que a página foi aberta por um site liberado deste canal."""
    expires = datetime.now(UTC) + TICKET_LIFETIME
    return encrypt_json(
        {
            "use": "widget-frame",
            "channel": str(channel_id),
            "origin": origin,
            "expires": str(expires.timestamp()),
        }
    )


def check_ticket(site: SiteChannel, ticket: str) -> None:
    """A origem é conferida de novo: site tirado da lista não abre mais sessão."""
    try:
        claims = decrypt_json(ticket)
        valid = (
            claims.get("use") == "widget-frame"
            and claims.get("channel") == str(site.channel.id)
            and float(claims.get("expires", 0)) > datetime.now(UTC).timestamp()
            and origin_allowed(site.settings, claims.get("origin", ""))
        )
    except SecretsKeyMissing, ValueError:
        valid = False
    if not valid:
        raise PublicRefused(403, "reload", "Recarregue a página para conversar.")


def identity_signature(key: str, channel_id: UUID, signed: str) -> str:
    """HMAC-SHA256 do texto assinado pelo site; o canal entra para não servir em outro."""
    message = f"{_SIGNED_PREFIX}.{channel_id}.{signed}"
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()


def person_of(channel: Channel, identity: str) -> str:
    """Id que o servidor do site assinou, com assinatura, canal e validade conferidos."""
    key = decrypt_json(channel.credentials_encrypted).get(IDENTITY_KEY)
    found = _IDENTITY.fullmatch(identity)
    if key is None or found is None:
        raise _identity_refused()
    expected = identity_signature(key, channel.id, found["signed"])
    if not hmac.compare_digest(expected, found["signature"]):
        raise _identity_refused()
    remaining_s = int(found["expires"]) - datetime.now(UTC).timestamp()
    if not 0 < remaining_s <= IDENTITY_LIFETIME_S + CLOCK_SKEW_S:
        raise _identity_refused()
    encoded = found["person"]
    try:
        padded = encoded + "=" * (-len(encoded) % 4)
        person = base64.b64decode(padded, altchars=b"-_", validate=True).decode("ascii")
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise _identity_refused() from exc
    if not _PERSON.fullmatch(person):
        raise _identity_refused()
    return person


def remembers(user_id: str) -> bool:
    """Se a pessoa do canal pode ter memória: no site, só a identificada (`u`).

    O id do WhatsApp e do Slack vem do provedor e é sempre o da mesma pessoa.
    """
    parts = user_id.split(":", 3)
    return parts[0] != KIND or (len(parts) == 4 and parts[2] == "u")


def enter(session: Session, site: SiteChannel, identity: str | None) -> tuple[WidgetVisitor, str]:
    """Abre a sessão. O id anônimo é sorteado aqui: ninguém escolhe o próprio."""
    channel = site.channel
    now = datetime.now(UTC)
    if identity is not None:
        # a chave é lida de novo com a linha presa: a troca espera esta sessão ser gravada e
        # a encerra, ou esta entrada já vê a chave nova. Vem antes de apagar as vencidas,
        # que a troca também alcança, para as duas não se esperarem
        session.refresh(channel, with_for_update={"read": True})
    # nenhuma rotina lê a sessão vencida; a entrada seguinte a leva
    session.execute(delete(WidgetVisitor).where(WidgetVisitor.expires_at < now))
    visitor_id = uuid4()
    if identity is None:
        user_id, proof_hash = f"{KIND}:{channel.id}:v:{visitor_id}", None
    else:
        user_id = f"{KIND}:{channel.id}:u:{person_of(channel, identity)}"
        proof_hash = digest(identity)
        if erase_in_progress(session, user_id):
            raise ended()
    token = new_secret()
    inserted = session.scalar(
        insert(WidgetVisitor)
        .values(
            id=visitor_id,
            channel_id=channel.id,
            user_id=user_id,
            identified=identity is not None,
            token_hash=digest(token),
            proof_hash=proof_hash,
            expires_at=now + SESSION_LIFETIME,
        )
        .on_conflict_do_nothing(
            index_elements=["channel_id", "proof_hash"],
            index_where=WidgetVisitor.proof_hash.is_not(None),
        )
        .returning(WidgetVisitor.id)
    )
    if inserted is None:
        # a mesma assinatura já abriu uma sessão
        raise _identity_refused()
    visitor = session.get_one(WidgetVisitor, visitor_id)
    return visitor, f"{visitor_id}.{token}"


def identify(session: Session, channel_id: UUID, credential: str) -> WidgetVisitor:
    """Visitante da credencial, só se ela for deste canal e ainda valer."""
    raw_id, _, token = credential.partition(".")
    try:
        visitor = session.get(WidgetVisitor, UUID(raw_id))
    except ValueError:
        visitor = None
    is_credential = matches(visitor.token_hash if visitor else None, token)
    now = datetime.now(UTC)
    if (
        visitor is None
        or not is_credential
        or visitor.channel_id != channel_id
        or visitor.ended_at is not None
        or visitor.expires_at <= now
    ):
        raise ended()
    return visitor


def leave(session: Session, channel_id: UUID, credential: str) -> None:
    """Encerra a sessão que o navegador trocou por outra; credencial que não vale não falha."""
    try:
        visitor = identify(session, channel_id, credential)
    except PublicRefused:
        return
    visitor.ended_at = datetime.now(UTC)


def end_identified(session: Session, channel_id: UUID) -> None:
    """Fecha as sessões abertas com a chave de identificação que deixou de valer."""
    session.execute(
        update(WidgetVisitor)
        .where(
            WidgetVisitor.channel_id == channel_id,
            WidgetVisitor.identified,
            WidgetVisitor.ended_at.is_(None),
        )
        .values(ended_at=datetime.now(UTC))
    )


def new_identity_key(channel: Channel) -> str:
    """Troca a chave que o servidor do site usa para assinar; em claro só no retorno."""
    key = new_secret()
    channel.credentials_encrypted = encrypt_json({IDENTITY_KEY: key})
    return key


def is_listening(session: Session, user_id: str) -> bool:
    """Se alguma página ainda pode mostrar a resposta a esta pessoa."""
    active = select(WidgetVisitor.id).where(
        WidgetVisitor.user_id == user_id,
        WidgetVisitor.ended_at.is_(None),
        WidgetVisitor.expires_at > datetime.now(UTC),
    )
    return session.scalar(active.limit(1)) is not None
