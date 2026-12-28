"""Ids de um titular num pedido: conferência do formato e busca pelo hash (ADR-0067)."""

import re
from collections.abc import Iterable
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, String, cast, func, select
from sqlalchemy.orm import Session

from app.channels.identity import BSUID
from app.db import one_of

# painel, WhatsApp, Slack e integração, com folga; o pedido apaga um id de cada vez
MAX_SUBJECT_IDS = 10
MAX_ID_LENGTH = 255

_WHATSAPP = re.compile(r"[0-9]{8,15}")
_SLACK = re.compile(r"[A-Za-z0-9]{2,64}")
# o mesmo formato que `app.widget.visitors` aceita na assinatura
_SITE_PERSON = re.compile(r"[A-Za-z0-9_.@+-]{1,128}")


class InvalidSubjectIds(ValueError):
    """Lista recusada; a mensagem diz qual id e por quê."""


def _problem(user_id: str) -> str | None:
    """O que há de errado com o id, ou None. Id sem prefixo conhecido é livre, como no run."""
    if not user_id:
        return "está vazio"
    if len(user_id) > MAX_ID_LENGTH:
        return f"passa de {MAX_ID_LENGTH} caracteres"
    if not user_id.isprintable():
        return "tem caractere inválido"
    prefix, separator, value = user_id.partition(":")
    if not separator:
        return None
    if prefix == "whatsapp" and not (_WHATSAPP.fullmatch(value) or BSUID.fullmatch(value)):
        return (
            "use whatsapp: e o número só com dígitos, com código do país, ou o id que a página "
            "Conversas mostra"
        )
    if prefix == "slack" and not _SLACK.fullmatch(value):
        return "use slack: e o id do usuário no Slack"
    if prefix == "share" and not _is_visitor(value):
        return "use o código share:… que a página do link de teste mostra"
    if prefix == "web" and not _is_site_person(value):
        return "use o código web:… que o chat do site mostra"
    if prefix == "integration":
        return _integration_problem(value)
    return None


def _is_visitor(value: str) -> bool:
    """Se o texto é `<link>:<visitante>`, os dois UUIDs do código do link de teste."""
    link_id, _, visitor_id = value.partition(":")
    try:
        UUID(link_id)
        UUID(visitor_id)
    except ValueError:
        return False
    return True


def _is_site_person(value: str) -> bool:
    """Se o texto é `<canal>:v:<visitante>` ou `<canal>:u:<id do site>`."""
    channel_id, _, rest = value.partition(":")
    kind, _, person = rest.partition(":")
    try:
        UUID(channel_id)
        if kind == "v":
            UUID(person)
    except ValueError:
        return False
    return kind == "v" or (kind == "u" and _SITE_PERSON.fullmatch(person) is not None)


def _integration_problem(value: str) -> str | None:
    from app.integration_sessions import end_user_id

    integration_id, separator, end_user = value.partition(":")
    try:
        UUID(integration_id)
        if separator:
            end_user_id.validate_python(end_user)
    except ValueError:
        return "use integration:<id da integração> ou integration:<id>:<usuário final>"
    return None


def clean_subject_ids(user_ids: list[str]) -> list[str]:
    """Ids sem espaço nas pontas nem repetição, na ordem dada; recusa a lista se um não serve."""
    if not user_ids:
        raise InvalidSubjectIds("Informe pelo menos um id do titular")
    if len(user_ids) > MAX_SUBJECT_IDS:
        raise InvalidSubjectIds(f"Um pedido aceita até {MAX_SUBJECT_IDS} ids")
    cleaned = [user_id.strip() for user_id in user_ids]
    problems = [
        f"id {position} ({user_id[:80]!r}) {problem}" if user_id else f"id {position} {problem}"
        for position, user_id in enumerate(cleaned, start=1)
        if (problem := _problem(user_id))
    ]
    if problems:
        raise InvalidSubjectIds("Id inválido: " + "; ".join(problems))
    return list(dict.fromkeys(cleaned))


def _id_columns(session: Session) -> Iterable[ColumnElement[Any]]:
    """Colunas onde o id do titular aparece em claro enquanto há dado dele."""
    from app.data_subjects import AGNO_BY_USER, agno_table
    from app.models.caller_budget import CallerBudget
    from app.models.channel import ChannelConversation, ChannelMessage, WhatsAppIdentity
    from app.models.feedback import RunFeedback
    from app.models.knowledge_usage import KnowledgeGap
    from app.models.run import AgentRun
    from app.models.share import ShareVisitor
    from app.models.usage import UsageEvent
    from app.models.user import User
    from app.models.widget import WidgetVisitor

    yield cast(User.id, String)
    for key in AGNO_BY_USER:
        table = agno_table(session.connection(), key)
        if table is not None and "user_id" in table.c:
            yield table.c.user_id
    yield ChannelConversation.user_id.expression
    yield ChannelMessage.meta["sender"].astext
    # a exclusão que falhou no meio pode deixar só a ligação entre telefone e id
    yield func.concat("whatsapp:", WhatsAppIdentity.phone, type_=String)
    yield func.concat("whatsapp:", WhatsAppIdentity.bsuid, type_=String)
    # quem abriu o link de teste e não escreveu só existe aqui
    yield func.concat("share:", ShareVisitor.link_id, ":", ShareVisitor.id, type_=String)
    # o mesmo de quem abriu o chat do site e não escreveu
    yield WidgetVisitor.user_id.expression
    yield AgentRun.user_id.expression
    yield RunFeedback.rated_by.expression
    yield KnowledgeGap.user_id.expression
    yield CallerBudget.subject.expression
    yield UsageEvent.user_id.expression


def find_subject_ids(
    session: Session, digests: Iterable[str], known: Iterable[str] = ()
) -> dict[str, str]:
    """Id em claro de cada hash, tirado de `known` ou do próprio dado que ainda existe.

    O pedido não guarda o id. Quando a exclusão falhou, o dado que ela deixou traz o id, e o
    sha256 inteiro igual garante que é a mesma pessoa. Hash sem nada achado fica de fora.
    """
    from app.data_subjects import subject_hash

    missing = set(digests)
    found: dict[str, str] = {}

    def keep(user_ids: Iterable[str]) -> None:
        for user_id in user_ids:
            digest = subject_hash(user_id)
            if digest in missing:
                missing.discard(digest)
                found[digest] = user_id

    keep(known)
    for column in _id_columns(session):
        if not missing:
            break
        digest_of = func.encode(func.sha256(func.convert_to(column, "UTF8")), "hex", type_=String)
        rows = session.scalars(select(column).where(one_of(digest_of, sorted(missing))).distinct())
        keep([str(user_id) for user_id in rows])
    return found
