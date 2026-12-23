"""Envio contínuo da trilha de auditoria a um destino externo (ADR-0062)."""

import sqlalchemy as sa

from alembic import op

revision = "0092"
down_revision = "0090"
branch_labels = None
depends_on = None

# parciais: o primeiro acha o que ainda não tem número, na ordem em que recebe um; o segundo
# lê a partir do cursor. Trilha antiga nunca enviada não ocupa o segundo
_INDEXES = {
    "ix_audit_event_unnumbered": "INDEX CONCURRENTLY IF NOT EXISTS ix_audit_event_unnumbered "
    "ON audit_event (created_at, id) WHERE seq IS NULL",
    "uq_audit_event_seq": "UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_audit_event_seq "
    "ON audit_event (seq) WHERE seq IS NOT NULL",
}


def _timestamp(name: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _counter(name: str, default: str = "0") -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, sa.BigInteger(), nullable=False, server_default=default)


def upgrade() -> None:
    op.create_table(
        "audit_export",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("webhook_encrypted", sa.Text(), nullable=True),
        sa.Column("webhook_host", sa.String(255), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        _timestamp("start_from"),
        _counter("last_seq"),
        _counter("sent_seq"),
        sa.Column("batch_size", sa.Integer(), nullable=False, server_default="500"),
        sa.Column("lease_token", sa.String(36), nullable=True),
        _timestamp("lease_until"),
        sa.Column("failures", sa.Integer(), nullable=False, server_default="0"),
        _timestamp("next_attempt_at"),
        _timestamp("last_sent_at"),
        sa.Column("last_error", sa.String(255), nullable=True),
        _timestamp("last_error_at"),
        _timestamp("alerted_at"),
        _timestamp("next_alert_at"),
        _counter("lost_events"),
        _timestamp("lost_at"),
    )
    op.add_column("audit_event", sa.Column("seq", sa.BigInteger(), nullable=True))
    with op.get_context().autocommit_block():
        for definition in _INDEXES.values():
            op.execute(f"CREATE {definition}")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        for name in _INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
    op.drop_column("audit_event", "seq")
    op.drop_table("audit_export")
