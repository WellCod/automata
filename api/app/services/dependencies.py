from functools import cache
from uuid import UUID

from app.models.config import AgentConfig, AgentConfigVersion
from app.repositories.config import ConfigRepository
from app.schemas.config import ConfigKind, ConfigPayload
from app.schemas.dependencies import AgentDependencies, DependencyLink, DependencyVersion
from app.schemas.mcp_server import McpToolImpact
from app.schemas.workflow import step_nodes

_VERSION_ORDER: tuple[DependencyVersion, ...] = ("current", "draft", "canary")


def _version_roles(config: AgentConfig, version_id: UUID) -> list[DependencyVersion]:
    pointers = (config.current_version_id, config.draft_version_id, config.canary_version_id)
    return [
        role
        for role, pointer in zip(_VERSION_ORDER, pointers, strict=True)
        if pointer == version_id
    ]


def _add_link(
    links: dict[UUID, DependencyLink],
    config: AgentConfig,
    version_id: UUID,
    *,
    direct: bool = True,
    via: set[str] | None = None,
    publication_only: bool = False,
) -> None:
    roles = _version_roles(config, version_id)
    if publication_only:
        roles = [role for role in roles if role != "draft"]
    if not roles:
        return
    link = links.setdefault(config.id, DependencyLink(id=config.id, name=config.name, direct=False))
    link.versions = [role for role in _VERSION_ORDER if role in link.versions or role in roles]
    link.direct |= direct
    if via:
        link.via_teams = sorted(set(link.via_teams) | via)


def agent_dependencies(
    repo: ConfigRepository, agent_id: UUID, *, publication_only: bool = False
) -> AgentDependencies:
    teams: dict[UUID, DependencyLink] = {}
    workflows: dict[UUID, DependencyLink] = {}
    active_teams: dict[UUID, str] = {}
    pinned_teams: dict[tuple[UUID, UUID], str] = {}
    # Uma etapa pode fixar uma versão anterior de time, mesmo após o time trocar de membros.
    member = {"agent_id": str(agent_id)}
    # A ausência de version_id no payload antigo também significa seguir a vigente.
    for team, version in repo.dependency_versions(
        ConfigKind.team,
        matching=AgentConfigVersion.payload["team"]["members"].contains([member]),
        include_history=True,
    ):
        if publication_only:
            team_settings = ConfigPayload.model_validate(version.payload).team
            if team_settings is None or not any(
                candidate.agent_id == agent_id and candidate.version_id is None
                for candidate in team_settings.members
            ):
                continue
        _add_link(teams, team, version.id, publication_only=publication_only)
        pinned_teams[team.id, version.id] = team.name
        if team.current_version_id == version.id:
            active_teams[team.id] = team.name

    for workflow, version in repo.dependency_versions(ConfigKind.workflow):
        workflow_settings = ConfigPayload.model_validate(version.payload).workflow
        if workflow_settings is None:
            continue
        direct = False
        via: set[str] = set()
        for step in step_nodes(workflow_settings.steps):
            if step.agent_id == agent_id and (not publication_only or step.version_id is None):
                direct = True
            if step.team_id is not None:
                team_name = (
                    active_teams.get(step.team_id)
                    if step.version_id is None
                    else pinned_teams.get((step.team_id, step.version_id))
                )
                if team_name is not None:
                    via.add(team_name)
        if direct or via:
            _add_link(
                workflows,
                workflow,
                version.id,
                direct=direct,
                via=via,
                publication_only=publication_only,
            )

    return AgentDependencies(teams=list(teams.values()), workflows=list(workflows.values()))


def workflows_using_team(repo: ConfigRepository, team_id: UUID) -> list[DependencyLink]:
    """Workflows com etapa que roda o time, na versão vigente, no rascunho ou no canário."""
    workflows: dict[UUID, DependencyLink] = {}
    for workflow, version in repo.dependency_versions(ConfigKind.workflow):
        settings = ConfigPayload.model_validate(version.payload).workflow
        if settings is not None and any(
            step.team_id == team_id for step in step_nodes(settings.steps)
        ):
            _add_link(workflows, workflow, version.id)
    return list(workflows.values())


def publication_impact(repo: ConfigRepository, config: AgentConfig) -> AgentDependencies:
    if config.kind == ConfigKind.agent:
        return agent_dependencies(repo, config.id, publication_only=True)

    workflows: dict[UUID, DependencyLink] = {}
    if config.kind == ConfigKind.team:
        for workflow, version in repo.dependency_versions(ConfigKind.workflow):
            settings = ConfigPayload.model_validate(version.payload).workflow
            if settings is not None and any(
                step.team_id == config.id and step.version_id is None
                for step in step_nodes(settings.steps)
            ):
                _add_link(workflows, workflow, version.id, publication_only=True)
    return AgentDependencies(teams=[], workflows=list(workflows.values()))


def agents_using_base(repo: ConfigRepository, base_id: UUID) -> list[DependencyLink]:
    agents: dict[UUID, DependencyLink] = {}
    for agent, version in repo.dependency_versions(
        ConfigKind.agent,
        matching=AgentConfigVersion.payload["knowledge"].contains([{"base_id": str(base_id)}]),
    ):
        _add_link(agents, agent, version.id)
    return list(agents.values())


def mcp_tool_impact(
    repo: ConfigRepository, server_id: UUID, tool_name: str | None
) -> list[McpToolImpact]:
    """Versões em uso ou rascunho, incluindo etapas e membros fixados em versões anteriores."""

    def uses_tool(version: AgentConfigVersion) -> bool:
        payload = ConfigPayload.model_validate(version.payload)
        if any(
            binding.server_id == server_id
            and (tool_name is None or tool_name in (binding.tools or []))
            for binding in payload.mcp_servers
        ):
            return True
        refs: list[tuple[UUID | None, UUID | None]] = []
        if payload.team is not None:
            refs.extend((member.agent_id, member.version_id) for member in payload.team.members)
        if payload.workflow is not None:
            refs.extend(
                (step.agent_id or step.team_id, step.version_id)
                for step in step_nodes(payload.workflow.steps)
            )
        for config_id, pinned in refs:
            config = repo.get_config(config_id) if config_id is not None else None
            if config is None or config.kind == ConfigKind.workflow:
                continue
            target_id = pinned or config.current_version_id
            target = repo.get_version(target_id) if target_id else None
            if target is not None and target.config_id == config.id and matches(target.id):
                return True
        return False

    @cache
    def matches(version_id: UUID) -> bool:
        version = repo.get_version(version_id)
        return version is not None and uses_tool(version)

    impact: dict[UUID, McpToolImpact] = {}
    for kind in (ConfigKind.agent, ConfigKind.team, ConfigKind.workflow):
        for config, version in repo.dependency_versions(kind):
            if not matches(version.id):
                continue
            row = impact.setdefault(
                config.id,
                McpToolImpact(id=config.id, name=config.name, kind=kind.value, versions=[]),
            )
            row.versions.append(version.version_number)
    for row in impact.values():
        row.versions.sort()
    return list(impact.values())
