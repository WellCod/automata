"""Quem é a pessoa do WhatsApp quando o telefone não vem no webhook (ADR-0070).

A Meta manda sempre o id da pessoa naquela empresa (BSUID) e só às vezes o telefone: quem
tem nome de usuário pode escondê-lo. A primeira identidade vista vira a chave da pessoa
(`person`), e as outras levam a ela, para conversa, memória e dados do titular não se
partirem quando o telefone some ou aparece.
"""

import re
from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.channels.providers import Inbound
from app.models.channel import ChannelConversation, WhatsAppIdentity

PREFIX = "whatsapp:"
# país, ponto e até 128 letras e números; `ENT` é o id comum às empresas de um grupo
BSUID = re.compile(r"[A-Z]{2}\.(?:ENT\.)?[A-Za-z0-9]{1,128}")


def person_of(session: Session, phone: str | None, bsuid: str | None) -> str | None:
    """Chave da pessoa: a já guardada para o id ou o telefone, ou a que acabou de chegar."""
    for column, value in ((WhatsAppIdentity.bsuid, bsuid), (WhatsAppIdentity.phone, phone)):
        if value is None:
            continue
        known = session.scalar(
            select(WhatsAppIdentity.person)
            .where(column == value)
            .order_by(WhatsAppIdentity.last_seen_at.desc())
            .limit(1)
        )
        if known is not None:
            return known
    return phone or bsuid


def resolved(session: Session, inbound: Inbound) -> Inbound:
    """A mensagem com a conversa e o remetente da pessoa, seja qual for o id que veio nela."""
    person = person_of(session, inbound.phone, inbound.bsuid)
    if person is None:
        return inbound
    return replace(inbound, sender=person, conversation_key=person)


def remember(session: Session, inbound: Inbound) -> None:
    """Guarda a ligação entre o id e o telefone, na transação que grava a mensagem.

    Tem de vir depois da conferência de exclusão: gravada antes, a ligação voltaria a
    existir para quem acabou de pedir para ser apagado.
    """
    if inbound.bsuid is None:
        return
    row = insert(WhatsAppIdentity).values(
        bsuid=inbound.bsuid,
        phone=inbound.phone,
        person=inbound.sender,
        last_seen_at=datetime.now(UTC),
    )
    session.execute(
        row.on_conflict_do_update(
            index_elements=["bsuid"],
            set_={
                # mensagem sem telefone não apaga o que já se sabe
                "phone": func.coalesce(row.excluded.phone, WhatsAppIdentity.phone),
                "last_seen_at": row.excluded.last_seen_at,
            },
        )
    )


def _of(user_id: str) -> Any:
    """Linhas em que o id do titular aparece, em qualquer das três formas."""
    value = user_id.removeprefix(PREFIX)
    return or_(
        WhatsAppIdentity.bsuid == value,
        WhatsAppIdentity.phone == value,
        WhatsAppIdentity.person == value,
    )


def with_linked(session: Session, user_ids: Iterable[str]) -> list[str]:
    """Os ids do pedido mais as outras identidades da mesma pessoa no WhatsApp.

    Repete até não achar mais nada: o telefone leva a um id, que pode levar a outra chave.
    """
    found = list(dict.fromkeys(user_ids))
    for user_id in found:
        if not user_id.startswith(PREFIX):
            continue
        for row in session.scalars(select(WhatsAppIdentity).where(_of(user_id))):
            for value in (row.person, row.phone, row.bsuid):
                linked = f"{PREFIX}{value}"
                # a lista cresce durante o laço, e o que entra também é percorrido
                if value and linked not in found:
                    found.append(linked)
    return found


def export(session: Session, user_id: str) -> list[dict[str, Any]]:
    """Ligações do titular, para o arquivo de exportação."""
    if not user_id.startswith(PREFIX):
        return []
    return [
        {
            "bsuid": row.bsuid,
            "phone": row.phone,
            "last_seen_at": row.last_seen_at.isoformat(),
        }
        for row in session.scalars(select(WhatsAppIdentity).where(_of(user_id)))
    ]


def erase(session: Session, user_id: str) -> None:
    """Apaga as ligações do titular; o pedido já leva todas as identidades que elas citam."""
    if user_id.startswith(PREFIX):
        session.execute(delete(WhatsAppIdentity).where(_of(user_id)))


def expire(session: Session, cutoff: datetime) -> None:
    """Apaga a ligação parada há mais que o prazo e sem conversa que ainda dependa dela."""
    has_conversation = (
        select(ChannelConversation.id)
        .where(ChannelConversation.user_id == func.concat(PREFIX, WhatsAppIdentity.person))
        .exists()
    )
    session.execute(
        delete(WhatsAppIdentity)
        .where(WhatsAppIdentity.last_seen_at < cutoff, ~has_conversation)
        .execution_options(synchronize_session=False)
    )
