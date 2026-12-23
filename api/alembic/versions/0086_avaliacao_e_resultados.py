"""Avaliação das respostas, conversa inteira, lacunas da base e resultados (ADR-0054)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0086"
down_revision = "0084"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "run_feedback",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("run_id", sa.String(255), nullable=False),
        sa.Column(
            "agent_config_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_config.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rated_by", sa.String(255)),
        sa.Column("own", sa.Boolean(), nullable=False),
        sa.Column("rating", sa.String(8)),
        sa.Column("reason", sa.String(24)),
        sa.Column("comment", sa.Text()),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "uq_run_feedback_run_person", "run_feedback", ["run_id", "rated_by"], unique=True
    )
    op.create_index("ix_run_feedback_config", "run_feedback", ["agent_config_id", "created_at"])
    op.create_index("ix_run_feedback_person", "run_feedback", ["rated_by"])
    op.create_index("ix_run_feedback_created_at", "run_feedback", ["created_at"])
    op.create_table(
        "knowledge_gap",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "base_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("knowledge_base.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "agent_config_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_config.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("group_key", sa.String(64), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("session_id", sa.String(255), nullable=False),
        sa.Column("times", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "last_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "uq_knowledge_gap_group_person",
        "knowledge_gap",
        ["base_id", "group_key", "user_id", "session_id"],
        unique=True,
    )
    op.create_index("ix_knowledge_gap_base_seen", "knowledge_gap", ["base_id", "last_seen_at"])
    op.create_index("ix_knowledge_gap_user", "knowledge_gap", ["user_id"])
    op.create_index("ix_knowledge_gap_last_seen", "knowledge_gap", ["last_seen_at"])
    op.create_table(
        "run_source",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("run_id", sa.String(255), nullable=False),
        sa.Column(
            "agent_config_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_config.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # sem chave estrangeira: o registro fica legível depois de a base ou o documento sair
        sa.Column("base_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("base_name", sa.String(255), nullable=False),
        sa.Column("content_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("content_name", sa.String(255), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "uq_run_source", "run_source", ["run_id", "content_id", "content_hash"], unique=True
    )
    op.create_index("ix_run_source_created_at", "run_source", ["created_at"])
    op.create_index("ix_run_source_config", "run_source", ["agent_config_id", "created_at"])
    op.create_table(
        "channel_activity",
        # id da conversa, sem chave estrangeira: a conversa sai, o número do período fica
        sa.Column("session_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column(
            "config_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("agent_config.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("handed_off", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_index("ix_channel_activity_day", "channel_activity", ["day"])
    # o que ainda dá para saber das conversas antigas: o dia da passagem não foi guardado,
    # então a conversa que teve atendente conta como tal em todos os dias dela
    op.execute("""
        INSERT INTO channel_activity (session_id, day, config_id, channel_id, handed_off)
        SELECT m.conversation_id, (m.created_at AT TIME ZONE 'UTC')::date, ch.config_id, ch.id,
               c.status = 'human' OR EXISTS (
                   SELECT 1 FROM channel_message a
                   WHERE a.conversation_id = c.id AND a.author LIKE 'attendant:%'
               )
        FROM channel_message m
        JOIN channel_conversation c ON c.id = m.conversation_id
        JOIN channel ch ON ch.id = c.channel_id
        WHERE m.direction = 'in'
        GROUP BY 1, 2, 3, 4, 5
    """)
    # tabela grande: fora da transação, para não travar a gravação dos runs
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_agent_run_session_created"
            " ON agent_run (session_id, created_at)"
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_agent_run_session_created")
    op.drop_table("channel_activity")
    op.drop_table("run_source")
    op.drop_table("knowledge_gap")
    op.drop_table("run_feedback")
