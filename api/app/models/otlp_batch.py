from datetime import datetime

from sqlalchemy import DateTime, Index, LargeBinary, String, func, text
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
    )

    destination: Mapped[str] = mapped_column(String(64), primary_key=True)
    batch_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[bytes | None] = mapped_column(LargeBinary)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
