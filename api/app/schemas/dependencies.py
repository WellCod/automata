from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

DependencyVersion = Literal["current", "draft", "canary"]


class DependencyLink(BaseModel):
    id: UUID
    name: str
    versions: list[DependencyVersion] = Field(default_factory=list)
    direct: bool = True
    via_teams: list[str] = Field(default_factory=list)


class AgentDependencies(BaseModel):
    teams: list[DependencyLink]
    workflows: list[DependencyLink]
