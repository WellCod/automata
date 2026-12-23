"""O que cada run tirou das bases: documentos usados e perguntas sem resposta (ADR-0054).

A tool de busca só anota no `KnowledgeLog` do run; quem grava é o tracking, no fim. A lacuna
vai para o banco fora do caminho da resposta, e falha dela vira log.
"""

import hashlib
import logging
import math
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_engine
from app.knowledge.embedders import EMBEDDERS
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_content import KnowledgeContent
from app.models.knowledge_usage import KnowledgeGap, RunSource
from app.models.run import AgentRun

logger = logging.getLogger(__name__)

MAX_QUESTION_CHARS = 300
# por base: passou disso, saem as que não aparecem há mais tempo
MAX_GAPS_PER_BASE = 5_000
# por run: um laço de buscas não vira uma lista de lacunas
MAX_GAPS_PER_RUN = 10

# palavras que não dizem sobre o que é a pergunta
_STOPWORD_LIST = (
    "a ao aos as ate com como da das de dela dele do dos e ela ele eles em entre era essa esse"
    " esta estao estar este eu fazer foi ha isso isto ja la lhe mais mas me mesmo meu minha muito"
    " na nas nao nem no nos nossa nosso num numa o os ou para pela pelo por porque posso pode pra"
    " preciso qual quais quando quanto quanta quantos quantas que quem quero se sem ser seu sao sim"
    " so sobre sua tem tenho ter um uma vai voce voces onde existe saber gostaria informacao"
    " the of and is are to in for what how when where"
)
_STOPWORDS = frozenset(_STOPWORD_LIST.split())


@dataclass(frozen=True)
class UsedSource:
    base_id: UUID
    base_name: str
    content_id: UUID
    content_name: str
    content_hash: str


@dataclass
class KnowledgeLog:
    """Buscas de um run, anotadas pelas tools das bases e gravadas pelo tracking."""

    # dicionário para o mesmo documento contar uma vez, na ordem em que apareceu
    sources: dict[tuple[UUID, str], UsedSource] = field(default_factory=dict)
    gaps: list[tuple[UUID, str]] = field(default_factory=list)

    def used(self, source: UsedSource) -> None:
        self.sources.setdefault((source.content_id, source.content_hash), source)

    def missed(self, base_id: UUID, question: str) -> None:
        if len(self.gaps) < MAX_GAPS_PER_RUN:
            self.gaps.append((base_id, question))

    def drain(self) -> tuple[list[UsedSource], list[tuple[UUID, str]]]:
        """Devolve e esvazia: a etapa de workflow reusa a instância entre voltas."""
        taken = list(self.sources.values()), list(self.gaps)
        self.sources.clear()
        self.gaps.clear()
        return taken


def terms(text: str) -> set[str]:
    """Palavras que dizem o assunto: sem acento, sem palavra vazia e no singular simples.

    Todo número vira `#`: "pedido 123" e "pedido 456" são a mesma dúvida.
    """
    plain = "".join(
        char
        for char in unicodedata.normalize("NFKD", text.lower())
        if not unicodedata.combining(char)
    )
    found: set[str] = set()
    for word in re.findall(r"[a-z]+|\d+", plain):
        if word.isdigit():
            found.add("#")
        elif len(word) > 1 and word not in _STOPWORDS:
            found.add(_singular(word))
    return found


def _singular(word: str) -> str:
    """Plural regular do português: `prazos` e `prazo`, `devolucoes` e `devolucao`."""
    if len(word) <= 3:
        return word
    if word.endswith("oes"):
        return word[:-3] + "ao"
    return word[:-1] if word.endswith("s") else word


def group_key(question: str) -> str | None:
    """Grupo da pergunta; None quando não sobra palavra que diga o assunto."""
    subject = terms(question)
    if not subject - {"#"}:
        return None
    return hashlib.sha256(" ".join(sorted(subject)).encode()).hexdigest()


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=False))
    norms = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / norms if norms else 0.0


def nothing_relevant(
    question: str,
    vector: Sequence[float],
    chunks: Iterable[tuple[str, Any]],
    embedder: str,
) -> bool:
    """Se nenhum dos trechos devolvidos trata da pergunta.

    A busca sempre devolve os mais próximos, mesmo longe do assunto. Vale como lacuna só
    quando os dois sinais concordam: o vetor mais próximo abaixo do piso do embedder e menos
    da metade dos termos da pergunta em cada trecho. É aproximado de propósito para o lado de
    não acusar: pergunta com sinônimo tem vetor próximo, e sigla ou código tem o termo.
    """
    found = list(chunks)
    subject = terms(question) - {"#"}
    if not subject or not found:
        return False
    covered = max(len(subject & terms(text)) for text, _ in found)
    if covered * 2 >= len(subject):
        return False
    floor = next(
        (spec.relevance_floor for name, spec in EMBEDDERS.items() if name == embedder), None
    )
    if floor is None:
        return False
    nearest = max(
        (_cosine(vector, embedding) for _, embedding in found if embedding is not None),
        default=None,
    )
    return nearest is not None and nearest < floor


def save_sources(
    session: Session, run_id: str, config_id: UUID, sources: Sequence[UsedSource]
) -> None:
    """Grava a versão de cada documento usado; repetir o run retomado não duplica."""
    if not sources:
        return
    session.execute(
        insert(RunSource)
        .values(
            [
                {
                    "run_id": run_id,
                    "agent_config_id": config_id,
                    "base_id": source.base_id,
                    "base_name": source.base_name,
                    "content_id": source.content_id,
                    "content_name": source.content_name[:255],
                    "content_hash": source.content_hash,
                }
                for source in sources
            ]
        )
        .on_conflict_do_nothing()
    )


def save_gaps(run_id: str, config_id: UUID, gaps: Sequence[tuple[UUID, str]]) -> None:
    """Grava as perguntas sem resposta do run, fora do caminho da resposta.

    Só enquanto o run ainda é da pessoa: a exclusão do titular que passou antes já trocou o
    id dele, e a que vier depois espera a trava e apaga as linhas.
    """
    # importa o mascaramento só aqui: a suíte importa a factory, que importa este módulo
    from app.evals.suggest import masked
    from app.guardrails.instance import config_patterns
    from app.privacy import redact_text

    try:
        with Session(get_engine()) as session:
            run = session.scalars(
                select(AgentRun)
                .where(AgentRun.run_id == run_id, AgentRun.agent_config_id == config_id)
                .with_for_update(read=True)
            ).first()
            if run is None or _anonymized(run.user_id) or run.eval_run_id is not None:
                return
            custom = config_patterns(session, config_id)
            now = datetime.now(UTC)
            touched: set[UUID] = set()
            for base_id, raw_question in gaps:
                question = masked(redact_text(raw_question[:20_000]), custom)
                question = " ".join(question.split())[:MAX_QUESTION_CHARS]
                key = group_key(question)
                if key is None:
                    continue
                session.execute(
                    insert(KnowledgeGap)
                    .values(
                        base_id=base_id,
                        agent_config_id=config_id,
                        group_key=key,
                        question=question,
                        user_id=run.user_id,
                        session_id=run.session_id or "",
                        times=1,
                        last_seen_at=now,
                    )
                    .on_conflict_do_update(
                        index_elements=["base_id", "group_key", "user_id", "session_id"],
                        set_={
                            "times": KnowledgeGap.times + 1,
                            "question": question,
                            "last_seen_at": now,
                        },
                    )
                )
                touched.add(base_id)
            for base_id in touched:
                excess = (
                    select(KnowledgeGap.id)
                    .where(KnowledgeGap.base_id == base_id)
                    .order_by(KnowledgeGap.last_seen_at.desc(), KnowledgeGap.id)
                    .offset(MAX_GAPS_PER_BASE)
                )
                session.execute(delete(KnowledgeGap).where(KnowledgeGap.id.in_(excess)))
            session.commit()
    except Exception as exc:
        # sem a pergunta no log: ela ainda não passou pela máscara
        logger.warning("lacuna da base não gravada", extra={"error_type": type(exc).__name__})


def _anonymized(user_id: str) -> bool:
    from app.retention import EXPIRED_USER

    return user_id == EXPIRED_USER or user_id.startswith("apagado:")


@dataclass(frozen=True)
class GapGroup:
    group_key: str
    question: str
    times: int
    # num site com um token só, todo visitante tem o mesmo usuário: conta conversa, não pessoa
    conversations: int
    first_seen_at: datetime
    last_seen_at: datetime


def list_gaps(session: Session, base_id: UUID, days: int, limit: int) -> list[GapGroup]:
    """Grupos do período, dos que apareceram em mais conversas aos de menos."""
    since = datetime.now(UTC) - timedelta(days=days)
    # a pergunta mostrada é a mais recente do grupo
    latest = func.array_agg(KnowledgeGap.question.op("ORDER BY")(KnowledgeGap.last_seen_at.desc()))
    # cada linha é uma conversa
    conversations = func.count()
    times = func.sum(KnowledgeGap.times)
    rows = session.execute(
        select(
            KnowledgeGap.group_key,
            latest[1],
            times,
            conversations,
            func.min(KnowledgeGap.created_at),
            func.max(KnowledgeGap.last_seen_at),
        )
        .where(KnowledgeGap.base_id == base_id, KnowledgeGap.last_seen_at >= since)
        .group_by(KnowledgeGap.group_key)
        .order_by(conversations.desc(), times.desc(), func.max(KnowledgeGap.last_seen_at).desc())
        .limit(limit)
    )
    return [GapGroup(row[0], row[1], int(row[2]), row[3], row[4], row[5]) for row in rows]


def dismiss(session: Session, base_id: UUID, key: str) -> int:
    """Tira o grupo da lista; a mesma pergunta sem resposta volta a aparecer."""
    removed = session.execute(
        delete(KnowledgeGap).where(KnowledgeGap.base_id == base_id, KnowledgeGap.group_key == key)
    )
    return int(getattr(removed, "rowcount", 0) or 0)


@dataclass(frozen=True)
class SourceUse:
    """Documento usado numa resposta e como ele está hoje: current, changed ou removed."""

    base_name: str
    content_name: str
    content_hash: str
    state: str


def sources_by_run(session: Session, run_ids: Sequence[str]) -> dict[str, list[SourceUse]]:
    """Documentos que embasaram cada run, com as etapas somadas ao workflow delas."""
    found: dict[str, list[SourceUse]] = {}
    if not run_ids:
        return found
    # a busca acontece na etapa; quem lê a conversa vê o run do workflow
    turn_of: dict[str, str] = {run_id: run_id for run_id in run_ids}
    steps = session.execute(
        select(AgentRun.run_id, AgentRun.parent_run_id).where(AgentRun.parent_run_id.in_(run_ids))
    )
    turn_of.update({step: parent for step, parent in steps if step and parent})
    rows = session.execute(
        select(RunSource, KnowledgeContent.content_hash, KnowledgeContent.id, KnowledgeBase.id)
        .outerjoin(KnowledgeContent, KnowledgeContent.id == RunSource.content_id)
        .outerjoin(KnowledgeBase, KnowledgeBase.id == RunSource.base_id)
        .where(RunSource.run_id.in_(turn_of))
        .order_by(RunSource.created_at, RunSource.content_name)
    )
    seen: set[tuple[str, UUID, str]] = set()
    for source, current_hash, content_id, base_id in rows:
        turn = turn_of[source.run_id]
        identity = (turn, source.content_id, source.content_hash)
        if identity in seen:
            continue
        seen.add(identity)
        if content_id is None or base_id is None:
            state = "removed"
        else:
            state = "current" if current_hash == source.content_hash else "changed"
        found.setdefault(turn, []).append(
            SourceUse(source.base_name, source.content_name, source.content_hash, state)
        )
    return found
