from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, model_validator

from app.schemas.names import ResourceName

AlertEvent = Literal[
    "budget.warning",
    "budget.exceeded",
    "caller_budget.warning",
    "caller_budget.exceeded",
    "errors.spike",
    # p95 acima do limite escolhido (ADR-0065)
    "latency.high",
    # canal que parou de conseguir enviar (ADR-0051)
    "channel.failing",
    "suite.regressed",
    "suite.failing",
    "suite.recovered",
    # pedidos do titular (ADR-0036)
    "data_subject.failed",
    "data_subject.due",
    # run em background que falhou de vez (ADR-0037)
    "job.failed",
    # custo estimado longe do informado pelo provedor num dia fechado (ADR-0037)
    "cost.divergence",
    "otlp.rejected",
    # aprovação ou conversa de canal esperando uma pessoa (ADR-0049)
    "approval.waiting",
    "conversation.waiting",
    # credencial de integração perto de vencer (ADR-0052)
    "integration.expiring",
    # base e servidor MCP (ADR-0065)
    "knowledge.stale",
    "knowledge.sync_failing",
    "mcp.changed",
    # envio da trilha a um destino externo parou e voltou (ADR-0062)
    "audit_export.failing",
    "audit_export.recovered",
]


class AlertDestinationCreate(BaseModel):
    name: ResourceName = Field(min_length=1)
    kind: Literal["webhook", "email"] = "webhook"
    url: str | None = Field(default=None, min_length=8, max_length=2000)
    # só no tipo e-mail (ADR-0037)
    emails: list[EmailStr] = Field(default_factory=list, max_length=5)
    events: list[AlertEvent] = Field(min_length=1)

    @model_validator(mode="after")
    def destino_do_tipo(self) -> AlertDestinationCreate:
        """Webhook exige a URL; e-mail exige ao menos um endereço."""
        if self.kind == "webhook" and not self.url:
            raise ValueError("o webhook precisa da URL")
        if self.kind == "email" and not self.emails:
            raise ValueError("o destino por e-mail precisa de ao menos um endereço")
        return self


class AlertDestinationUpdate(BaseModel):
    name: ResourceName = Field(min_length=1)
    events: list[AlertEvent] = Field(min_length=1)


class AlertDestinationResponse(BaseModel):
    id: UUID
    name: str
    kind: str = "webhook"
    # só o host sai da API: URL de Slack e Teams carrega token
    host: str
    emails: list[str] = []
    events: list[AlertEvent]
    created_by: str
    last_status: str | None
    last_at: datetime | None
    created_at: datetime


class AlertDestinationIssued(AlertDestinationResponse):
    # mostrado uma vez: confere a assinatura X-Automata-Signature (HMAC-SHA256 do corpo);
    # vazio no tipo e-mail
    secret: str


class AlertChannels(BaseModel):
    webhook: bool = True
    # SMTP_HOST no ambiente da API
    email: bool


class AlertTestResult(BaseModel):
    status: str
    delivered: bool
