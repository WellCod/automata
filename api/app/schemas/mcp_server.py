import re
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl, field_validator

from app.schemas.names import ResourceName

_SLUG = r"^[a-z][a-z0-9_]{1,30}$"
_HEADER = re.compile(r"^[A-Za-z0-9-]{1,64}$")


class McpServerInput(BaseModel):
    name: ResourceName = Field(min_length=1)
    slug: str = Field(pattern=_SLUG, description="Prefixo das tools deste servidor")
    url: HttpUrl
    timeout_seconds: int = Field(default=30, ge=1, le=120)
    # None mantém os headers salvos; {} apaga. Valores nunca voltam na resposta.
    headers: dict[str, str] | None = None

    @field_validator("headers")
    @classmethod
    def header_names_validos(cls, headers: dict[str, str] | None) -> dict[str, str] | None:
        if headers is not None:
            for name in headers:
                if not _HEADER.match(name):
                    raise ValueError(f"nome de header inválido: {name}")
        return headers


class McpToolInfo(BaseModel):
    name: str
    description: str | None = None
    input_schema: dict[str, Any] = Field(default_factory=dict)
    # `readOnlyHint` do servidor. É dica, não contrato: fica fora da revisão do proprietário
    read_only: bool | None = None


class McpToolChange(BaseModel):
    name: str
    approved: McpToolInfo | None
    observed: McpToolInfo
    revision: str


class McpToolApproval(BaseModel):
    name: str
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")


class McpToolReviewRecord(BaseModel):
    id: UUID
    approved_at: datetime
    approved_by: str
    approver_email: str | None
    before: McpToolInfo | None
    after: McpToolInfo


class McpToolReviewApprover(BaseModel):
    id: str
    email: str | None


class McpToolReviewPage(BaseModel):
    items: list[McpToolReviewRecord]
    next_cursor: UUID | None


class McpToolImpact(BaseModel):
    id: UUID
    name: str
    kind: str
    versions: list[int]


class McpServerResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    url: str
    timeout_seconds: int
    header_names: list[str]
    tools: list[McpToolInfo] | None
    tool_changes: list[McpToolChange] = Field(default_factory=list)
    tools_discovered_at: datetime | None
    updated_by: str
    created_at: datetime
    updated_at: datetime
