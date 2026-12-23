from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field


class BudgetInput(BaseModel):
    # vazio = sem orçamento
    monthly_usd: float | None = Field(default=None, gt=0, le=1_000_000)
    alert_percent: int = Field(default=80, ge=1, le=99)
    hard_stop: bool = False


class BudgetResponse(BaseModel):
    models_without_price: list[str]
    monthly_usd: float | None
    alert_percent: int
    hard_stop: bool
    # período corrente, YYYYMM, e gasto estimado nele
    period: str
    spent_usd: float
    percent: float | None
    level: Literal["ok", "warning", "exceeded"] | None


# teto mensal por usuário final ou remetente (ADR-0065); vazio não limita
PersonLimit = Annotated[float | None, Field(ge=0.01, le=1_000_000)]


def person_limit(value: float | None) -> Decimal | None:
    """Teto por pessoa no formato da coluna, em centavos."""
    return Decimal(str(round(value, 2))) if value is not None else None
