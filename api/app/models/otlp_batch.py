from datetime import datetime

from sqlalchemy import DateTime, Index, LargeBinary, String, func, text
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


class OtlpErasedTrace(Base):
    __tablename__ = "otlp_erased_trace"

    trace_id: Mapped[str] = mapped_column(String(32), primary_key=True)
