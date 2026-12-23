"""Suíte sem efeito, comparação de modelos e aceite de ferramentas na agenda (ADR-0064)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0084"
down_revision = "0083"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "eval_case",
        sa.Column(
            "tool_responses",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column("eval_run", sa.Column("comparison_id", postgresql.UUID(as_uuid=True)))
    op.add_column("eval_run", sa.Column("model_id", sa.String(255)))
    op.create_index("ix_eval_run_comparison", "eval_run", ["comparison_id"])
    # agenda existente fica sem aceite: se a suíte executa ferramenta que altera dados,
    # ela para no próximo horário e avisa, até o proprietário aceitar
    op.add_column("eval_schedule", sa.Column("accepted_tools", postgresql.JSONB(none_as_null=True)))
    op.add_column("eval_schedule", sa.Column("accepted_by", sa.String(255)))
    op.add_column("eval_schedule", sa.Column("accepted_at", sa.DateTime(timezone=True)))
    op.add_column("eval_schedule", sa.Column("blocked_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    for column in ("blocked_at", "accepted_at", "accepted_by", "accepted_tools"):
        op.drop_column("eval_schedule", column)
    # sem a coluna, a execução de comparação passaria por suíte do rascunho e abriria a trava
    op.execute("DELETE FROM eval_run WHERE comparison_id IS NOT NULL")
    op.drop_index("ix_eval_run_comparison", table_name="eval_run")
    op.drop_column("eval_run", "model_id")
    op.drop_column("eval_run", "comparison_id")
    op.drop_column("eval_case", "tool_responses")
