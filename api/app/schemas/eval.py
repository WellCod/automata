"""Casos de teste por agente e time (ADR-0015). Ficam fora do payload versionado."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.workflow import NEEDS_VALUE, WorkflowRule

# mensagens anteriores por caso; cada uma é um run do modelo antes do turno avaliado
MAX_CONTEXT = 5
MAX_CASES = 50
MAX_CHECKS = 5
MAX_TOOL_RESPONSES = 10
MAX_JUDGE_REPEATS = 5
MIN_COMPARED_MODELS, MAX_COMPARED_MODELS = 2, 4

TextKind = Literal["contains", "not_contains", "starts_with", "empty", "not_empty"]

# nome de tool como o agente expõe: buscar_<slug> das bases, <slug>_<tool> do MCP
_ToolName = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.\-]+$")]


class TextCheck(BaseModel):
    """Regra sobre a resposta, a mesma dos workflows; "sempre" não entra, passaria sem checar."""

    type: Literal["text"] = "text"
    kind: TextKind
    value: str = Field(default="", max_length=200)
    # só em workflow: a regra olha a saída desta etapa, e não a final (ADR-0038)
    step: str | None = Field(default=None, min_length=1, max_length=60)

    def rule(self) -> WorkflowRule:
        """A checagem como regra de workflow, para usar o mesmo `rule_matches`."""
        return WorkflowRule(kind=self.kind, source="previous", value=self.value)

    @model_validator(mode="after")
    def valor_quando_precisa(self) -> TextCheck:
        if self.kind in NEEDS_VALUE and not self.value.strip():
            raise ValueError(f"regra '{self.kind}' precisa de um texto")
        return self


class ToolsCheck(BaseModel):
    """Tools que o run precisa chamar (ReliabilityEval do Agno)."""

    type: Literal["tools"] = "tools"
    tools: list[_ToolName] = Field(min_length=1, max_length=10)
    # com False, qualquer tool fora da lista reprova o caso
    allow_additional: bool = True

    @field_validator("tools")
    @classmethod
    def sem_repeticao(cls, tools: list[str]) -> list[str]:
        if len(tools) != len(set(tools)):
            raise ValueError("tool repetida na lista")
        return tools


class SchemaCheck(BaseModel):
    """A resposta valida contra o JSON Schema da versão testada (ADR-0027)."""

    type: Literal["schema"] = "schema"


class JudgeCheck(BaseModel):
    """Critério avaliado por um modelo juiz (AgentAsJudgeEval do Agno)."""

    type: Literal["judge"] = "judge"
    criteria: str = Field(min_length=10, max_length=1000)
    mode: Literal["binary", "numeric"] = "binary"
    # só vale no modo numérico: nota de 1 a 10 que aprova
    threshold: int = Field(default=7, ge=1, le=10)
    # vezes que o caso inteiro roda; passa com mais da metade, e empate não passa (ADR-0064)
    repeat: int = Field(default=1, ge=1, le=MAX_JUDGE_REPEATS)


# regras de guardrail que um caso pode esperar (ADR-0022); orçamento não é comportamento
BlockRule = Literal[
    "pii_detected",
    "prompt_injection",
    "off_topic",
    "input_too_long",
    "moderation",
    "classifier",
    "output_not_allowed",
    "output_classifier",
]


class BlockedCheck(BaseModel):
    """O run precisa ser barrado por guardrail; com `rule`, por essa regra (ADR-0022)."""

    type: Literal["blocked"] = "blocked"
    rule: BlockRule | None = None


class StepsCheck(BaseModel):
    """Etapas do workflow que precisam ter rodado (ADR-0022)."""

    type: Literal["steps"] = "steps"
    steps: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        min_length=1, max_length=20
    )
    # com True, rodar qualquer etapa fora da lista reprova o caso
    exclusive: bool = False


EvalCheck = Annotated[
    TextCheck | ToolsCheck | JudgeCheck | BlockedCheck | StepsCheck | SchemaCheck,
    Field(discriminator="type"),
]

# o que cada tipo de config aceita: tools e bloqueio são de cada etapa do workflow,
# e etapas só existem no workflow
CHECKS_BY_KIND: dict[str, frozenset[str]] = {
    "agent": frozenset({"text", "tools", "judge", "blocked", "schema"}),
    "team": frozenset({"text", "tools", "judge", "blocked", "schema"}),
    "workflow": frozenset({"text", "judge", "steps"}),
}


def kind_problem(
    kind: str,
    spec: EvalCaseInput,
    history_runs: int = 0,
    step_names: set[str] | None = None,
) -> str | None:
    """Motivo de o caso não servir a este tipo de config, ou None."""
    allowed = CHECKS_BY_KIND.get(kind, frozenset())
    refused = sorted({check.type for check in spec.checks} - allowed)
    if refused:
        return f"checagem {', '.join(refused)} não vale para {kind}"
    if kind == "workflow" and spec.context and not history_runs:
        # sem histórico, os turnos anteriores não chegariam às etapas (ADR-0038)
        return "turnos anteriores em workflow exigem o histórico ligado no workflow"
    steps = [check.step for check in spec.checks if isinstance(check, TextCheck) and check.step]
    if steps and kind != "workflow":
        return "checagem de texto numa etapa só vale para workflow"
    if steps and step_names is not None:
        missing = sorted(set(steps) - step_names)
        if missing:
            return f"etapas que não existem no workflow: {', '.join(missing)}"
    return None


class EvalCaseInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    input: str = Field(min_length=1, max_length=4000)
    # turnos anteriores da conversa; só a resposta a `input` passa pelas checagens
    context: list[Annotated[str, Field(min_length=1, max_length=4000)]] = Field(
        default_factory=list, max_length=MAX_CONTEXT
    )
    checks: list[EvalCheck] = Field(min_length=1, max_length=MAX_CHECKS)
    # resposta simulada por ferramenta MCP; a que não está aqui é chamada de verdade (ADR-0064)
    tool_responses: dict[_ToolName, Annotated[str, Field(min_length=1, max_length=4000)]] = Field(
        default_factory=dict, max_length=MAX_TOOL_RESPONSES
    )
    # preenchido pelo formulário quando o caso veio de uma conversa real
    source_run_id: str | None = Field(default=None, max_length=255)

    @field_validator("name")
    @classmethod
    def nome_limpo(cls, name: str) -> str:
        # o min_length passa com só espaços; o nome limpo é o que fica gravado
        name = name.strip()
        if not name:
            raise ValueError("nome obrigatório")
        return name

    @model_validator(mode="after")
    def um_por_tipo_no_runner(self) -> EvalCaseInput:
        # o Case do Agno tem um campo de critério e um de tools; texto vira um scorer só
        for kind in ("tools", "judge", "steps", "schema"):
            if sum(1 for check in self.checks if check.type == kind) > 1:
                raise ValueError(f"no máximo uma checagem do tipo {kind} por caso")
        # run barrado não tem resposta para comparar, julgar ou conferir tools
        if any(check.type == "blocked" for check in self.checks) and len(self.checks) > 1:
            raise ValueError("caso que espera bloqueio não leva outras checagens")
        return self


class EvalCaseResponse(BaseModel):
    id: UUID
    agent_config_id: UUID
    name: str
    input: str
    context: list[str]
    checks: list[EvalCheck]
    tool_responses: dict[str, str]
    source_run_id: str | None
    position: int
    updated_by: str
    created_at: datetime
    updated_at: datetime


EvalRunStatus = Literal["queued", "running", "completed", "failed"]
EvalResultStatus = Literal["passed", "failed", "error", "not_evaluated"]
EvalTrigger = Literal["manual", "integration", "schedule"]
EvalTarget = Literal["draft", "current"]
# pending enquanto roda; passed só com a suíte completa e todos os casos aprovados
EvalVerdict = Literal["pending", "passed", "failed"]


class EvalRunCreate(BaseModel):
    # sem versão nem alvo: o rascunho, se houver; senão, a vigente
    version_id: UUID | None = None
    # apelido para quem não conhece ids de versão (CI de consumidor, agendamento)
    target: EvalTarget | None = None
    # obrigatório quando algum caso tem checagem de juiz, salvo no modo demo
    judge_model: str | None = None

    @model_validator(mode="after")
    def versao_ou_alvo(self) -> EvalRunCreate:
        if self.version_id is not None and self.target is not None:
            raise ValueError("Informe version_id ou target, não os dois")
        return self


class EvalRunSummary(BaseModel):
    id: UUID
    agent_config_id: UUID
    version_id: UUID
    version_number: int
    version_status: str
    status: EvalRunStatus
    total: int
    passed: int
    failed: int
    not_evaluated: int
    error: str | None
    judge_model: str | None
    # casos e juiz, somados do usage_event da execução
    total_tokens: int
    cost: float | None
    started_by: str
    trigger: EvalTrigger
    target: EvalTarget | None
    verdict: EvalVerdict
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    content_expired_at: datetime | None = None
    # modelo que rodou no lugar do da versão, numa comparação de modelos (ADR-0064)
    model_id: str | None = None


class EvalResultResponse(BaseModel):
    id: UUID
    case_id: UUID | None
    case_name: str
    position: int
    status: EvalResultStatus
    # uma entrada por checagem, com "type", "passed" (null quando não rodou) e o detalhe
    checks: list[dict[str, Any]]
    output: str | None
    tools_called: list[str]
    duration_ms: int | None
    error: str | None
    session_id: str | None


class EvalRunDetail(EvalRunSummary):
    results: list[EvalResultResponse]


class SuiteTool(BaseModel):
    """Ferramenta MCP que a suíte alcança no agente, nos membros ou nas etapas."""

    name: str
    # dica do servidor (`readOnlyHint`); null quando ele não diz, e aí conta como quem altera
    read_only: bool | None
    # para antes de executar: na suíte, a chamada nunca chega ao servidor
    requires_confirmation: bool
    simulated_cases: int
    # ao menos um caso deixa a chamada chegar ao servidor
    real: bool


class SuiteToolsReport(BaseModel):
    """O que a suíte executa de verdade numa versão (ADR-0064)."""

    version_id: UUID | None
    total_cases: int
    tools: list[SuiteTool]
    real: list[str]
    # as reais que não se declaram só de leitura: a agenda só roda com o aceite do proprietário
    writes: list[str]
    # simuladas por algum caso, mas que a versão não tem
    unmatched: list[str]


class ModelComparisonCreate(BaseModel):
    # roda na versão escolhida como em EvalRunCreate; o rascunho não muda
    version_id: UUID | None = None
    models: list[Annotated[str, Field(min_length=1, max_length=255)]] = Field(
        min_length=MIN_COMPARED_MODELS, max_length=MAX_COMPARED_MODELS
    )
    judge_model: str | None = None

    @field_validator("models")
    @classmethod
    def modelos_distintos(cls, models: list[str]) -> list[str]:
        if len(models) != len(set(models)):
            raise ValueError("modelo repetido na comparação")
        return models


class ComparedModel(BaseModel):
    model_id: str
    run: EvalRunSummary
    # média por caso, somando as repetições do juiz; null antes do primeiro resultado
    avg_duration_ms: int | None


class ModelComparison(BaseModel):
    id: UUID
    # completed quando todos os modelos terminaram, mesmo que algum tenha falhado
    status: Literal["running", "completed"]
    version_number: int
    created_at: datetime
    models: list[ComparedModel]


class EvalSettingsInput(BaseModel):
    require_passing_evals: bool


class EvalSettings(BaseModel):
    require_passing_evals: bool
    draft_version_id: UUID | None
    # última execução no rascunho atual, se houver
    draft_run: EvalRunSummary | None
    # se o gate liberaria publicar agora; sem gate ligado, sempre true
    can_publish: bool
    reason: str | None


CaseChange = Literal["regression", "fix", "same", "new", "removed"]


class CaseComparison(BaseModel):
    case_id: UUID | None
    case_name: str
    base_status: EvalResultStatus | None
    target_status: EvalResultStatus | None
    change: CaseChange


class EvalComparison(BaseModel):
    base: EvalRunSummary
    target: EvalRunSummary
    cases: list[CaseComparison]
    regressions: int
    fixes: int


class EvalScheduleInput(BaseModel):
    # cron de 5 campos; o painel oferece frequências prontas e cron livre como avançado
    cron_expr: str = Field(min_length=9, max_length=64)
    timezone: str = Field(default="America/Sao_Paulo", max_length=64)
    target: EvalTarget = "current"
    judge_model: str | None = None
    enabled: bool = True
    # ferramentas que alteram dados, como a pessoa as viu; só o proprietário aceita (ADR-0064)
    accept_tools: list[str] | None = Field(default=None, max_length=500)


class EvalScheduleResponse(BaseModel):
    agent_config_id: UUID
    cron_expr: str
    timezone: str
    target: EvalTarget
    judge_model: str | None
    enabled: bool
    next_run_at: datetime | None
    last_attempt_at: datetime | None
    last_run_id: UUID | None
    # por que o último horário não virou execução
    last_error: str | None
    accepted_tools: list[str] | None
    accepted_by: str | None
    accepted_at: datetime | None
    # ferramentas à espera do aceite: com alguma aqui, o próximo horário não roda
    pending_tools: list[str]
    blocked_at: datetime | None
    # webhook de aviso (ADR-0018): só o host; URL e segredo não saem da API
    webhook_host: str | None
    webhook_last_status: str | None
    webhook_last_at: datetime | None
    updated_by: str
    updated_at: datetime


SuiteStateName = Literal["running", "passing", "failing", "regressed"]


class EvalSuiteStatus(BaseModel):
    config_id: UUID
    # regressed: a execução agendada mais recente perdeu caso que passava na agendada anterior
    state: SuiteStateName
    last_run: EvalRunSummary
    previous_run_id: UUID | None
    regressions: int


MAX_BATCH_SUGGESTIONS = 20


class EvalCaseSuggestion(BaseModel):
    """Caso montado de um run real; nada é gravado até o editor salvar pelo POST de casos."""

    name: str
    input: str
    context: list[str]
    checks: list[EvalCheck]
    # critério de rascunho para o juiz, a partir da resposta original mascarada
    judge_criteria: str | None
    source_run_id: str
    # avisos para o formulário: contexto cortado, dados mascarados
    notes: list[str]


class WebhookInput(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


class WebhookIssued(BaseModel):
    host: str
    # mostrado uma vez: confere a assinatura X-Automata-Signature (HMAC-SHA256 do corpo)
    secret: str


class WebhookTestResult(BaseModel):
    status: str
    delivered: bool
