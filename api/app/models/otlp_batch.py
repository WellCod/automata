from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Index,
    Integer,
    LargeBinary,
    String,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base


class OtlpBatch(Base):
    __tablename__ = "otlp_batch"
    __table_args__ = (
        Index(
            "ix_otlp_batch_ready",
            "destination",
            "available_at",
            postgresql_where=text("payload IS NOT NULL"),
        ),
        Index("ix_otlp_batch_trace_ids", "trace_ids", postgresql_using="gin"),
    )

    destination: Mapped[str] = mapped_column(String(64), primary_key=True)
    batch_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[bytes | None] = mapped_column(LargeBinary)
    trace_ids: Mapped[list[str]] = mapped_column(ARRAY(String(32)), nullable=False)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    retry_step: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    retry_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    collector_refused: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    discard_reason: Mapped[str | None] = mapped_column(String(32))

    enqueued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OtlpDeliveryStats(Base):
    __tablename__ = "otlp_delivery_stats"

    destination: Mapped[str] = mapped_column(String(64), primary_key=True)
    accepted_spans: Mapped[int] = mapped_column(BigInteger, nullable=False)
    rejected_spans: Mapped[int] = mapped_column(BigInteger, nullable=False)
    partial_batches: Mapped[int] = mapped_column(BigInteger, nullable=False)
    discarded_batches: Mapped[int] = mapped_column(BigInteger, nullable=False)
    last_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_rejection_alert_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OtlpErasedTrace(Base):
    __tablename__ = "otlp_erased_trace"

    trace_id: Mapped[str] = mapped_column(String(32), primary_key=True)
