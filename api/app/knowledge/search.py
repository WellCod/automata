"""Busca numa base, usada pela busca de teste do painel e pela tool do agente (ADR-0012)."""

import logging
from dataclasses import dataclass
from uuid import UUID

from agno.knowledge.document import Document
from agno.knowledge.query_transformer.hyde import HyDE
from agno.vectordb.pgvector import PgVector
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_engine
from app.evals.judge import JudgeUsage, metered
from app.knowledge.gaps import nothing_relevant
from app.knowledge.hybrid import CONTENT_HASH_KEY
from app.knowledge.references import public_reference
from app.knowledge.rerank import (
    CROSS_ENCODER_PRICES,
    candidate_limit,
    cross_encode,
    cross_encoder_id,
    reranker_for,
)
from app.knowledge.runtime import metered as metered_embedder
from app.knowledge.runtime import vector_db_for
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_content import KnowledgeContent
from app.repositories.embedding_usage import record_embedding_usage
from app.schemas.knowledge_base import RetrievalSettings
from app.side_usage import Caller, record_side_cost, record_side_usage

logger = logging.getLogger(__name__)


@dataclass
class Hit:
    content_id: UUID | None
    content_name: str | None
    source: str | None
    text: str
    score: float | None
    # versão do documento quando o trecho foi lido (ADR-0054)
    content_hash: str | None = None


@dataclass
class SearchOutcome:
    hits: list[Hit]
    # texto que foi de fato buscado: a resposta hipotética, com HyDE ligado
    searched: str
    hyde_tokens: int = 0
    # custo das buscas do cross-encoder (ADR-0033); None sem ele ou com falha
    rerank_cost: float | None = None
    # filtro pedido sem nenhum trecho: a busca saiu sem ele (ADR-0033)
    filters_dropped: bool = False
    # nada na base trata da pergunta (ADR-0054); falha da busca não conta
    unanswered: bool = False


def search_base(
    base: KnowledgeBase,
    query: str,
    limit: int,
    *,
    agent_config_id: UUID | None = None,
    filters: dict[str, str] | None = None,
) -> list[Hit]:
    """Trechos da busca, com o consumo atribuído ao agente quando ele é informado."""
    caller = Caller(agent_config_id, "agent") if agent_config_id else None
    return search(base, query, limit, caller=caller, filters=filters).hits


def _unanswered(
    base: KnowledgeBase,
    query: str,
    vector: list[float],
    docs: list[Document],
    vector_db: PgVector,
) -> bool:
    """Se a base não tem o que responder à pergunta.

    O Agno engole a falha do banco e devolve lista vazia: sem trecho nenhum, só é lacuna
    quando a base está mesmo vazia. A dúvida nunca vira lacuna nem erro da busca.
    """
    try:
        if docs:
            chunks = [(doc.content, doc.embedding) for doc in docs]
            return nothing_relevant(query, vector, chunks, base.embedder)
        with Session(get_engine()) as session:
            return session.execute(select(vector_db.table.c.id).limit(1)).first() is None
    except Exception as exc:
        logger.warning("lacuna da base não avaliada", extra={"error_type": type(exc).__name__})
        return False


def _hyde(base: KnowledgeBase, query: str) -> tuple[str, JudgeUsage | None, str | None]:
    """Consulta reescrita, consumo e modelo; sem HyDE ou no modo demo, a pergunta como veio."""
    # app.agents importa a factory, que importa esta busca pela tool
    from app.agents import models_map

    settings = RetrievalSettings.model_validate(base.retrieval or {})
    if not settings.hyde or settings.hyde_model is None or models_map.demo_replay():
        return query, None, None
    model, usage = metered(models_map.resolve_model(settings.hyde_model))
    # se a chamada falha, o Agno devolve a pergunta original: busca pior, não busca nenhuma
    return HyDE(model=model).transform(query), usage, settings.hyde_model


def search(
    base: KnowledgeBase,
    query: str,
    limit: int,
    *,
    caller: Caller | None = None,
    plain: bool = False,
    filters: dict[str, str] | None = None,
) -> SearchOutcome:
    """`plain` ignora a estratégia da base: é o lado "sem" da comparação da busca de teste."""
    searched, usage, hyde_model = (query, None, None) if plain else _hyde(base, query)
    if usage is not None and hyde_model is not None and caller is not None:
        record_side_usage(caller, hyde_model, usage)
    hyde_tokens = usage.total_tokens if usage is not None else 0
    reranker = None if plain else reranker_for(base)
    retrieval = RetrievalSettings.model_validate(base.retrieval or {})
    from app.agents import models_map

    # no modo de demonstração nada sai da instância, como o HyDE
    cross_encoder = None if plain or models_map.demo_replay() else retrieval.cross_encoder
    vector_db = vector_db_for(base, "query", with_dates=reranker is not None)
    if not vector_db.table_exists():
        # base sem documento nenhum
        return SearchOutcome([], searched, hyde_tokens, unanswered=True)
    # o search do PgVector engole falha do embedder e devolve vazio, que o agente
    # leria como "nada sobre isso"; embedar antes faz a falha aparecer (e o
    # MeteredEmbedder devolve o mesmo vetor ao search, sem segunda chamada)
    embedder = metered_embedder(vector_db)
    searched_vector, _ = embedder.get_embedding_and_usage(searched)
    # o reranker só resgata trecho que foi buscado: pede um lote maior e corta depois
    candidate_count = limit if plain else candidate_limit(base, limit)
    docs = vector_db.search(
        searched, limit=candidate_count, filters={"fields": filters} if filters else None
    )
    filters_dropped = False
    if filters and not docs:
        # um filtro errado do modelo não pode virar "não há nada sobre isso"
        docs = vector_db.search(searched, limit=candidate_count)
        filters_dropped = True
    rerank_cost: float | None = None
    if cross_encoder is not None:
        try:
            docs = cross_encode(cross_encoder, query, docs)
            rerank_cost = CROSS_ENCODER_PRICES.get(cross_encoder_id(cross_encoder), 0.0)
            if caller is not None:
                record_side_cost(
                    caller,
                    cross_encoder_id(cross_encoder),
                    rerank_cost,
                    provider=f"rerank_{cross_encoder.provider}",
                )
        except Exception as exc:
            # sem a ordem do provedor, segue com a da busca e a estratégia da base
            logger.warning(
                "cross-encoder falhou; busca sem ele",
                extra={"base_id": str(base.id), "error": str(exc)[:200]},
            )
    if reranker is not None:
        try:
            # ordena contra a pergunta original
            docs = reranker.rerank(query, docs, limit)[:limit]
        except Exception as exc:
            # busca sem reordenar é melhor que busca nenhuma
            logger.warning(
                "reranker falhou; busca sem reordenar",
                extra={"base_id": str(base.id), "error": str(exc)},
            )
            docs = docs[:limit]
    docs = docs[:limit]
    narrowed = bool(filters) and not filters_dropped
    unanswered = not narrowed and _unanswered(base, query, searched_vector, docs, vector_db)
    record_embedding_usage(
        base_id=base.id,
        model=base.embedder_model,
        tokens=embedder.tokens,
        kind="search",
        billing_source=embedder.billing_source,
        agent_config_id=caller.agent_config_id if caller else None,
    )
    # nome do documento numa consulta só, para a citação de cada trecho
    content_ids: set[UUID] = set()
    for doc in docs:
        raw_content_id = (doc.meta_data or {}).get("content_id")
        if raw_content_id:
            content_ids.add(UUID(str(raw_content_id)))
    names: dict[UUID, str] = {}
    if content_ids:
        with Session(get_engine()) as session:
            rows = session.execute(
                select(KnowledgeContent.id, KnowledgeContent.name).where(
                    KnowledgeContent.id.in_(content_ids)
                )
            )
            names = {row.id: public_reference(row.name) for row in rows}
    hits = []
    for doc in docs:
        chunk_meta = doc.meta_data or {}
        content_id = UUID(str(chunk_meta["content_id"])) if chunk_meta.get("content_id") else None
        score = chunk_meta.get("similarity_score")
        source = chunk_meta.get("source")
        hits.append(
            Hit(
                content_id=content_id,
                content_name=names.get(content_id) if content_id else None,
                source=public_reference(source) if isinstance(source, str) else None,
                text=doc.content,
                score=float(score) if score is not None else None,
                content_hash=chunk_meta.get(CONTENT_HASH_KEY),
            )
        )
    return SearchOutcome(hits, searched, hyde_tokens, rerank_cost, filters_dropped, unanswered)
