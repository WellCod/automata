from uuid import UUID

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.agents.capabilities import get_capabilities, validate_capabilities
from app.agents.output_schema import schema_problems
from app.guardrails.input import moderation_available
from app.knowledge.embedders import demo_replay
from app.mcp.client import McpUnavailable, discover_tools
from app.mcp.contracts import changed_contract, tool_catalog
from app.mcp.egress import EgressDenied
from app.models.config import AgentConfig, AgentConfigVersion
from app.repositories.config import ConfigRepository
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.mcp_server import McpServerRepository
from app.schemas.config import (
    ConfigKind,
    ConfigPayload,
    ConfigPayloadStatus,
    GuardrailSettings,
    RunControls,
)
from app.schemas.workflow import early_refs, step_nodes
from app.secrets import SecretsKeyMissing


def guardrail_errors(guardrails: GuardrailSettings) -> list[str]:
    """Regras de escrita dos guardrails, do agente e do piso da instância (ADR-0034)."""
    # sem a chave, a moderação falharia a cada mensagem em produção
    errors: list[str] = []
    if guardrails.moderation and not (moderation_available() or demo_replay()):
        errors.append("moderação exige OPENAI_API_KEY na API")
    classifier = guardrails.classifier
    screening = guardrails.tool_results
    if screening is not None and screening.classifier and classifier is None:
        errors.append("o exame de tool pelo classificador exige o classificador configurado")
    if screening is not None and not (screening.terms or screening.classifier):
        errors.append("exame de tool sem termos nem classificador não examina nada")
    if classifier is not None:
        try:
            get_capabilities(classifier.model_id)
        except ValueError as exc:
            errors.append(f"modelo do classificador: {exc}")
    if guardrails.output.classifier is not None:
        try:
            get_capabilities(guardrails.output.classifier.model_id)
        except ValueError as exc:
            errors.append(f"modelo do classificador da saída: {exc}")
    return errors


class PlanLimitError(ValueError):
    """Passou do limite do plano (`PLAN_MAX_*`): o router responde 409."""


class DraftConflictError(ValueError):
    """O rascunho mudou depois que o editor o carregou."""


class ConfigService:
    """Ciclo de vida do config: rascunho, publicação, canário e rollback, com validação na escrita.

    Os repositórios de servidores MCP e de bases só são exigidos quando o payload os referencia.
    """

    def __init__(
        self,
        repo: ConfigRepository,
        servers: McpServerRepository | None = None,
        bases: KnowledgeBaseRepository | None = None,
        *,
        members_may_be_drafts: bool = False,
    ) -> None:
        self._repo = repo
        self._servers = servers
        self._bases = bases
        # só a importação: ela traz o time junto com os membros, ainda em rascunho
        self._members_may_be_drafts = members_may_be_drafts

    def create_config(
        self, name: str, description: str, kind: ConfigKind = ConfigKind.agent
    ) -> AgentConfig:
        """Cria o config vazio, respeitando o limite de configs do plano."""
        self.check_plan_limit()
        return self._repo.create_config(name=name, description=description, kind=kind)

    def check_plan_limit(self) -> None:
        """Recusa mais um config em circulação quando o plano já está cheio."""
        from app.settings import get_settings

        limit = get_settings().plan_max_configs
        if limit:
            self._repo.lock_creation()
        if limit and self._repo.count_configs() >= limit:
            # limite do plano contratado (COM-06)
            raise PlanLimitError(f"o plano permite {limit} agentes, times e workflows")

    def save_draft(
        self, config_id: UUID, payload: ConfigPayload, author: str
    ) -> AgentConfigVersion:
        """Grava o payload como versão de rascunho nova e aponta o rascunho para ela."""
        config = self._editable(config_id)
        payload = self._draft_payload(config, payload)
        self._validate(config, payload)
        version = self._repo.create_version(
            config_id=config_id,
            name=config.name,
            description=config.description,
            payload=payload,
            author=author,
            status=ConfigPayloadStatus.draft,
        )
        self._repo.set_draft_version(config, version.id)
        return version

    def publish_canary(self, config_id: UUID, author: str) -> AgentConfigVersion:
        """Publica o rascunho como versão nova sem mover a vigente (ADR-0040)."""
        config = self._editable(config_id)
        if config.draft_version_id is None:
            raise ValueError("Nenhum rascunho para publicar")
        draft = self._repo.get_version(config.draft_version_id)
        if draft is None:
            raise ValueError("Rascunho não encontrado")
        payload = ConfigPayload.model_validate(draft.payload)
        self._validate_mcp_permissions(payload)
        self.check_activation(config, payload)
        version = self._repo.create_version(
            config_id=config_id,
            name=draft.name,
            description=draft.description,
            payload=payload,
            author=author,
            status=ConfigPayloadStatus.published,
        )
        self._repo.set_draft_version(config, None)
        return version

    def publish(self, config_id: UUID, author: str, label: str | None = None) -> AgentConfigVersion:
        """Cria versão publicada a partir do rascunho e move o ponteiro.

        Nunca faz UPDATE em versão existente — cria uma linha nova com
        status=published e move current_version_id para ela.
        """
        config = self._editable(config_id)

        if config.draft_version_id is None:
            raise ValueError("Nenhum rascunho para publicar")

        draft = self._repo.get_version(config.draft_version_id)
        if draft is None:
            raise ValueError("Rascunho não encontrado")

        payload = ConfigPayload.model_validate(draft.payload)
        self._validate_mcp_permissions(payload)
        self.check_activation(config, payload)
        published = self._repo.create_version(
            config_id=config_id,
            name=draft.name,
            description=draft.description,
            payload=payload,
            author=author,
            status=ConfigPayloadStatus.published,
            label=label,
        )

        self._repo.set_current_version(config, published.id)
        self._repo.set_draft_version(config, None)
        stop_canary(config)
        return published

    def rollback(self, config_id: UUID, version_id: UUID) -> AgentConfig:
        """Move current_version_id para uma versão publicada anterior.

        Operação de ponteiro apenas — nenhum dado de versão é alterado.
        """
        config = self._editable(config_id)
        version = self.rollback_target(config_id, version_id)
        self.check_activation(config, ConfigPayload.model_validate(version.payload))
        self._repo.set_current_version(config, version_id)
        stop_canary(config)
        return config

    def rollback_target(self, config_id: UUID, version_id: UUID) -> AgentConfigVersion:
        version = self._repo.get_version(version_id)
        if version is None:
            raise ValueError("Versão não encontrada")
        if version.config_id != config_id:
            raise ValueError("Versão não pertence a este agente")
        if version.status != ConfigPayloadStatus.published:
            raise ValueError("Rollback só é permitido para versão publicada")
        return version

    async def version_mcp_issues(self, payload: ConfigPayload) -> list[str]:
        """Verifica apenas ferramentas que a versão pode usar, com o catálogo ao vivo.

        Em time, inclui as dos membros: o run conecta os servidores deles também.
        """
        issues = await self._live_mcp_issues(payload)
        for name, member in await run_in_threadpool(self._member_payloads, payload):
            issues += [f"membro '{name}': {issue}" for issue in await self._live_mcp_issues(member)]
        return issues

    async def _live_mcp_issues(self, payload: ConfigPayload) -> list[str]:
        """Problemas das ferramentas de um payload só, sem olhar os membros."""
        bindings = [binding for binding in payload.mcp_servers if binding.tools]
        if not bindings:
            return []
        if self._servers is None:
            raise RuntimeError("ConfigService sem McpServerRepository para validar mcp_servers")
        servers = {
            server.id: server
            for server in await run_in_threadpool(
                self._servers.get_many, [binding.server_id for binding in bindings]
            )
        }
        issues = []
        for binding in bindings:
            names = sorted(binding.tools or [])
            server = servers.get(binding.server_id)
            if server is None:
                issues.append(f"Servidor MCP removido. Ferramentas: {', '.join(names)}.")
                continue
            try:
                available = {tool.name: tool for tool in await discover_tools(server)}
            except McpUnavailable, EgressDenied, SecretsKeyMissing:
                issues.append(
                    f"Não foi possível verificar o servidor MCP '{server.slug}'. "
                    f"Ferramentas: {', '.join(names)}."
                )
                continue
            missing = [name for name in names if name not in available]
            if missing:
                issues.append(
                    f"Ferramentas MCP indisponíveis em '{server.slug}': {', '.join(missing)}."
                )
            elif server.tools_snapshot is None:
                issues.append(
                    f"Atualize o catálogo do servidor MCP '{server.slug}' antes de ativar a versão."
                )
            approved = tool_catalog(server.tools_snapshot)
            changed = [
                name
                for name in names
                if name in available and changed_contract(approved.get(name), available[name])
            ]
            if changed:
                issues.append(
                    f"Ferramentas MCP aguardam revisão em '{server.slug}': {', '.join(changed)}."
                )
        return issues

    def get_detail(self, config_id: UUID) -> tuple[AgentConfig, ConfigPayload | None]:
        """Config com o payload que o editor mostra: o rascunho, ou a vigente sem rascunho."""
        config = self._get_or_raise(config_id)
        version_id = config.draft_version_id or config.current_version_id
        if version_id is None:
            return config, None
        version = self._repo.get_version(version_id)
        if version is None:
            return config, None
        return config, ConfigPayload.model_validate(version.payload)

    def update_draft(
        self,
        config_id: UUID,
        name: str,
        description: str,
        payload: ConfigPayload,
        author: str,
    ) -> AgentConfigVersion:
        """Atualiza nome e descrição e grava o payload como rascunho novo."""
        config = self._editable(config_id)
        payload = self._draft_payload(config, payload)
        self._validate(config, payload)
        self._repo.update_config(config, name=name, description=description)
        version = self._repo.create_version(
            config_id=config_id,
            name=config.name,
            description=config.description,
            payload=payload,
            author=author,
            status=ConfigPayloadStatus.draft,
        )
        self._repo.set_draft_version(config, version.id)
        return version

    def check_draft_base(self, config_id: UUID, base_version_id: UUID | None) -> None:
        """Recusa salvar por cima do que outra pessoa salvou depois de `base_version_id`.

        Só conteúdo diferente conta. Publicar e ligar o canário copiam o rascunho para uma
        versão nova, e voltar versão só move o ponteiro: nada disso apagaria uma edição.
        """
        # dois salvamentos ao mesmo tempo: o segundo espera e compara com o que o primeiro gravou
        self._repo.lock_config(config_id)
        config = self._get_or_raise(config_id)
        versions = self._repo.list_versions(config_id)
        if not versions:
            if base_version_id is not None:
                raise ValueError("A versão de base não pertence a este config")
            return
        shown_id = config.draft_version_id or config.current_version_id
        if base_version_id is not None and base_version_id == shown_id:
            return
        by_id = {version.id: version for version in versions}
        if base_version_id is not None:
            base = by_id.get(base_version_id)
            if base is None:
                raise ValueError("A versão de base não pertence a este config")
            latest = max(versions, key=lambda version: version.version_number)
            shown = by_id.get(shown_id) if shown_id is not None else None
            if any(_same_content(base, other) for other in (latest, shown) if other is not None):
                return
        raise DraftConflictError(
            "O rascunho foi salvo por outra pessoa ou em outra aba depois que você o abriu."
            " Recarregue para ver o que mudou antes de salvar."
        )

    def list_versions(self, config_id: UUID) -> list[AgentConfigVersion]:
        self._get_or_raise(config_id)
        return self._repo.list_versions(config_id)

    def list_configs(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        q: str | None = None,
        status: ConfigPayloadStatus | None = None,
        kind: ConfigKind | None = None,
        archived: bool = False,
    ) -> tuple[list[AgentConfig], int]:
        return self._repo.list_configs(
            page=page, page_size=page_size, q=q, status=status, kind=kind, archived=archived
        )

    def _get_or_raise(self, config_id: UUID) -> AgentConfig:
        config = self._repo.get_config(config_id)
        if config is None:
            raise ValueError(f"Config {config_id} não encontrada")
        return config

    def _editable(self, config_id: UUID) -> AgentConfig:
        """Config que aceita versão nova; o arquivado precisa voltar a circular antes."""
        config = self._get_or_raise(config_id)
        if config.archived_at is not None:
            raise ValueError(f"'{config.name}' está arquivado. Desarquive antes de mudar")
        return config

    @staticmethod
    def _draft_payload(config: AgentConfig, payload: ConfigPayload) -> ConfigPayload:
        """Aplica os mesmos padrões para todos os caminhos que gravam rascunhos."""
        first_version = config.current_version_id is None and config.draft_version_id is None
        if first_version and config.kind in (ConfigKind.agent, ConfigKind.team):
            # agente novo não nasce sem defesa (ADR-0045, LLM-01)
            payload = payload.with_safe_defaults()
        # Um vínculo novo precisa de uma decisão explícita para dispensar aprovação.
        bindings = [
            binding.model_copy(update={"require_confirmation": binding.tools})
            if binding.tools and "require_confirmation" not in binding.model_fields_set
            else binding
            for binding in payload.mcp_servers
        ]
        return payload.model_copy(update={"mcp_servers": bindings})

    @staticmethod
    def mcp_confirmation_exemptions(
        payload: ConfigPayload, *, draft_input: bool = False
    ) -> set[tuple[UUID, str]]:
        return {
            (binding.server_id, tool)
            for binding in payload.mcp_servers
            if not draft_input or "require_confirmation" in binding.model_fields_set
            for tool in set(binding.tools or []) - set(binding.require_confirmation)
        }

    def _validate(self, config: AgentConfig, payload: ConfigPayload) -> None:
        """Junta todos os problemas do payload numa mensagem só, para o editor ver de uma vez."""
        errors = self._model_errors(config, payload)
        if payload.model_id is not None:
            errors += validate_capabilities(payload.model_id, payload.capabilities)
        errors += self._mcp_errors(payload)
        errors += self._knowledge_errors(payload)
        errors += self._guardrail_errors(payload)
        errors += self._team_errors(config, payload)
        errors += self._workflow_errors(config, payload)
        if payload.conversation.compaction and config.kind != ConfigKind.agent:
            # o Team do Agno 3.1.8 não aceita compaction (ADR-0019)
            errors.append("só agente compacta a conversa")
        errors += self._fallback_errors(payload)
        errors += self._approver_errors(payload)
        errors += self._compression_errors(payload)
        errors += self._schema_errors(config, payload)
        if config.kind == ConfigKind.workflow and payload.run != RunControls():
            # quem chama modelo e tool são os agentes e times das etapas, cada um com o seu
            errors.append("workflow não tem controle de run próprio")
        if payload.memory.enabled and config.kind == ConfigKind.workflow:
            # a memória é de quem conversa: agente ou líder do time (ADR-0035)
            # as etapas rodam sem memória do usuário (workflow_factory não passa o dono), então
            # mandar ligar nos agentes das etapas prometia o que não acontece
            errors.append("workflow não guarda memória do usuário, nem nas etapas")
        if errors:
            raise ValueError("; ".join(errors))

    @staticmethod
    def _schema_errors(config: AgentConfig, payload: ConfigPayload) -> list[str]:
        """Schema de saída válido e com custo de validação limitado, só em agente e time."""
        if payload.output_schema is None:
            return []
        if config.kind == ConfigKind.workflow:
            return ["workflow não tem saída estruturada própria"]
        errors = schema_problems(payload.output_schema)
        if not payload.capabilities.structured_output:
            # a capability é o que valida o modelo e as reservas contra a matriz
            errors.append("schema de saída exige a capability structured_output ligada")
        return errors

    def _approver_errors(self, payload: ConfigPayload) -> list[str]:
        """Aprovador designado que não existe, está inativo ou não pode decidir (ADR-0050)."""
        policy = payload.run.approvers
        if policy is None or not policy.user_ids:
            return []
        able = self._repo.users_able_to_decide(policy.user_ids)
        return [
            f"aprovador {user_id} não existe, está inativo ou só visualiza"
            for user_id in policy.user_ids
            if user_id not in able
        ]

    @staticmethod
    def _fallback_errors(payload: ConfigPayload) -> list[str]:
        """Reserva da matriz, diferente do principal e com o que o agente liga (ADR-0027)."""
        errors: list[str] = []
        for model_id in payload.run.fallback_models:
            if model_id == payload.model_id:
                errors.append(f"modelo reserva '{model_id}' é o próprio modelo principal")
                continue
            try:
                missing = validate_capabilities(model_id, payload.capabilities)
            except ValueError as exc:
                errors.append(f"modelo reserva: {exc}")
                continue
            errors += [f"modelo reserva: {problem}" for problem in missing]
        return errors

    @staticmethod
    def _compression_errors(payload: ConfigPayload) -> list[str]:
        """Modelos da compressão (ADR-0029) e do resumo (ADR-0035) só da matriz; recebem texto."""
        errors: list[str] = []
        compression = payload.run.compress_tool_results
        if compression is not None and compression.model_id is not None:
            try:
                get_capabilities(compression.model_id)
            except ValueError as exc:
                errors.append(f"modelo da compressão: {exc}")
        summary_model = payload.conversation.summary_model
        if summary_model is not None:
            try:
                get_capabilities(summary_model)
            except ValueError as exc:
                errors.append(f"modelo do resumo da conversa: {exc}")
        return errors

    def _model_errors(self, config: AgentConfig, payload: ConfigPayload) -> list[str]:
        """Agente e time precisam de modelo; workflow não pode ter."""
        if config.kind == ConfigKind.workflow:
            # workflow não chama modelo: quem chama são os agentes e times das etapas
            return ["workflow não tem modelo próprio"] if payload.model_id is not None else []
        return ["modelo obrigatório"] if payload.model_id is None else []

    def _workflow_errors(self, config: AgentConfig, payload: ConfigPayload) -> list[str]:
        """Etapas apontam para agentes e times publicados, sem pausa humana (ADR-0014)."""
        if config.kind != ConfigKind.workflow:
            return ["só workflow tem seção 'workflow'"] if payload.workflow is not None else []
        if payload.workflow is None:
            return ["workflow precisa da seção 'workflow' com ao menos uma etapa"]
        errors = [
            f"etapa '{name}' cita '{ref}', que ainda não rodou nesse ponto do fluxo"
            for name, ref in early_refs(payload.workflow.steps)
        ]
        for step in step_nodes(payload.workflow.steps):
            target_id = step.agent_id or step.team_id
            assert target_id is not None
            expected = ConfigKind.agent if step.agent_id else ConfigKind.team
            target = self._repo.get_config_to_link(target_id)
            if target is None or target.kind != expected:
                kind_label = "agente" if expected == ConfigKind.agent else "time"
                errors.append(f"etapa '{step.name}': {kind_label} {target_id} não existe")
                continue
            if target.archived_at is not None:
                errors.append(f"etapa '{step.name}': '{target.name}' está arquivado")
                continue
            if target.current_version_id is None and self._members_may_be_drafts:
                continue
            if target.current_version_id is None:
                errors.append(f"etapa '{step.name}': '{target.name}' não tem versão publicada")
                continue
            # sem versão fixada, a etapa segue a vigente do agente ou time
            version_id = step.version_id or target.current_version_id
            version = self._repo.get_version(version_id)
            if (
                version is None
                or version.config_id != target.id
                or version.status != ConfigPayloadStatus.published
            ):
                errors.append(
                    f"etapa '{step.name}': versão fixada não é uma versão publicada de "
                    f"'{target.name}'"
                )
                continue
            if self._needs_confirmation(ConfigPayload.model_validate(version.payload)):
                errors.append(
                    f"etapa '{step.name}': '{target.name}' tem tool com confirmação humana, "
                    "que não é suportada em workflow"
                )
        return errors

    def check_activation(self, config: AgentConfig, payload: ConfigPayload) -> None:
        """Confere o que depende de outros configs antes de uma versão entrar no ar.

        Vale para publicar, voltar versão, ligar canário e promover. A conferência da escrita
        não basta: agentes, times e workflows citados mudam depois que o rascunho foi salvo.
        """
        errors = [*self._team_errors(config, payload), *self._workflow_errors(config, payload)]
        # etapa de workflow que segue a vigente passaria a rodar esta versão
        workflows = self._workflows_blocked_by(config.id, payload)
        if workflows:
            errors.append(
                f"'{config.name}' tem tool com confirmação humana, que não roda em workflow, e é"
                f" usado sem versão fixa em: {', '.join(workflows)}. Fixe a versão na etapa ou no"
                " time, ou tire a confirmação"
            )
        if errors:
            raise ValueError("; ".join(errors))

    def _workflows_blocked_by(self, config_id: UUID, payload: ConfigPayload) -> list[str]:
        """Workflows publicados que rodariam uma tool com confirmação se `payload` valesse.

        Olha a etapa que aponta para o config e a que aponta para um time que o tem como
        membro, sempre sem versão fixa.
        """
        if not self._needs_confirmation(payload):
            return []
        names: list[str] = []
        configs, _ = self._repo.list_configs(page_size=1000, kind=ConfigKind.workflow)
        for workflow in configs:
            settings = self._payload_of(None, workflow.current_version_id)
            if settings is None or settings.workflow is None:
                continue
            for step in step_nodes(settings.workflow.steps):
                target_id = step.agent_id or step.team_id
                if target_id == config_id:
                    blocked = step.version_id is None
                else:
                    team = self._payload_of(target_id, step.version_id) if step.team_id else None
                    blocked = team is not None and any(
                        member.agent_id == config_id and member.version_id is None
                        for member in (team.team.members if team.team else [])
                    )
                if blocked:
                    names.append(workflow.name)
                    break
        return names

    def _payload_of(self, config_id: UUID | None, version_id: UUID | None) -> ConfigPayload | None:
        """Payload da versão fixada ou, sem ela, da vigente; None quando não existe."""
        if version_id is None:
            config = self._repo.get_config(config_id) if config_id else None
            version_id = config.current_version_id if config else None
        version = self._repo.get_version(version_id) if version_id else None
        return ConfigPayload.model_validate(version.payload) if version is not None else None

    def _member_payloads(self, payload: ConfigPayload) -> list[tuple[str, ConfigPayload]]:
        """Nome e payload de cada membro, na versão que o time roda."""
        members: list[tuple[str, ConfigPayload]] = []
        for member in payload.team.members if payload.team else []:
            agent = self._repo.get_config(member.agent_id)
            member_payload = self._payload_of(member.agent_id, member.version_id)
            if agent is not None and member_payload is not None:
                members.append((agent.name, member_payload))
        return members

    def _needs_confirmation(self, payload: ConfigPayload) -> bool:
        """Se o agente, ou algum membro do time na versão que roda, tem tool com confirmação."""
        return any(
            binding.require_confirmation
            for runs in [payload, *(member for _, member in self._member_payloads(payload))]
            for binding in runs.mcp_servers
        )

    def confirmation_step(self, payload: ConfigPayload) -> str | None:
        """Nome da primeira etapa do workflow cujo agente ou time tem tool com confirmação."""
        for step in step_nodes(payload.workflow.steps) if payload.workflow else []:
            target = self._payload_of(step.agent_id or step.team_id, step.version_id)
            if target is not None and self._needs_confirmation(target):
                return step.name
        return None

    def _team_errors(self, config: AgentConfig, payload: ConfigPayload) -> list[str]:
        """Membros existem, são agentes publicados e a versão fixada é deles (ADR-0011)."""
        if config.kind != ConfigKind.team:
            return ["só time tem seção 'team'"] if payload.team is not None else []
        if payload.team is None:
            return ["time precisa da seção 'team' com ao menos um membro"]
        errors: list[str] = []
        for member in payload.team.members:
            agent = self._repo.get_config_to_link(member.agent_id)
            if agent is None:
                errors.append(f"membro {member.agent_id} não existe")
                continue
            if agent.kind != ConfigKind.agent:
                errors.append(f"'{agent.name}' é um time; time dentro de time não é suportado")
                continue
            if agent.archived_at is not None:
                errors.append(f"'{agent.name}' está arquivado")
                continue
            if agent.current_version_id is None and not self._members_may_be_drafts:
                errors.append(f"'{agent.name}' não tem versão publicada")
            if member.version_id is not None:
                version = self._repo.get_version(member.version_id)
                if (
                    version is None
                    or version.config_id != agent.id
                    or version.status != ConfigPayloadStatus.published
                ):
                    errors.append(
                        f"versão fixada de '{agent.name}' não é uma versão publicada dele"
                    )
        return errors

    def _guardrail_errors(self, payload: ConfigPayload) -> list[str]:
        return guardrail_errors(payload.guardrails)

    def _knowledge_errors(self, payload: ConfigPayload) -> list[str]:
        """Bases citadas no payload que não existem."""
        if not payload.knowledge:
            return []
        if self._bases is None:
            raise RuntimeError("ConfigService sem KnowledgeBaseRepository para validar knowledge")
        base_ids = [binding.base_id for binding in payload.knowledge]
        found = {base.id for base in self._bases.get_many(base_ids)}
        return [
            f"base de conhecimento {base_id} não existe"
            for base_id in base_ids
            if base_id not in found
        ]

    def _validate_mcp_permissions(self, payload: ConfigPayload) -> None:
        errors = self._mcp_errors(payload)
        for name, member in self._member_payloads(payload):
            errors += [f"membro '{name}': {error}" for error in self._mcp_errors(member)]
        if errors:
            raise ValueError("; ".join(errors))

    def _mcp_errors(self, payload: ConfigPayload) -> list[str]:
        """Servidores MCP inexistentes e tools pedidas que o servidor não tem."""
        if not payload.mcp_servers:
            return []
        if self._servers is None:
            raise RuntimeError("ConfigService sem McpServerRepository para validar mcp_servers")
        server_ids = [binding.server_id for binding in payload.mcp_servers]
        found = {server.id: server for server in self._servers.get_many(server_ids, lock=True)}
        errors: list[str] = []
        for binding in payload.mcp_servers:
            server = found.get(binding.server_id)
            if server is None:
                errors.append(f"servidor MCP {binding.server_id} não existe")
                continue
            if binding.tools is None:
                errors.append(f"selecione explicitamente as ferramentas MCP de '{server.slug}'")
                continue
            if server.tools_snapshot is None:
                if binding.tools:
                    errors.append(
                        f"descubra as ferramentas MCP de '{server.slug}' antes de liberá-las"
                    )
                continue
            observed = (
                server.observed_tools
                if server.observed_tools is not None
                else server.tools_snapshot
            )
            known = tool_catalog(observed)
            approved = tool_catalog(server.tools_snapshot)
            requested = set(binding.tools or []) | set(binding.require_confirmation)
            unknown = requested - known.keys()
            pending = sorted(
                name
                for name in requested & known.keys()
                if changed_contract(approved.get(name), known[name])
            )
            if pending:
                errors.append(f"tools aguardando revisão em '{server.slug}': {pending}")
            if unknown:
                errors.append(f"tools inexistentes em '{server.slug}': {sorted(unknown)}")
        return errors


def _same_content(first: AgentConfigVersion, second: AgentConfigVersion) -> bool:
    """Mesmo nome, descrição e payload, com os padrões do schema atual nos dois lados."""
    if first.id == second.id:
        return True
    return (first.name, first.description) == (second.name, second.description) and (
        ConfigPayload.model_validate(first.payload) == ConfigPayload.model_validate(second.payload)
    )


def confirmation_in_steps(session: Session, version: AgentConfigVersion) -> str | None:
    """Por que esta versão de workflow não pode ir para fora (ADR-0057); None quando pode."""
    step_name = ConfigService(ConfigRepository(session)).confirmation_step(
        ConfigPayload.model_validate(version.payload)
    )
    if step_name is None:
        return None
    return f"a etapa '{step_name}' tem ferramenta com confirmação humana, que ninguém aprovaria"


def stop_canary(config: AgentConfig) -> None:
    """Publicar ou voltar desliga o canário: não sobra versão velha recebendo tráfego."""
    config.canary_version_id = None
    config.canary_percent = None
    config.canary_started_at = None
