import enum
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, PrivateAttr, field_validator, model_validator

from app.guardrails.pii import PII_TYPES, CustomPattern, PiiType
from app.schemas.names import ResourceName
from app.schemas.workflow import WorkflowSettings


class ConfigPayloadStatus(enum.StrEnum):
    draft = "draft"
    published = "published"


class ConfigKind(enum.StrEnum):
    agent = "agent"
    team = "team"
    workflow = "workflow"


class InstructionSections(BaseModel):
    persona: str = ""
    situation: str = ""
    tone: str = ""
    objective: str = ""
    guardrails: str = ""


class CapabilityFlags(BaseModel):
    extended_thinking: bool = False
    structured_output: bool = False
    vision: bool = False


class McpServerBinding(BaseModel):
    """Servidor MCP que o agente usa e quais tools dele (ADR-0010)."""

    server_id: UUID
    # None identifica vínculos antigos sem seleção; o runtime não libera ferramentas.
    tools: list[str] | None = None
    # Tools que pausam o run até alguém confirmar no painel
    require_confirmation: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def confirmacao_dentro_das_liberadas(self) -> McpServerBinding:
        """Com seleção explícita, só ferramentas selecionadas podem exigir confirmação."""
        if self.tools is not None:
            not_allowed = set(self.require_confirmation) - set(self.tools)
            if not_allowed:
                raise ValueError(f"tools com confirmação não liberadas: {sorted(not_allowed)}")
        return self


class KnowledgeBinding(BaseModel):
    """Base de conhecimento que o agente consulta (ADR-0012). A base em si não é versionada."""

    base_id: UUID
    max_results: int = Field(default=5, ge=1, le=20)


class CustomPiiPattern(BaseModel):
    """Dado pessoal da empresa (matrícula, contrato, protocolo) pelo formato (ADR-0032).

    Sem regex livre: prefixo literal e a faixa de dígitos, montados em regex pelo código.
    """

    # vira "[<rótulo> removido]"
    label: str = Field(min_length=1, max_length=30, pattern=r"^[\w ]+$")
    # sem prefixo, qualquer número com essa quantidade de dígitos é mascarado
    prefix: str = Field(default="", max_length=10, pattern=r"^[A-Za-z0-9-]*$")
    min_digits: int = Field(ge=4, le=20)
    max_digits: int = Field(ge=4, le=20)

    @field_validator("label")
    @classmethod
    def rotulo_sem_espaco_nas_pontas(cls, label: str) -> str:
        # o pattern aceita só espaços; o rótulo vazio não diria o que foi removido
        if not label.strip():
            raise ValueError("o rótulo precisa de texto")
        return label.strip()

    @model_validator(mode="after")
    def faixa_valida(self) -> CustomPiiPattern:
        if self.min_digits > self.max_digits:
            raise ValueError("o mínimo de dígitos passa do máximo")
        return self

    def compiled(self) -> CustomPattern:
        """Padrão no formato que a máscara de dados pessoais usa."""
        return CustomPattern(self.label, self.prefix, self.min_digits, self.max_digits)


class PiiRule(BaseModel):
    # off: não olha; mask: troca o dado por um marcador e segue; block: mascara e bloqueia
    mode: Literal["off", "mask", "block"] = "off"
    types: list[PiiType] = Field(default_factory=lambda: list(PII_TYPES))
    # valem na entrada, na memória do usuário e no guardrail de saída
    custom: list[CustomPiiPattern] = Field(default_factory=list, max_length=10)

    @field_validator("custom")
    @classmethod
    def rotulos_unicos(cls, patterns: list[CustomPiiPattern]) -> list[CustomPiiPattern]:
        # sem diferença de caixa: "Matrícula" e "matrícula" dariam o mesmo marcador
        labels = [pattern.label.lower() for pattern in patterns]
        if len(labels) != len(set(labels)):
            raise ValueError("rótulo repetido nos padrões próprios")
        return patterns

    def custom_patterns(self) -> tuple[CustomPattern, ...]:
        return tuple(pattern.compiled() for pattern in self.custom)


class OutputRule(BaseModel):
    """Validação da resposta antes de o HTTP publicar o texto final."""

    pii: bool = False
    pii_types: list[PiiType] = Field(default_factory=lambda: list(PII_TYPES))
    blocked_terms: list[str] = Field(default_factory=list, max_length=50)
    # depois dos termos e dos dados pessoais (ADR-0034)
    classifier: OutputClassifierRule | None = None

    @field_validator("blocked_terms")
    @classmethod
    def termos_validos(cls, terms: list[str]) -> list[str]:
        """Descarta termo em branco; cada um entre 3 e 100 caracteres."""
        cleaned = [term.strip() for term in terms if term.strip()]
        if any(len(term) < 3 or len(term) > 100 for term in cleaned):
            raise ValueError("cada termo precisa ter de 3 a 100 caracteres")
        return cleaned


DEFAULT_BLOCKED_MESSAGE = "Não posso ajudar com essa mensagem por aqui."


ClassifierCheck = Literal["injection", "toxicity", "off_topic"]


class ClassifierRule(BaseModel):
    """Classificador por modelo na entrada (ADR-0030): uma chamada por mensagem."""

    model_id: str = Field(min_length=1, max_length=64)
    checks: list[ClassifierCheck] = Field(min_length=1, max_length=3)
    # o que o agente atende, em texto; obrigatório com off_topic
    scope: str = Field(default="", max_length=500)
    # classificador fora do ar ou sem resposta em 10 s: deixa passar ou bloqueia
    on_failure: Literal["allow", "block"] = "allow"

    @model_validator(mode="after")
    def escopo_com_off_topic(self) -> ClassifierRule:
        """Checagens sem repetição; a de assunto só decide com o escopo do agente escrito."""
        if len(self.checks) != len(set(self.checks)):
            raise ValueError("checagem repetida no classificador")
        if "off_topic" in self.checks and not self.scope.strip():
            raise ValueError("o classificador de assunto precisa do escopo do agente")
        return self


OutputClassifierCheck = Literal["toxicity", "off_topic", "prompt_leak"]


class OutputClassifierRule(BaseModel):
    """Classificador por modelo na resposta (ADR-0034): uma chamada por resposta."""

    model_id: str = Field(min_length=1, max_length=64)
    checks: list[OutputClassifierCheck] = Field(min_length=1, max_length=3)
    scope: str = Field(default="", max_length=500)
    on_failure: Literal["allow", "block"] = "allow"

    @model_validator(mode="after")
    def escopo_com_off_topic(self) -> OutputClassifierRule:
        """Mesmas regras do classificador da entrada."""
        if len(self.checks) != len(set(self.checks)):
            raise ValueError("checagem repetida no classificador da saída")
        if "off_topic" in self.checks and not self.scope.strip():
            raise ValueError("o classificador de assunto precisa do escopo do agente")
        return self


# OutputRule vem antes e cita o classificador da saída pelo nome
OutputRule.model_rebuild()


class ToolResultScreening(BaseModel):
    """Resultado de tool examinado antes de voltar ao modelo (ADR-0030)."""

    # termos de injeção do ADR-0013, os de conteúdo de terceiros e os extras do agente
    terms: bool = True
    # também pelo classificador, só com a checagem injection: uma chamada por tool
    classifier: bool = False


# regras que aceitam observação (ADR-0063), com o nome gravado em agent_run.blocked_by. Em
# `output_not_allowed` só os termos observam: o dado pessoal na resposta continua barrando
ObservableRule = Literal[
    "input_too_long",
    "prompt_injection",
    "off_topic",
    "classifier",
    "moderation",
    "output_not_allowed",
    "output_classifier",
]


class GuardrailSettings(BaseModel):
    """Regras de entrada do agente (ADR-0013). Tudo desligado por padrão."""

    pii: PiiRule = Field(default_factory=PiiRule)
    prompt_injection: bool = False
    # somam à lista padrão em português e inglês
    injection_extra_terms: list[str] = Field(default_factory=list, max_length=50)
    blocked_topics: list[str] = Field(default_factory=list, max_length=50)
    max_input_chars: int | None = Field(default=None, ge=50, le=100_000)
    # API de moderação da OpenAI: uma chamada por mensagem, com o texto saindo da instância
    moderation: bool = False
    # moderação fora do ar ou sem resposta em 10 s: deixa passar ou bloqueia
    moderation_on_failure: Literal["allow", "block"] = "allow"
    classifier: ClassifierRule | None = None
    tool_results: ToolResultScreening | None = None
    output: OutputRule = Field(default_factory=OutputRule)
    blocked_message: str = Field(default=DEFAULT_BLOCKED_MESSAGE, min_length=1, max_length=500)
    # regras que só registram o que fariam, sem barrar (ADR-0063)
    observe: list[ObservableRule] = Field(default_factory=list)
    # as regras em observação, separadas ao combinar com o piso; só existe na memória do run
    _observed: GuardrailSettings | None = PrivateAttr(default=None)

    @property
    def observed(self) -> GuardrailSettings | None:
        return self._observed

    def with_observed(
        self, observed: GuardrailSettings, rules: list[ObservableRule]
    ) -> GuardrailSettings:
        """Cópia do conjunto aplicado que leva junto o que o agente deixou em observação."""
        copy = self.model_copy(update={"observe": rules})
        copy._observed = observed
        return copy

    @field_validator("observe", mode="before")
    @classmethod
    def regras_que_observam(cls, rules: Any) -> Any:
        """Explica a recusa das regras que não podem ficar em observação; tira a repetição."""
        if not isinstance(rules, list):
            return rules
        for rule in rules:
            if isinstance(rule, str) and rule.startswith("pii"):
                raise ValueError(
                    "dado pessoal não aceita observação: observar seria mandar o dado ao modelo"
                )
            if isinstance(rule, str) and rule.startswith("tool"):
                raise ValueError(
                    "exame de ferramenta não aceita observação: é exigido com fonte externa"
                )
        try:
            return list(dict.fromkeys(rules))
        except TypeError:
            # item que nem é texto: o tipo da lista dá a mensagem de erro
            return rules

    @field_validator("injection_extra_terms", "blocked_topics")
    @classmethod
    def termos_validos(cls, terms: list[str]) -> list[str]:
        """Descarta termo em branco; cada um entre 3 e 100 caracteres."""
        cleaned = [term.strip() for term in terms if term.strip()]
        if any(len(term) < 3 or len(term) > 100 for term in cleaned):
            raise ValueError("cada termo precisa ter de 3 a 100 caracteres")
        return cleaned


TeamModeName = Literal["coordinate", "route", "broadcast", "tasks"]


class TeamMember(BaseModel):
    agent_id: UUID
    # None segue a versão vigente do agente; preenchido fixa a versão (ADR-0011)
    version_id: UUID | None = None


class ConversationSettings(BaseModel):
    """Conversa longa (ADR-0019): turnos antigos viram resumo acima de um limite de tokens."""

    compaction: bool = False
    # bem abaixo dos 150 mil do Agno: com a compactação ligada, a janela vai até o limite
    compact_at_tokens: int = Field(default=16_000, ge=4_000, le=128_000)
    # turnos recentes mantidos inteiros
    keep_recent_runs: int = Field(default=3, ge=1, le=20)
    # o que o resumo não pode perder, ex.: "mantenha números de pedido e CPF mascarado"
    summary_instructions: str | None = Field(default=None, max_length=500)
    # tool de busca no histórico compactado, para o detalhe que o resumo deixou de fora
    search_history: bool = True
    # modelo da matriz que escreve o resumo (ADR-0035); vazio usa o do agente
    summary_model: str | None = Field(default=None, min_length=1, max_length=64)


class MemorySettings(BaseModel):
    """Memória do usuário entre sessões (ADR-0025): só deste agente, mascarada e com prazo."""

    enabled: bool = False
    # o que vale lembrar, ex.: "preferências de entrega e tamanho que veste"
    instructions: str | None = Field(default=None, max_length=500)
    retention_days: int = Field(default=90, ge=1, le=365)


class ToolCompression(BaseModel):
    """Resultado de tool resumido por um modelo antes de seguir no contexto (ADR-0029)."""

    # comprime quando há esse número de resultados ainda inteiros no contexto
    after_results: int = Field(default=3, ge=1, le=10)
    # ou quando o contexto passa desse número de tokens
    token_limit: int | None = Field(default=None, ge=2000, le=200_000)
    # vazio = o modelo do próprio agente
    model_id: str | None = Field(default=None, max_length=64)


class ApproverPolicy(BaseModel):
    """Quem decide a aprovação de ferramenta (ADR-0050). O owner decide sempre."""

    # `owner` sozinho tira de quem pediu a decisão; viewer não roda agente nem decide
    roles: list[Literal["owner", "editor"]] = Field(default_factory=list, max_length=2)
    user_ids: list[UUID] = Field(default_factory=list, max_length=20)
    # quem pediu não decide, mesmo designado ou owner
    block_requester: bool = False

    @model_validator(mode="after")
    def politica_com_efeito(self) -> ApproverPolicy:
        if not (self.roles or self.user_ids or self.block_requester):
            raise ValueError("a política de aprovação precisa dizer quem decide")
        return self


class RunControls(BaseModel):
    """Controle do run (ADR-0027). Só o prazo da aprovação vem ligado por padrão."""

    # chamadas além do limite voltam ao modelo como erro, sem executar a tool
    tool_call_limit: int | None = Field(default=None, ge=1, le=100)
    # repete só a chamada ao provedor que falhou, com espera de 1, 2 e 4 s; o run, nunca
    provider_retries: int = Field(default=0, ge=0, le=3)
    # em ordem, quando o principal falha de vez (5xx, rede) ou responde 429
    fallback_models: list[str] = Field(default_factory=list, max_length=2)
    # vazio = resultado de tool inteiro no contexto, como antes
    compress_tool_results: ToolCompression | None = None
    # teto de custo das chamadas ao modelo do run, conferido antes de cada tool (ADR-0031)
    max_cost_usd: float | None = Field(default=None, ge=0.01, le=100)
    # run em background que falhou roda de novo sozinho (ADR-0037); ligar declara que
    # repetir o run inteiro é seguro, inclusive as tools com efeito
    background_retries: int = Field(default=0, ge=0, le=2)
    # horas até a aprovação de tool vencer e o run ser cancelado (ADR-0049); vazio = sem
    # prazo. Ao contrário dos outros, já vem ligado: pendência eterna é defeito, não escolha
    approval_timeout_hours: int | None = Field(default=72, ge=1, le=720)
    # vazio = quem pediu decide as suas, e o owner todas (ADR-0050)
    approvers: ApproverPolicy | None = None

    @model_validator(mode="after")
    def reservas_unicas(self) -> RunControls:
        if len(self.fallback_models) != len(set(self.fallback_models)):
            raise ValueError("modelo reserva repetido")
        return self


class TeamSettings(BaseModel):
    """Seção de time do payload. Só existe em config de kind=team."""

    mode: TeamModeName = "coordinate"
    members: list[TeamMember] = Field(min_length=1, max_length=20)
    max_iterations: int = Field(default=10, ge=1, le=50)
    share_member_interactions: bool = False

    @model_validator(mode="after")
    def membros_unicos(self) -> TeamSettings:
        agent_ids = [member.agent_id for member in self.members]
        if len(agent_ids) != len(set(agent_ids)):
            raise ValueError("membro repetido no time")
        return self


# Padrões do primeiro rascunho de agente e time (ADR-0045). O schema segue com tudo
# desligado para que versão já publicada não mude de comportamento.
SAFE_TOOL_CALL_LIMIT = 15
SAFE_MAX_INPUT_CHARS = 20_000


def safe_guardrails() -> GuardrailSettings:
    """Teto de tamanho da mensagem e exame do resultado de tool por termos."""
    return GuardrailSettings(
        max_input_chars=SAFE_MAX_INPUT_CHARS,
        prompt_injection=True,
        tool_results=ToolResultScreening(),
    )


def safe_run() -> RunControls:
    return RunControls(tool_call_limit=SAFE_TOOL_CALL_LIMIT)


class ConfigPayload(BaseModel):
    """Payload JSONB de uma versão de configuração.

    schema_version é guardado dentro do payload para permitir migrações
    de formato sem alterar a coluna — a lógica de upgrade fica no código,
    não no schema do banco.

    v1 → v2: `tools: list[str]`, que nunca chegou ao agente, dá lugar a
    `mcp_servers`. Versões v1 gravadas são convertidas na leitura.
    """

    schema_version: Literal[2] = 2
    # obrigatório em agente e time (validado no serviço); workflow não tem modelo próprio
    model_id: str | None = None
    instructions: InstructionSections = Field(default_factory=InstructionSections)
    mcp_servers: list[McpServerBinding] = Field(default_factory=list)
    knowledge: list[KnowledgeBinding] = Field(default_factory=list, max_length=10)
    guardrails: GuardrailSettings = Field(default_factory=GuardrailSettings)
    capabilities: CapabilityFlags = Field(default_factory=CapabilityFlags)
    conversation: ConversationSettings = Field(default_factory=ConversationSettings)
    memory: MemorySettings = Field(default_factory=MemorySettings)
    run: RunControls = Field(default_factory=RunControls)
    # JSON Schema da resposta (ADR-0027); com ele o agente devolve objeto, não texto
    output_schema: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    # Em time: modelo, instruções e MCP acima são do líder
    team: TeamSettings | None = None
    # Em workflow: árvore de etapas (ADR-0014); modelo e instruções não se aplicam
    workflow: WorkflowSettings | None = None

    def with_safe_defaults(self) -> ConfigPayload:
        """Guardrails e controle do run do ADR-0045 onde quem salvou não mandou a seção."""
        # `model_fields_set` distingue a seção omitida da enviada com os valores padrão
        sent = self.model_fields_set
        updates: dict[str, Any] = {}
        if "guardrails" not in sent:
            updates["guardrails"] = safe_guardrails()
        if "run" not in sent:
            updates["run"] = safe_run()
        return self.model_copy(update=updates)

    @model_validator(mode="before")
    @classmethod
    def upgrade_v1(cls, data: Any) -> Any:
        """Payload v1 gravado vira v2 na leitura; o `tools` antigo nunca chegou ao agente."""
        if isinstance(data, dict) and data.get("schema_version", 1) == 1:
            data = {key: value for key, value in data.items() if key != "tools"}
            data["schema_version"] = 2
        return data

    @model_validator(mode="after")
    def servidores_unicos(self) -> ConfigPayload:
        """Cada servidor MCP e cada base aparecem uma vez só no agente."""
        server_ids = [binding.server_id for binding in self.mcp_servers]
        if len(server_ids) != len(set(server_ids)):
            raise ValueError("servidor MCP repetido no agente")
        bases = [binding.base_id for binding in self.knowledge]
        if len(bases) != len(set(bases)):
            raise ValueError("base de conhecimento repetida no agente")
        return self


class AgentConfigVersionSummary(BaseModel):
    id: UUID
    version_number: int
    label: str | None
    status: ConfigPayloadStatus
    author: str
    created_at: datetime


class AgentConfigResponse(BaseModel):
    id: UUID
    kind: ConfigKind
    name: str
    description: str
    created_at: datetime
    updated_at: datetime
    current_version: AgentConfigVersionSummary | None
    draft_version: AgentConfigVersionSummary | None
    archived_at: datetime | None = None


class AgentConfigPage(BaseModel):
    items: list[AgentConfigResponse]
    total: int
    page: int
    page_size: int


class AgentConfigDetail(AgentConfigResponse):
    payload: ConfigPayload | None


class DraftInput(BaseModel):
    name: ResourceName
    description: str = Field(min_length=1)
    payload: ConfigPayload
    base_version_id: UUID | None = Field(
        default=None,
        description=(
            "Versão que o editor carregou: `draft_version.id` ou, sem rascunho,"
            " `current_version.id`; `null` se não havia nenhuma. Se outra pessoa salvou depois"
            " dela, a API responde 409. Fora do corpo, salva sem conferir."
        ),
    )


class AgentConfigVersionDetail(AgentConfigVersionSummary):
    name: str
    description: str
    payload: ConfigPayload


class PublishInput(BaseModel):
    draft_version_id: UUID
    current_version_id: UUID | None
    # nota da versão, mostrada na lista e na trilha (ADR-0055)
    label: str | None = Field(default=None, max_length=255)


class RollbackInput(BaseModel):
    version_id: UUID


class InitialAgentDraft(BaseModel):
    model_id: str = Field(min_length=1)
    persona: str = ""
    objective: str = ""


class CreateConfigInput(BaseModel):
    name: ResourceName
    description: str = Field(min_length=1)
    kind: ConfigKind = ConfigKind.agent
    initial_draft: InitialAgentDraft | None = None

    @model_validator(mode="after")
    def initial_draft_is_only_for_agents(self) -> CreateConfigInput:
        if self.initial_draft is not None and self.kind != ConfigKind.agent:
            raise ValueError("O rascunho inicial é aceito somente para agentes")
        return self
