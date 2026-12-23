from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class AlertLimits(BaseModel):
    # vazio desliga o aviso
    error_rate_percent: int | None = Field(ge=1, le=100)
    p95_ms: int | None = Field(ge=100, le=3_600_000)
    # com menos runs que isso na janela, nenhum dos dois avisa
    min_runs: int = Field(ge=1, le=10_000)
    window_minutes: int = Field(ge=5, le=1_440)


class InstanceAlertLimits(AlertLimits):
    # nada gravado: valem os padrões
    is_default: bool
    updated_by: str | None = None
    updated_at: datetime | None = None


class AgentAlertLimits(AlertLimits):
    config_id: UUID
    config_name: str
    config_kind: str
    updated_by: str
    updated_at: datetime


class AlertLimitsResponse(BaseModel):
    instance: InstanceAlertLimits
    agents: list[AgentAlertLimits]
