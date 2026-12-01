from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import HTTPException, Query

MAX_SERIES_DAYS = 366


@dataclass(frozen=True)
class AnalyticsRange:
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def since(self) -> datetime:
        return datetime.combine(self.start, time.min, tzinfo=UTC)

    @property
    def until(self) -> datetime:
        return datetime.combine(self.end + timedelta(days=1), time.min, tzinfo=UTC)

    def previous(self) -> AnalyticsRange:
        if self.start.toordinal() <= self.days:
            raise HTTPException(status_code=422, detail="Período anterior fora do calendário.")
        return AnalyticsRange(
            self.start - timedelta(days=self.days), self.start - timedelta(days=1)
        )


def parse_period(period: str) -> int:
    return max(1, min(int(period[:-1][:6]), MAX_SERIES_DAYS))


def analytics_range(
    period: Annotated[str, Query(pattern=r"^\d+d$")] = "30d",
    start: date | None = None,
    end: date | None = None,
) -> AnalyticsRange:
    today = datetime.now(UTC).date()
    if start is None and end is None:
        return AnalyticsRange(today - timedelta(days=parse_period(period) - 1), today)
    if start is None or end is None:
        raise HTTPException(status_code=422, detail="Informe as duas datas.")
    window = AnalyticsRange(start, end)
    if not 1 <= window.days <= MAX_SERIES_DAYS or end > today:
        raise HTTPException(
            status_code=422,
            detail=f"Informe um intervalo de 1 a {MAX_SERIES_DAYS} dias, até hoje (UTC).",
        )
    return window
