"""Arquivo de configuração levado de uma instância para outra (ADR-0055)."""

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.config import ConfigKind

FORMAT_VERSION = 1
# times e workflows levam os agentes juntos; o teto segura um arquivo montado à mão
MAX_NESTED_CONFIGS = 50


class ResourceReference(BaseModel):
    """Servidor MCP ou base citados no payload: o destino procura pelo slug."""

    slug: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=255)


class ExportedConfig(BaseModel):
    kind: ConfigKind
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)
    # validado na importação, depois de trocar os ids da origem pelos do destino
    payload: dict[str, Any]


class ConfigPackage(ExportedConfig):
    format_version: Literal[1] = 1
    # id na instância de origem → o que ele é; o id só serve de chave dentro do arquivo
    mcp_servers: dict[UUID, ResourceReference] = Field(default_factory=dict, max_length=100)
    knowledge_bases: dict[UUID, ResourceReference] = Field(default_factory=dict, max_length=100)
    configs: dict[UUID, ExportedConfig] = Field(default_factory=dict, max_length=MAX_NESTED_CONFIGS)


class ImportedConfig(BaseModel):
    kind: ConfigKind
    name: str
    # False quando a instância já tinha um publicado com esse nome, que foi aproveitado
    created: bool
    # vazio na prévia, que não grava nada
    id: UUID | None = None


class ImportResult(BaseModel):
    """O que a importação cria, aproveita e deixa de fora."""

    configs: list[ImportedConfig]
    warnings: list[str]
    # o que impede a importação; na importação de verdade vira 400
    errors: list[str] = Field(default_factory=list)
