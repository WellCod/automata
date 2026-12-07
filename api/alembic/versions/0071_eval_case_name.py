"""Garante nomes de casos únicos sem diferença de caixa, sem modificar casos antigos."""

import sqlalchemy as sa

from alembic import op

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None


def upgrade() -> None:
    duplicate_count = op.get_bind().scalar(
        sa.text("""
        SELECT count(*) FROM (
            SELECT 1 FROM eval_case GROUP BY agent_config_id, lower(name) HAVING count(*) > 1
        ) AS duplicates
    """)
    )
    if duplicate_count:
        raise RuntimeError(
            f"{duplicate_count} grupos de casos com nomes equivalentes. "
            "Renomeie os casos conflitantes antes de atualizar."
        )
    op.create_index(
        "uq_eval_case_nome_folded",
        "eval_case",
        ["agent_config_id", sa.text("lower(name)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_eval_case_nome_folded", table_name="eval_case")
