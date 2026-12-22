"""Ligação de uma base com o Agno: PgVector por base, sem contents_db (ADR-0012)."""

from typing import cast

from agno.vectordb.pgvector import PgVector
from agno.vectordb.search import SearchType

from app.db import get_engine
from app.knowledge.embedders import InputType, MeteredEmbedder, build_embedder
from app.knowledge.hybrid import SEARCH_LANGUAGE, IndexedPgVector
from app.models.knowledge_base import KnowledgeBase

VECTOR_SCHEMA = "ai"


def vector_db_for(
    base: KnowledgeBase, input_type: InputType = "document", *, with_dates: bool = False
) -> IndexedPgVector:
    # híbrida: vetor + full-text em português, que acha termos exatos (siglas, códigos)
    # que o embedding sozinho às vezes perde
    return IndexedPgVector(
        table_name=base.vector_table,
        schema=VECTOR_SCHEMA,
        # o pool da API: com db_url o Agno criava um engine novo a cada busca (Fase 44)
        db_engine=get_engine(),
        embedder=MeteredEmbedder(
            inner=build_embedder(base.embedder, base.embedder_model, base.dimensions, input_type)
        ),
        search_type=SearchType.hybrid,
        content_language=SEARCH_LANGUAGE,
        # a data da linha vai no meta_data do trecho: só quando o reranker de recência pede
        return_updated_at=with_dates,
    )


def metered(vector_db: PgVector) -> MeteredEmbedder:
    return cast(MeteredEmbedder, vector_db.embedder)
