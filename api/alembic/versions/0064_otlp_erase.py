"""Indexa os traces dos lotes e impede reenvio após exclusão.

Revision ID: 0064
Revises: 0063
"""

import sqlalchemy as sa
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from sqlalchemy.dialects.postgresql import ARRAY

from alembic import op

revision = "0064"
down_revision = "0063"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("otlp_erased_trace", sa.Column("trace_id", sa.String(32), primary_key=True))
    op.add_column("otlp_batch", sa.Column("trace_ids", ARRAY(sa.String(32))))
    conn = op.get_bind()
    batches = sa.table(
        "otlp_batch",
        sa.column("destination"),
        sa.column("batch_id"),
        sa.column("payload"),
        sa.column("trace_ids", ARRAY(sa.String(32))),
    )
    traces = sa.table("agno_traces", sa.column("trace_id"), schema="ai")
    has_traces = sa.inspect(conn).has_table("agno_traces", schema="ai")
    # Os lotes originais podem conter mais de um trace. Indexa sem mudar o
    # protobuf nem a chave de idempotência de um envio já tentado.
    pending = sa.select(batches).where(batches.c.payload.is_not(None))
    for row in conn.execute(pending.execution_options(yield_per=100)).mappings():
        request = ExportTraceServiceRequest.FromString(row["payload"])
        ids = {
            span.trace_id.hex()
            for resource in request.resource_spans
            for scope in resource.scope_spans
            for span in scope.spans
        }
        existing = (
            set(conn.scalars(sa.select(traces.c.trace_id).where(traces.c.trace_id.in_(ids))))
            if has_traces and ids
            else set()
        )
        # Um lote órfão pode ter sobrevivido a uma exclusão antes da migração.
        values = (
            {"trace_ids": sorted(ids)}
            if ids and ids == existing
            else {
                "trace_ids": [],
                "payload": None,
            }
        )
        conn.execute(
            batches.update()
            .where(
                batches.c.destination == row["destination"], batches.c.batch_id == row["batch_id"]
            )
            .values(**values)
        )
    conn.execute(batches.update().where(batches.c.trace_ids.is_(None)).values(trace_ids=[]))
    op.alter_column("otlp_batch", "trace_ids", nullable=False)
    op.create_index("ix_otlp_batch_trace_ids", "otlp_batch", ["trace_ids"], postgresql_using="gin")


def downgrade() -> None:
    conn = op.get_bind()
    # Impede a entrada de novos lotes entre a conferência e a alteração do schema.
    conn.execute(sa.text("LOCK TABLE otlp_batch IN ACCESS EXCLUSIVE MODE"))
    if conn.scalar(sa.text("SELECT 1 FROM otlp_batch WHERE payload IS NOT NULL LIMIT 1")):
        raise RuntimeError("Há lotes OTLP aguardando envio")
    op.drop_index("ix_otlp_batch_trace_ids", table_name="otlp_batch")
    op.drop_column("otlp_batch", "trace_ids")
    op.drop_table("otlp_erased_trace")
