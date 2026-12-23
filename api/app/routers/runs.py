from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from app.analytics_range import parse_period
from app.authz import Scope, can_run, require_scopes, sees_conversation, sees_everyone
from app.budget import RULE_BUDGET
from app.db import SessionDep
from app.feedback import UNFINISHED, Rating, Reason, anonymized
from app.feedback import by_run as feedback_by_run
from app.knowledge.gaps import SourceUse, sources_by_run
from app.models.feedback import RunFeedback
from app.models.run import AgentRun
from app.privacy import EXECUTION_ERROR, redact_text
from app.repositories.config import ConfigRepository
from app.repositories.run import RunMetrics, RunRepository


def masked_user(user_id: str | None) -> str | None:
    """Quem não é owner vê só o canal e o fim do id: telefone e e-mail são dado pessoal."""
    if not user_id:
        return user_id
    # `whatsapp:5511999990000` vira `whatsapp:•••0000`; id curto não mostra nem o fim
    channel_prefix, separator, identifier = user_id.rpartition(":")
    tail = identifier[-4:] if len(identifier) > 4 else ""
    return f"{channel_prefix}{separator}•••{tail}"


router = APIRouter(
    prefix="/api/v1/configs",
    tags=["runs"],
    dependencies=[Depends(require_scopes(Scope.METRICS_READ))],
)


class ScreenedTool(BaseModel):
    """Diagnóstico público da filtragem, sem termos ou trechos históricos."""

    tool: str
    rule: str
    term: str | None = None


BlockVerdict = Literal["correct", "undue"]


class ObservedRule(BaseModel):
    """Regra em observação que teria barrado o run; o motivo só para quem vê a conversa."""

    rule: str
    reason: str | None = None


# qual dos orçamentos barrou: todos gravam `budget_exceeded` (ADR-0065)
_BUDGET_SCOPES = {
    "caller": "orçamento de quem chama",
    "instance": "teto da instância",
    "person": "limite por pessoa",
    "workflow": "orçamento do workflow",
}


def rule_reason(detail: dict[str, Any] | None) -> str | None:
    """Termo, tipos ou categoria de um bloqueio, sem o motivo que o classificador escreveu."""
    if not detail:
        return None
    if detail.get("types"):
        return ", ".join(str(pii_type) for pii_type in detail["types"])
    found = detail.get("term") or detail.get("category")
    if found:
        return str(found)
    if detail.get("scope") in _BUDGET_SCOPES:
        return _BUDGET_SCOPES[detail["scope"]]
    return f"{detail['size']} caracteres" if detail.get("size") else None


def reviewable(run: AgentRun) -> bool:
    """Só bloqueio de guardrail se revisa: orçamento barra pelo gasto, não pelo conteúdo."""
    return run.status == "blocked" and bool(run.run_id) and run.blocked_by != RULE_BUDGET


def _observed(run: AgentRun, *, with_reason: bool) -> list[ObservedRule]:
    """Uma entrada por regra. O detalhe sai na retenção e na exclusão; o nome da regra fica."""
    reasons: dict[str, str | None] = {}
    if with_reason:
        for entry in run.observed_detail or []:
            reasons.setdefault(entry["rule"], rule_reason(entry.get("detail")))
    return [ObservedRule(rule=rule, reason=reasons.get(rule)) for rule in run.observed_by or []]


class RunFeedbackEntry(BaseModel):
    """Avaliação de uma resposta (ADR-0054), sem dizer quem é a pessoa."""

    rating: Rating
    reason: Reason | None = None
    # só para quem vê a conversa
    comment: str | None = None
    # de quem teve a conversa, e não da equipe
    own: bool
    # de quem está pedindo a lista
    mine: bool


def feedback_entries(entries: list[RunFeedback], request: Request, run: AgentRun) -> list[Any]:
    """Avaliações do run para a resposta; o comentário segue a regra do conteúdo."""
    actor = str(getattr(request.state, "user_id", None) or "panel")
    visible = sees_conversation(request, run.user_id)
    return [
        RunFeedbackEntry.model_validate(
            {
                "rating": entry.rating,
                "reason": entry.reason,
                "comment": entry.comment if visible else None,
                "own": entry.own,
                "mine": entry.rated_by == actor,
            }
        )
        for entry in entries
    ]


class RunSourceEntry(BaseModel):
    """Documento que embasou a resposta e como ele está hoje (ADR-0054)."""

    base_name: str
    content_name: str
    # versão usada: segue a mesma depois de o documento mudar ou sair
    content_hash: str
    state: Literal["current", "changed", "removed"]


def source_entries(sources: list[SourceUse], request: Request, run: AgentRun) -> list[Any]:
    """Documentos do run, só para quem pode ver a conversa."""
    if not sees_conversation(request, run.user_id):
        return []
    return [RunSourceEntry.model_validate(source, from_attributes=True) for source in sources]


def can_rate(request: Request, kind: str, run: AgentRun) -> bool:
    """Se quem pede pode avaliar a resposta, pelas mesmas regras da rota de avaliação."""
    return (
        bool(run.run_id)
        and run.parent_run_id is None
        and run.eval_run_id is None
        and run.status not in UNFINISHED
        and not anonymized(run)
        and can_run(request, kind, str(run.agent_config_id))
        and sees_conversation(request, run.user_id)
    )


class MemberUsage(BaseModel):
    # vazio quando o agente do membro não foi identificado
    agent_id: UUID | None
    name: str
    runs: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost: float | None


class AgentRunResponse(BaseModel):
    id: UUID
    agent_config_id: UUID
    user_id: str
    run_id: str | None
    status: str
    duration_ms: int | None
    error: str | None
    error_type: str | None = None
    error_request_id: str | None = None
    blocked_by: str | None = None
    # revisão do bloqueio (ADR-0063) e se quem pede pode fazê-la: exige ver a conversa
    block_review: BlockVerdict | None = None
    reviewable: bool = False
    # termo, tipo ou categoria que barrou; só para quem pode ver a conversa
    block_reason: str | None = None
    # regras em observação que teriam barrado (ADR-0063)
    observed: list[ObservedRule] = []
    screened_tools: list[ScreenedTool] = []
    # run encerrado antes do fim sem ser erro, ex.: run_cost_limit (ADR-0031)
    stop_reason: str | None = None
    # só em run de workflow: etapas que rodaram e consumo somado delas
    steps: int | None = None
    total_tokens: int | None = None
    cost: float | None = None
    # só em run de time: parte de cada membro, já incluída no consumo do run (ADR-0065)
    member_usage: list[MemberUsage] = []
    feedback: list[RunFeedbackEntry] = []
    can_rate: bool = False
    sources: list[RunSourceEntry] = []
    # leva à conversa inteira; só para quem pode vê-la
    session_id: str | None = None
    created_at: datetime


class RunsPage(BaseModel):
    items: list[AgentRunResponse]
    total: int
    page: int
    page_size: int


class RunComparisonMetrics(BaseModel):
    duration_ms: int | None
    cost: float | None
    status: str


class AgentMetricsResponse(BaseModel):
    total_runs: int
    error_rate: float
    p50_ms: float | None
    p95_ms: float | None
    period_days: int
    blocked_runs: int = 0
    blocked_by: dict[str, int] = {}
    # runs que uma regra em observação teria barrado (ADR-0063); não contam como bloqueio
    observed_runs: int = 0
    observed_by: dict[str, int] = {}


def _parse_period(period: str) -> int:
    """Dias de um período como `30d`, com o mesmo teto do analytics: um número enorme
    estourava o `timedelta` e respondia 500."""
    return parse_period(period)


def _to_metrics_response(
    run_metrics: RunMetrics, blocked_by: dict[str, int], observed: tuple[int, dict[str, int]]
) -> AgentMetricsResponse:
    return AgentMetricsResponse(
        total_runs=run_metrics.total_runs,
        error_rate=run_metrics.error_rate,
        p50_ms=run_metrics.p50_ms,
        p95_ms=run_metrics.p95_ms,
        period_days=run_metrics.period_days,
        blocked_runs=run_metrics.blocked_runs,
        blocked_by=blocked_by,
        observed_runs=observed[0],
        observed_by=observed[1],
    )


@router.get("/{config_id}/metrics", response_model=AgentMetricsResponse)
def get_metrics(
    config_id: UUID,
    session: SessionDep,
    period: str = Query(default="30d", pattern=r"^\d+d$"),  # noqa: B008
) -> AgentMetricsResponse:
    """Latência, taxa de erro e bloqueios por regra do agente no período."""
    config_repo = ConfigRepository(session)
    if config_repo.get_config(config_id) is None:
        raise HTTPException(status_code=404, detail="Config não encontrada")

    run_repo = RunRepository(session)
    days = _parse_period(period)
    since = datetime.now(UTC) - timedelta(days=days)
    return _to_metrics_response(
        run_repo.metrics(config_id, since=since, period_days=days),
        run_repo.blocked_by_rule(since=since, config_id=config_id),
        run_repo.observed_by_rule(since=since, config_id=config_id),
    )


@router.get("/{config_id}/runs", response_model=RunsPage)
def list_runs(
    config_id: UUID,
    session: SessionDep,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),  # noqa: B008
    status: str | None = Query(  # noqa: B008
        # `running` não entra: o tracking grava o run só quando ele termina ou pausa
        default=None,
        pattern=r"^(success|error|paused|blocked|cancelled)$",
    ),
    since: datetime | None = Query(default=None),  # noqa: B008
    until: datetime | None = Query(default=None),  # noqa: B008
    record_id: UUID | None = Query(default=None),  # noqa: B008
    observed: bool = Query(default=False),  # noqa: B008
    feedback: Rating | None = Query(default=None),  # noqa: B008
) -> RunsPage:
    """Execuções paginadas do config; quem não é owner vê o usuário mascarado."""
    config = ConfigRepository(session).get_config(config_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Config não encontrada")

    run_repo = RunRepository(session)
    everyone = sees_everyone(request)
    user_id = None
    if record_id is not None and not everyone:
        user_id = getattr(request.state, "user_id", None) or ""
    runs, total = run_repo.list_by_config(
        config_id,
        page=page,
        page_size=page_size,
        status=status,
        since=since,
        until=until,
        record_id=record_id,
        user_id=user_id,
        observed=observed,
        rating=feedback,
    )
    ratings = feedback_by_run(session, [run.run_id for run in runs if run.run_id])
    sources = sources_by_run(session, [run.run_id for run in runs if run.run_id])
    # consumo do workflow é o das etapas, gravado nos agentes e times que rodaram
    # por run_id: (etapas, tokens, custo)
    step_consumption: dict[str, tuple[int | None, int | None, float | None]] = {}
    if config.kind == "workflow":
        consumption_by_run = run_repo.child_consumption([run.run_id for run in runs if run.run_id])
        step_consumption = {
            run.run_id or "": consumption_by_run.get(run.run_id or "", (0, 0, None)) for run in runs
        }
    return RunsPage(
        items=[
            AgentRunResponse(
                id=run.id,
                agent_config_id=run.agent_config_id,
                user_id=run.user_id if everyone else masked_user(run.user_id),
                run_id=run.run_id,
                status=run.status,
                duration_ms=run.duration_ms,
                error=EXECUTION_ERROR
                if run.status == "error" and run.error
                else redact_text(run.error, personal=True)
                if run.error
                else run.error,
                error_type=run.error_type if everyone else None,
                error_request_id=run.error_request_id if everyone else None,
                blocked_by=run.blocked_by,
                block_review=run.block_review,
                reviewable=reviewable(run) and sees_conversation(request, run.user_id),
                block_reason=rule_reason(run.block_detail)
                if sees_conversation(request, run.user_id)
                else None,
                observed=_observed(run, with_reason=sees_conversation(request, run.user_id)),
                screened_tools=[
                    ScreenedTool(
                        tool=redact_text(screened["tool"], personal=True), rule=screened["rule"]
                    )
                    for screened in run.screened_tools or []
                ],
                stop_reason=run.stop_reason,
                steps=step_consumption.get(run.run_id or "", (None, None, None))[0],
                total_tokens=step_consumption.get(run.run_id or "", (None, None, None))[1],
                cost=step_consumption.get(run.run_id or "", (None, None, None))[2],
                member_usage=[
                    MemberUsage.model_validate(share) for share in run.member_usage or []
                ],
                feedback=feedback_entries(ratings.get(run.run_id or "", []), request, run),
                can_rate=can_rate(request, config.kind, run),
                sources=source_entries(sources.get(run.run_id or "", []), request, run),
                session_id=run.session_id
                if sees_conversation(request, run.user_id) and run.eval_run_id is None
                else None,
                created_at=run.created_at,
            )
            for run in runs
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{config_id}/runs/{run_id}/metrics", response_model=RunComparisonMetrics)
def get_run_comparison_metrics(
    config_id: UUID, run_id: str, session: SessionDep, request: Request
) -> RunComparisonMetrics:
    """Tempo e custo de uma execução específica, para quem a iniciou ou o owner."""
    repo = RunRepository(session)
    run = repo.get_by_run_id(config_id, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Execução não encontrada")
    if not sees_everyone(request) and run.user_id != getattr(request.state, "user_id", None):
        raise HTTPException(status_code=403, detail="Permissão insuficiente")
    return RunComparisonMetrics(
        duration_ms=run.duration_ms,
        cost=repo.recorded_cost(config_id, run_id),
        status=run.status,
    )
