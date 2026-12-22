"""Índice de texto nas tabelas de trechos das bases que já existem.

As tabelas ficam no schema `ai`, criadas pelo Agno na primeira ingestão; base nova já nasce com
o índice.

Criado com CONCURRENTLY, fora da transação: a montagem lê a base inteira e, sem isso, travaria a
ingestão de todas as bases até a última terminar.
"""

import sqlalchemy as sa

from alembic import op

revision = "0080"
down_revision = "0076"
branch_labels = None
depends_on = None


def _existing_tables() -> list[str]:
    """Bases com tabela: a que nunca recebeu conteúdo ainda não tem."""
    return list(
        op.get_bind().scalars(
            sa.text(
                "SELECT kb.vector_table FROM knowledge_base kb"
                " JOIN pg_tables t ON t.schemaname = 'ai' AND t.tablename = kb.vector_table"
            )
        )
    )


def upgrade() -> None:
    tables = _existing_tables()
    with op.get_context().autocommit_block():
        for table in tables:
            # montagem interrompida deixa um índice inválido com este nome, que o Postgres não usa
            op.execute(f'DROP INDEX CONCURRENTLY IF EXISTS ai."{table}_content_tsv"')
            op.execute(
                f'CREATE INDEX CONCURRENTLY "{table}_content_tsv" ON ai."{table}"'
                " USING gin (to_tsvector('portuguese'::regconfig, content))"
            )


def downgrade() -> None:
    tables = _existing_tables()
    with op.get_context().autocommit_block():
        for table in tables:
            op.execute(f'DROP INDEX CONCURRENTLY IF EXISTS ai."{table}_content_tsv"')
