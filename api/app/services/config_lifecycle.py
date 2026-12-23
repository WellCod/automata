"""Duplicar e arquivar configs (ADR-0055)."""

from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.channel import Channel
from app.models.config import AgentConfig, AgentConfigVersion
from app.models.integration import Integration
from app.repositories.config import ConfigRepository
from app.repositories.run import RunRepository
from app.schemas.config import ConfigKind, ConfigPayload, ConfigPayloadStatus
from app.schemas.dependencies import DependencyLink
from app.services.config import ConfigService, stop_canary
from app.services.dependencies import agent_dependencies, workflows_using_team

COPY_SUFFIX = " (cópia)"
_NAME_LIMIT = 255


def copy_name(name: str) -> str:
    """Nome da cópia, cortado para caber na coluna com o sufixo."""
    return name[: _NAME_LIMIT - len(COPY_SUFFIX)] + COPY_SUFFIX


def duplicate(
    repo: ConfigRepository, service: ConfigService, source: AgentConfig, author: str
) -> tuple[AgentConfig, ConfigPayload | None]:
    """Config novo com o rascunho da origem, ou a vigente dela, como rascunho.

    Versões, orçamento, canais e tokens não vão junto. Quem chama confere se a pessoa pode
    gravar aquele payload antes do commit.
    """
    _, payload = service.get_detail(source.id)
    created = service.create_config(
        copy_name(source.name), source.description, ConfigKind(source.kind)
    )
    if payload is None:
        return created, None
    version = repo.create_version(
        config_id=created.id,
        name=created.name,
        description=created.description,
        payload=payload,
        author=author,
        status=ConfigPayloadStatus.draft,
    )
    repo.set_draft_version(created, version.id)
    return created, payload


def archive_blockers(session: Session, config: AgentConfig) -> list[str]:
    """Quem ainda depende do config, em frases para a tela; vazio quando dá para arquivar."""
    repo = ConfigRepository(session)
    blockers: list[str] = []

    def add(kind: str, links: list[DependencyLink]) -> None:
        blockers.extend(f"{kind} '{link.name}'" for link in links)

    if config.kind == ConfigKind.agent:
        dependencies = agent_dependencies(repo, config.id)
        add("time", dependencies.teams)
        add("workflow", dependencies.workflows)
    elif config.kind == ConfigKind.team:
        add("workflow", workflows_using_team(repo, config.id))

    channels = session.scalars(
        select(Channel.name).where(Channel.config_id == config.id).order_by(Channel.name)
    )
    blockers += [f"canal '{name}'" for name in channels]
    config_id = [str(config.id)]
    # com a credencial vencida a integração ainda pode ser renovada: só a revogada não depende mais
    integrations = session.scalars(
        select(Integration.name)
        .where(
            Integration.revoked_at.is_(None),
            or_(
                Integration.agent_ids.contains(config_id),
                Integration.team_ids.contains(config_id),
                Integration.workflow_ids.contains(config_id),
                Integration.eval_ids.contains(config_id),
            ),
        )
        .order_by(Integration.name)
    )
    blockers += [f"integração '{name}'" for name in integrations]
    # a mesma lista da página Aprovações: run pausado da suíte não aparece lá para ser decidido
    if RunRepository(session).list_paused([config.id]):
        blockers.append("aprovação pendente")
    return blockers


def archive(session: Session, config: AgentConfig, now: datetime | None = None) -> None:
    """Tira o config de circulação. Quem chama já conferiu `archive_blockers`."""
    stop_canary(config)
    config.archived_at = now or datetime.now(UTC)
    session.flush()


def version_to_export(repo: ConfigRepository, config: AgentConfig) -> AgentConfigVersion | None:
    """A vigente; sem publicação, o rascunho."""
    version_id = config.current_version_id or config.draft_version_id
    return repo.get_version(version_id) if version_id is not None else None
