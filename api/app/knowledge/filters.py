"""Campos dos documentos e filtros escolhidos pelo modelo na busca (ADR-0033).

Os campos ficam no `knowledge_content.fields` e em `meta_data.fields` de cada trecho.
O `PgVector.search` aplica filtro em dict como `meta_data @> filtro`.
"""

import json
import time
from typing import Any
from uuid import UUID

from sqlalchemy import bindparam, func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.db import get_engine
from app.knowledge.runtime import vector_db_for
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_content import KnowledgeContent

# valores listados por campo na descrição da tool
MAX_VALUES = 20
# segundos de validade do cache de valores por base
_TTL = 60.0
_cache: dict[UUID, tuple[float, dict[str, list[str]]]] = {}


def field_values(base_id: UUID) -> dict[str, list[str]]:
    """Campos e todos os valores deles nos documentos prontos da base, com cache curto.

    A lista vem inteira porque é por ela que o filtro pedido é conferido; quem encurta para
    o modelo é o `describe`.
    """
    cached = _cache.get(base_id)
    if cached and time.monotonic() - cached[0] < _TTL:
        return cached[1]
    pairs = func.jsonb_each_text(KnowledgeContent.fields).table_valued("key", "value")
    with Session(get_engine()) as session:
        rows = session.execute(
            select(pairs.c.key, pairs.c.value)
            .select_from(KnowledgeContent)
            .join(pairs, text("true"))
            .where(
                KnowledgeContent.base_id == base_id,
                KnowledgeContent.status == "completed",
                KnowledgeContent.fields.is_not(None),
            )
            .distinct()
            .order_by(pairs.c.key, pairs.c.value)
        ).all()
    values: dict[str, list[str]] = {}
    for key, value in rows:
        values.setdefault(str(key), []).append(str(value))
    _cache[base_id] = (time.monotonic(), values)
    return values


def forget_field_values(base_id: UUID) -> None:
    _cache.pop(base_id, None)


def set_chunk_fields(base: KnowledgeBase, content_id: UUID, fields: dict[str, str]) -> None:
    """Troca os campos nos trechos já indexados, sem embedar de novo."""
    vector_db = vector_db_for(base)
    if not vector_db.table_exists():
        return
    table = vector_db.table
    with Session(get_engine()) as session:
        session.execute(
            table.update()
            .where(table.c.content_id == str(content_id))
            .values(
                meta_data=func.jsonb_set(
                    func.coalesce(table.c.meta_data, text("'{}'::jsonb")),
                    text("'{fields}'"),
                    bindparam("fields", fields, type_=JSONB),
                )
            )
        )
        session.commit()


def clean_filters(
    requested: dict[str, Any] | None, known: dict[str, list[str]]
) -> tuple[dict[str, str], list[str]]:
    """Fica o que existe na base; o resto vira aviso para o modelo."""
    kept: dict[str, str] = {}
    ignored: list[str] = []
    for key, raw in (requested or {}).items():
        value = str(raw).strip()
        if key in known and value in known[key]:
            kept[key] = value
        else:
            ignored.append(f"{key}={value}")
    return kept, ignored


def describe(values: dict[str, list[str]]) -> str:
    """Trecho da descrição da tool que ensina o modelo a usar os filtros da base.

    Cita até `MAX_VALUES` valores por campo, em ordem alfabética, e diz quantos ficaram de
    fora: sem isso o modelo não usaria um valor que a conversa já trouxe.
    """
    if not values:
        return ""
    parts = []
    for field_name, options in values.items():
        listed = ", ".join(
            json.dumps(option, ensure_ascii=False) for option in options[:MAX_VALUES]
        )
        hidden = len(options) - MAX_VALUES
        parts.append(f"{field_name}: {listed}" + (f" e mais {hidden}" if hidden > 0 else ""))
    return (
        " Para restringir a busca, passe `filtros` com campo e valor exatos, só quando a conversa"
        " já disser qual é. Campos e valores: " + "; ".join(parts) + "."
    )
