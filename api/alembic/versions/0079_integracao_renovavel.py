"""Integração estável com credencial renovável (ADR-0052).

O cadastro sai de `integration_token` para `integration`, com o mesmo id: o `sub` dos
tokens já emitidos, a memória, as sessões e o orçamento continuam ligados a ele.
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0079"
down_revision = "0076"
branch_labels = None
depends_on = None

_EMPTY = sa.text("'[]'::jsonb")


def upgrade() -> None:
    op.create_table(
        "integration",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("agent_ids", JSONB, nullable=False, server_default=_EMPTY),
        sa.Column("team_ids", JSONB, nullable=False, server_default=_EMPTY),
        sa.Column("eval_ids", JSONB, nullable=False, server_default=_EMPTY),
        sa.Column("scopes", JSONB, nullable=False, server_default=_EMPTY),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.execute(
        "INSERT INTO integration (id, name, agent_ids, team_ids, eval_ids, scopes, created_by, "
        "revoked_at, created_at) SELECT id, name, agent_ids, team_ids, eval_ids, scopes, "
        "created_by, revoked_at, created_at FROM integration_token"
    )
    op.add_column("integration_token", sa.Column("integration_id", UUID(as_uuid=True)))
    op.execute("UPDATE integration_token SET integration_id = id")
    op.alter_column("integration_token", "integration_id", nullable=False)
    op.create_foreign_key(
        "fk_integration_token_integration",
        "integration_token",
        "integration",
        ["integration_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_integration_token_integration_id", "integration_token", ["integration_id"])
    op.add_column("integration_token", sa.Column("overlap_ends_at", sa.DateTime(timezone=True)))
    op.add_column("integration_token", sa.Column("expiry_notice_days", sa.SmallInteger))
    for column in ("name", "agent_ids", "team_ids", "eval_ids"):
        op.drop_column("integration_token", column)


def downgrade() -> None:
    op.add_column("integration_token", sa.Column("name", sa.String(255)))
    for column in ("agent_ids", "team_ids", "eval_ids"):
        op.add_column(
            "integration_token", sa.Column(column, JSONB, nullable=False, server_default=_EMPTY)
        )
    # O código anterior não conhece a sobreposição nem lê as permissões da integração, só as
    # gravadas no JWT. Revoga a credencial em sobreposição e a que devolveria um acesso já
    # retirado: na volta, é melhor renovar do que aceitar token com permissão a mais.
    op.execute(
        "UPDATE integration_token AS credential SET name = item.name, "
        "agent_ids = item.agent_ids, team_ids = item.team_ids, eval_ids = item.eval_ids, "
        "revoked_at = COALESCE(credential.revoked_at, item.revoked_at, "
        "  CASE WHEN credential.overlap_ends_at IS NOT NULL "
        "         OR NOT item.scopes @> credential.scopes THEN now() END) "
        "FROM integration AS item WHERE item.id = credential.integration_id"
    )
    op.drop_constraint("fk_integration_token_integration", "integration_token", type_="foreignkey")
    # No esquema anterior a identidade é o id do token: a credencial mais nova fica com o id
    # da integração, e as outras ganham id próprio e seguem na lista, revogáveis pelo jti.
    op.execute("UPDATE integration_token SET id = gen_random_uuid()")
    op.execute(
        "UPDATE integration_token SET id = newest.integration_id FROM ("
        "  SELECT DISTINCT ON (integration_id) id AS credential_id, integration_id "
        "  FROM integration_token "
        "  ORDER BY integration_id, (revoked_at IS NOT NULL), created_at DESC"
        ") AS newest WHERE integration_token.id = newest.credential_id"
    )
    op.alter_column("integration_token", "name", nullable=False)
    op.alter_column("integration_token", "agent_ids", server_default=None)
    op.alter_column("integration_token", "team_ids", server_default=None)
    op.drop_index("ix_integration_token_integration_id", table_name="integration_token")
    for column in ("integration_id", "overlap_ends_at", "expiry_notice_days"):
        op.drop_column("integration_token", column)
    op.drop_table("integration")
