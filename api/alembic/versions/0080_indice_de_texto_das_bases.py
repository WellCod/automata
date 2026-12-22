"""Índice de texto nas tabelas de trechos das bases que já existem.

As tabelas ficam no schema `ai`, criadas pelo Agno na primeira ingestão; base nova já nasce com
o índice.
"""

import sqlalchemy as sa

from alembic import op

revision = "0080"
down_revision = "0079"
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
    for table in _existing_tables():
        op.execute(
            f'CREATE INDEX IF NOT EXISTS "{table}_content_tsv" ON ai."{table}"'
            " USING gin (to_tsvector('portuguese'::regconfig, content))"
        )


def downgrade() -> None:
    for table in _existing_tables():
        op.execute(f'DROP INDEX IF EXISTS ai."{table}_content_tsv"')
