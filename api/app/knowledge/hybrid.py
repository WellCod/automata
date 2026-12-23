"""Busca híbrida que dá nota só aos trechos com chance de entrar no resultado.

O `hybrid_search` do Agno 3.3.0 ordena por uma nota que mistura texto e vetor, sem condição
nenhuma: o Postgres lê a base inteira e refaz o `to_tsvector` de cada trecho em toda busca, e
nenhum índice serve a esse plano. Com 30 mil trechos de 1.200 caracteres, levava de 4 a 10 s.

Aqui duas consultas escolhem os candidatos antes: os mais próximos no vetor e os que têm os
termos da pergunta, achados pelo índice GIN. A nota e a ordem continuam sendo as do Agno. O
resultado é o mesmo da leitura inteira, porque trecho sem os termos tem nota de texto zero e
fica ordenado só pelo vetor. Quando os termos estão em mais de `MAX_TEXT_CANDIDATES` trechos, a
leitura inteira continua: cortar os candidatos ali trocaria o resultado.
"""

import logging
from contextvars import ContextVar
from typing import Any

from agno.exceptions import EmbeddingError
from agno.vectordb.pgvector import PgVector
from sqlalchemy import bindparam, func, literal_column, select, text

logger = logging.getLogger(__name__)

SEARCH_LANGUAGE = "portuguese"
MAX_TEXT_CANDIDATES = 2000
# prefixo próprio para não cobrir um campo que o usuário deu ao documento
CONTENT_HASH_KEY = "_automata_content_hash"

# por contexto, e não no objeto: o modelo pode pedir duas buscas da mesma base ao mesmo tempo, e
# uma não pode usar os candidatos da outra
_candidate_ids: ContextVar[list[str] | None] = ContextVar("candidate_ids", default=None)


def text_index_sql(schema: str, table: str) -> str:
    """Índice do texto; a expressão precisa ser igual à da consulta para o Postgres usá-lo."""
    return (
        f'CREATE INDEX IF NOT EXISTS "{table}_content_tsv" ON "{schema}"."{table}"'
        f" USING gin (to_tsvector('{SEARCH_LANGUAGE}'::regconfig, content))"
    )


class IndexedPgVector(PgVector):
    """PgVector com o índice de texto criado junto com a tabela e a busca restrita a candidatos."""

    def create(self) -> None:
        # só na criação: com a tabela pronta, o CREATE INDEX esperaria as ingestões em curso
        if self.table_exists():
            return
        super().create()
        with self.Session() as session, session.begin():
            session.execute(text(text_index_sql(str(self.schema), self.table_name)))

    def hybrid_search(
        self, query: str, limit: int = 5, filters: Any = None, user_id: str | None = None
    ) -> Any:
        candidates = None
        try:
            candidates = self._find_candidates(query, limit, filters, user_id)
        except EmbeddingError:
            raise
        except Exception as exc:
            # a busca do Agno sozinha é lenta, mas responde
            logger.warning(
                "candidatos da busca falharam; lendo a base inteira",
                extra={"table": self.table_name, "error_type": type(exc).__name__},
            )
        token = _candidate_ids.set(candidates)
        try:
            return super().hybrid_search(query, limit=limit, filters=filters, user_id=user_id)
        finally:
            _candidate_ids.reset(token)

    def _apply_user_scope(self, stmt: Any, user_id: str | None) -> Any:
        """Ponto em que o Agno restringe as linhas antes de dar nota: entram os candidatos."""
        scoped = super()._apply_user_scope(stmt, user_id)
        if "hybrid_score" in scoped.selected_columns:
            # a versão do documento sai na mesma leitura do trecho: consultada depois, uma
            # reindexação no meio trocaria o hash do texto que o modelo leu
            scoped = scoped.add_columns(self.table.c.content_hash)
        candidates = _candidate_ids.get()
        if candidates is None:
            return scoped
        return scoped.where(self.table.c.id.in_(candidates))

    def _with_recency(self, meta_data: Any, result: Any) -> dict[str, Any]:
        """Ponto em que o Agno monta os metadados do trecho: entra a versão do documento."""
        merged = super()._with_recency(meta_data, result)
        content_hash = getattr(result, "content_hash", None)
        if content_hash:
            merged[CONTENT_HASH_KEY] = content_hash
        return merged

    def _find_candidates(
        self, query: str, limit: int, filters: Any, user_id: str | None
    ) -> list[str] | None:
        """Ids que podem estar entre os `limit` melhores; None deixa o Agno ler tudo."""
        if filters is not None and not isinstance(filters, dict):
            return None
        distance = self.table.c.embedding.cosine_distance(self.embedder.get_embedding(query))
        rows = self._apply_user_scope(select(self.table.c.id), user_id)
        if filters:
            rows = rows.where(self.table.c.meta_data.contains(filters))
        # o idioma vai literal, como no índice: por parâmetro o plano poderia não casar
        language: Any = literal_column(f"'{SEARCH_LANGUAGE}'::regconfig")
        has_terms = func.to_tsvector(language, self.table.c.content).op("@@")(
            func.websearch_to_tsquery(language, bindparam("terms", value=query))
        )
        with self.Session() as session, session.begin():
            # com termo comum o planejador preferia ler a tabela, refazendo o to_tsvector dela toda
            session.execute(text("SET LOCAL enable_seqscan = off"))
            text_ids = session.scalars(rows.where(has_terms).limit(MAX_TEXT_CANDIDATES + 1)).all()
            if len(text_ids) > MAX_TEXT_CANDIDATES:
                return None
            session.execute(text("SET LOCAL enable_seqscan = on"))
            nearest_ids = session.scalars(rows.order_by(distance).limit(limit)).all()
        return list({*nearest_ids, *text_ids})
