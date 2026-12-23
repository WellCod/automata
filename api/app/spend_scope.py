"""De quem é o gasto em andamento, além do agente e de quem chama (ADR-0065).

Contexto do run, lido por quem grava consumo: membros, etapas e uso lateral (busca,
classificador) rodam na mesma tarefa ou numa cópia do contexto dela.
"""

import json
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from app.data_subjects import subject_hash

PersonScope = Literal["integration", "channel"]


@dataclass(frozen=True)
class Person:
    """Usuário final de uma integração ou remetente de um canal, sem o id em claro."""

    scope: PersonScope
    scope_id: UUID
    key: str


def person_key(scope: PersonScope, scope_id: UUID | str, person_id: str | None) -> str:
    """Chave determinística da pessoa naquela integração ou canal.

    A mesma pessoa em dois canais tem duas chaves, porque cada canal tem o próprio teto.
    `person_id` vazio é o balde de quem a integração não identificou.
    """
    return subject_hash(json.dumps([scope, str(scope_id), person_id], ensure_ascii=True))


def person_in(scope: PersonScope, scope_id: UUID | str, person_id: str | None) -> Person:
    return Person(scope, UUID(str(scope_id)), person_key(scope, scope_id, person_id))


def person_of_integration(user_id: str | None, end_user: str | None) -> Person | None:
    """Pessoa do run de um token de integração; None para quem não é integração.

    `user_id` é o `sub` que o AgentOS força, e não texto do corpo. Sem `end_user` o gasto cai
    num balde só da integração: se ficasse sem teto, bastaria omitir o campo para escapar.
    """
    if user_id is None or not user_id.startswith("integration:"):
        return None
    try:
        return person_in("integration", UUID(user_id.removeprefix("integration:")), end_user)
    except ValueError:
        return None


current_person: ContextVar[Person | None] = ContextVar("current_person", default=None)
# workflow do run em andamento: o consumo das etapas soma no orçamento dele
current_workflow_config: ContextVar[UUID | None] = ContextVar(
    "current_workflow_config", default=None
)


# link de teste em que o visitante está falando (ADR-0059): marca o run e o consumo como teste
current_share_link: ContextVar[UUID | None] = ContextVar("current_share_link", default=None)


def attribution() -> dict[str, Any]:
    """Colunas do `usage_event` que dizem de quem é o gasto deste contexto."""
    person = current_person.get()
    return {
        "person_key": person.key if person else None,
        "workflow_config_id": current_workflow_config.get(),
        "share_link_id": current_share_link.get(),
        "channel_id": person.scope_id if person and person.scope == "channel" else None,
    }
