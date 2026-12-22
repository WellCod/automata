from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base


class InstanceHeartbeat(Base):
    """Última vez em que cada parte da instância funcionou e falhou (ADR-0053)."""

    __tablename__ = "instance_heartbeat"

    # poller | ingest_worker | retention
    part: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InstanceBudget(Base):
    """Teto mensal de custo da instância inteira (ADR-0053). Uma linha só, com id 1."""

    __tablename__ = "instance_budget"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    monthly_usd: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    hard_stop: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # último período (AAAAMM) em que cada aviso saiu: um de cada por mês
    warned_period: Mapped[str | None] = mapped_column(String(6), nullable=True)
    exceeded_period: Mapped[str | None] = mapped_column(String(6), nullable=True)
    updated_by: Mapped[str] = mapped_column(String(255), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
