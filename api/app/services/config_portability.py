"""Exporta e importa a configuração entre instâncias (ADR-0055).

Segredo, URL de servidor MCP e conteúdo de base nunca saem. O arquivo leva o slug do que o
config usa, e o destino procura pelo mesmo slug. A importação só grava rascunho.
"""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.mcp.contracts import changed_contract, tool_catalog
from app.models.config import AgentConfig
from app.models.knowledge_base import KnowledgeBase
from app.models.mcp_server import McpServer
from app.repositories.config import ConfigRepository
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.mcp_server import McpServerRepository
from app.schemas.config import ConfigKind, ConfigPayload
from app.schemas.config_portability import (
    MAX_NESTED_CONFIGS,
    ConfigPackage,
    ExportedConfig,
    ImportedConfig,
    ImportResult,
    ResourceReference,
)
from app.schemas.workflow import step_nodes
from app.services.config import ConfigService
from app.services.config_lifecycle import version_to_export

# confere se quem importa pode gravar o payload (dispensa de confirmação é do owner)
WriteCheck = Callable[[AgentConfig, ConfigPayload], None]


class PortabilityError(ValueError):
    """Config que não dá para exportar ou arquivo que não dá para importar."""


def _without_local_links(payload: ConfigPayload) -> ConfigPayload:
    """Tira o que só existe na origem: versões fixadas e pessoas designadas."""
    portable = payload.model_copy(deep=True)
    for member in portable.team.members if portable.team else []:
        member.version_id = None
    for step in step_nodes(portable.workflow.steps) if portable.workflow else []:
        step.version_id = None
    approvers = portable.run.approvers
    if approvers is not None and approvers.user_ids:
        approvers.user_ids = []
        if not approvers.roles:
            # só o owner até escolherem de novo: sem política, quem pediu aprovaria o próprio pedido
            approvers.roles = ["owner"]
    return portable


def _validated(owner: str, payload: dict[str, Any]) -> ConfigPayload:
    try:
        return ConfigPayload.model_validate(payload)
    except ValidationError as exc:
        # regra que olha mais de um campo não tem `loc`: vai a mensagem dela
        problems = ", ".join(
            ".".join(map(str, error["loc"])) or error["msg"] for error in exc.errors()[:5]
        )
        raise PortabilityError(
            f"'{owner}' tem campos que esta versão não aceita: {problems}"
        ) from exc


def _nested_ids(payload: ConfigPayload) -> list[UUID]:
    """Agentes e times citados como membro ou etapa."""
    ids = [member.agent_id for member in payload.team.members] if payload.team else []
    if payload.workflow is not None:
        ids += [
            target_id
            for step in step_nodes(payload.workflow.steps)
            if (target_id := step.agent_id or step.team_id) is not None
        ]
    return ids


def export_config(session: Session, config: AgentConfig) -> ConfigPackage:
    """Monta o arquivo com a versão vigente (ou o rascunho) e tudo o que ela cita."""
    repo = ConfigRepository(session)
    exported: dict[UUID, ExportedConfig] = {}
    server_ids: set[UUID] = set()
    base_ids: set[UUID] = set()
    pending = [config.id]
    while pending:
        config_id = pending.pop()
        if config_id in exported:
            continue
        # a raiz não conta: o teto é dos citados
        if len(exported) > MAX_NESTED_CONFIGS:
            raise PortabilityError(f"o arquivo leva no máximo {MAX_NESTED_CONFIGS} configurações")
        current = repo.get_config(config_id)
        version = version_to_export(repo, current) if current is not None else None
        if current is None or version is None:
            raise PortabilityError("salve um rascunho antes de exportar")
        payload = _without_local_links(ConfigPayload.model_validate(version.payload))
        server_ids |= {binding.server_id for binding in payload.mcp_servers}
        base_ids |= {binding.base_id for binding in payload.knowledge}
        pending += _nested_ids(payload)
        exported[config_id] = ExportedConfig(
            kind=ConfigKind(current.kind),
            name=version.name,
            description=version.description,
            payload=payload.model_dump(mode="json"),
        )
    root = exported.pop(config.id)
    return ConfigPackage(
        **root.model_dump(),
        mcp_servers={
            server.id: ResourceReference(slug=server.slug, name=server.name)
            for server in McpServerRepository(session).get_many(list(server_ids))
        },
        knowledge_bases={
            base.id: ResourceReference(slug=base.slug, name=base.name)
            for base in KnowledgeBaseRepository(session).get_many(list(base_ids))
        },
        configs=exported,
    )


class Importer:
    """Uma importação: cria os citados antes de quem os cita e junta os avisos.

    Grava na sessão recebida e não faz commit: a prévia roda igual e desfaz no fim.
    """

    def __init__(self, session: Session, author: str, check_write: WriteCheck) -> None:
        self._session = session
        self._author = author
        self._check_write = check_write
        self._service = ConfigService(
            ConfigRepository(session),
            McpServerRepository(session),
            KnowledgeBaseRepository(session),
            # o time chega junto com os membros, que ainda são rascunho; publicar confere
            members_may_be_drafts=True,
        )
        self._result = ImportResult(configs=[], warnings=[])
        # id na origem → config aqui
        self._local_ids: dict[UUID, UUID] = {}

    def run(self, package: ConfigPackage) -> ImportResult:
        self._package = package
        self._create(package, open_ids=frozenset())
        return self._result

    def _warn(self, message: str) -> None:
        if message not in self._result.warnings:
            self._result.warnings.append(message)

    def _nested(self, source_id: UUID, open_ids: frozenset[UUID]) -> UUID:
        """Config local que corresponde ao citado: um publicado de mesmo nome, ou um novo."""
        if source_id in self._local_ids:
            return self._local_ids[source_id]
        if source_id in open_ids:
            raise PortabilityError("o arquivo tem uma configuração que cita a si mesma")
        nested = self._package.configs.get(source_id)
        if nested is None:
            raise PortabilityError("o arquivo cita uma configuração que não veio nele")
        same_name = self._session.scalars(
            select(AgentConfig)
            .where(
                AgentConfig.kind == nested.kind.value,
                AgentConfig.name == nested.name,
                AgentConfig.current_version_id.is_not(None),
                AgentConfig.archived_at.is_(None),
                # dois citados de mesmo nome são configs diferentes, e não o mesmo duas vezes
                AgentConfig.id.not_in(list(self._local_ids.values())),
            )
            .limit(2)
        ).all()
        if len(same_name) == 1:
            local_id = same_name[0].id
            self._result.configs.append(
                ImportedConfig(kind=nested.kind, name=nested.name, created=False, id=local_id)
            )
        else:
            if same_name:
                self._warn(f"há mais de um '{nested.name}' aqui: um novo foi criado")
            local_id = self._create(nested, open_ids | {source_id})
        self._local_ids[source_id] = local_id
        return local_id

    def _create(self, exported: ExportedConfig, open_ids: frozenset[UUID]) -> UUID:
        payload = _without_local_links(_validated(exported.name, exported.payload))
        self._link_servers(exported.name, payload)
        self._link_bases(exported.name, payload)
        if payload.run.approvers is not None:
            self._warn(f"'{exported.name}': escolha de novo as pessoas que aprovam ferramentas")
        for member in payload.team.members if payload.team else []:
            member.agent_id = self._nested(member.agent_id, open_ids)
        for step in step_nodes(payload.workflow.steps) if payload.workflow else []:
            if step.agent_id is not None:
                step.agent_id = self._nested(step.agent_id, open_ids)
            elif step.team_id is not None:
                step.team_id = self._nested(step.team_id, open_ids)
        # a troca de ids não passa pelas regras do schema: dois slugs iguais no arquivo gravariam
        # um rascunho que não abre mais
        payload = _validated(exported.name, payload.model_dump(mode="json", exclude_unset=True))

        config = self._service.create_config(exported.name, exported.description, exported.kind)
        self._check_write(config, payload)
        try:
            self._service.save_draft(config.id, payload, self._author)
        except ValueError as exc:
            raise PortabilityError(f"'{exported.name}': {exc}") from exc
        self._result.configs.append(
            ImportedConfig(kind=exported.kind, name=exported.name, created=True, id=config.id)
        )
        return config.id

    def _link_servers(self, owner: str, payload: ConfigPayload) -> None:
        """Troca o id do servidor pelo daqui; o que falta sai do rascunho, com aviso."""
        linked = []
        for binding in payload.mcp_servers:
            reference = self._package.mcp_servers.get(binding.server_id)
            slug = reference.slug if reference else str(binding.server_id)
            server = self._session.scalar(select(McpServer).where(McpServer.slug == slug))
            if server is None:
                self._warn(f"'{owner}': servidor MCP '{slug}' não existe aqui e ficou de fora")
                continue
            usable = _usable_tools(server)
            tools = [tool for tool in binding.tools or [] if tool in usable]
            left_out = sorted(set(binding.tools or []) - usable)
            if left_out:
                self._warn(
                    f"'{owner}': ferramentas de '{slug}' que faltam ou aguardam revisão ficaram "
                    f"de fora: {', '.join(left_out)}"
                )
            binding.server_id = server.id
            binding.tools = tools
            if "require_confirmation" in binding.model_fields_set:
                binding.require_confirmation = [
                    tool for tool in binding.require_confirmation if tool in tools
                ]
            linked.append(binding)
        payload.mcp_servers = linked

    def _link_bases(self, owner: str, payload: ConfigPayload) -> None:
        linked = []
        for binding in payload.knowledge:
            reference = self._package.knowledge_bases.get(binding.base_id)
            slug = reference.slug if reference else str(binding.base_id)
            base = self._session.scalar(select(KnowledgeBase).where(KnowledgeBase.slug == slug))
            if base is None:
                self._warn(f"'{owner}': base '{slug}' não existe aqui e ficou de fora")
                continue
            binding.base_id = base.id
            linked.append(binding)
        payload.knowledge = linked


def _usable_tools(server: McpServer) -> set[str]:
    """Ferramentas aprovadas cujo contrato não mudou desde a aprovação."""
    if server.tools_snapshot is None:
        return set()
    approved = tool_catalog(server.tools_snapshot)
    observed: dict[str, Any] = tool_catalog(
        server.observed_tools if server.observed_tools is not None else server.tools_snapshot
    )
    return {
        name
        for name, contract in observed.items()
        if name in approved and not changed_contract(approved.get(name), contract)
    }
