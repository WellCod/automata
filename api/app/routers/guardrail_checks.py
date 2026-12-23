"""Simulador de guardrails e revisão de bloqueios (ADR-0063), para quem edita o agente."""

import asyncio
from uuid import UUID

from agno.exceptions import InputCheckError
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import budget, caller_budget, instance_budget
from app.audit import note
from app.authz import Scope, require_scopes, sees_conversation
from app.db import SessionDep
from app.guardrails.instance import floor as instance_floor
from app.guardrails.instance import for_payload
from app.guardrails.observation import parts
from app.guardrails.simulator import Outcome, RuleMode, Stage, simulate
from app.models.config import AgentConfig, AgentConfigVersion
from app.models.run import AgentRun
from app.repositories.config import ConfigRepository
from app.repositories.run import RunRepository
from app.routers.runs import BlockVerdict, reviewable
from app.schemas.config import ConfigPayload, GuardrailSettings

# o maior texto que a regra de tamanho deixa configurar; acima disso o run nem é varrido
MAX_SIMULATED_CHARS = 100_000
SIMULATIONS_PER_MINUTE = 30

router = APIRouter(
    prefix="/api/v1/configs",
    tags=["guardrails"],
    dependencies=[Depends(require_scopes(Scope.CONFIGS_WRITE))],
)


class SimulationInput(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_SIMULATED_CHARS)
    # mensagem de quem conversa, resultado de ferramenta ou resposta do agente
    stage: Stage = "input"
    # vazio: o rascunho ou, sem ele, a versão vigente
    version_id: UUID | None = None
    # guardrails do editor, ainda não salvos; o resto (fontes externas, modelo) é da versão
    guardrails: GuardrailSettings | None = None
    # classificador e moderação: o texto sai da instância e o classificador custa
    external_checks: bool = False


class SimulatedRuleResponse(BaseModel):
    rule: str
    # enforced barra; observed só registra; off não está ligada na versão
    mode: RuleMode
    outcome: Outcome
    detail: str | None = None
    # trecho do próprio texto enviado, só nesta resposta
    excerpt: str | None = None


class SimulationResponse(BaseModel):
    version_id: UUID
    rules: list[SimulatedRuleResponse]


def _tested_payload(
    session: Session, config_id: UUID, body: SimulationInput
) -> tuple[AgentConfig, AgentConfigVersion, ConfigPayload]:
    """Config, versão e payload com os guardrails como valeriam no run, piso incluído."""
    config_repo = ConfigRepository(session)
    config = config_repo.get_config(config_id)
    if config is None:
        raise HTTPException(status_code=404, detail="Config não encontrada")
    if config.kind == "workflow":
        raise HTTPException(
            status_code=422,
            detail="Workflow não tem guardrails: simule no agente da etapa",
        )
    version_id = body.version_id or config.draft_version_id or config.current_version_id
    version = config_repo.get_version(version_id) if version_id else None
    if version is None or version.config_id != config_id:
        raise HTTPException(status_code=404, detail="Versão não encontrada")
    payload = ConfigPayload.model_validate(version.payload)
    if body.guardrails is not None:
        payload.guardrails = body.guardrails
    payload.guardrails = for_payload(instance_floor(), payload)
    return config, version, payload


def _classifier_models(payload: ConfigPayload, stage: Stage) -> tuple[str, ...]:
    """Modelos que a simulação pode chamar neste ponto de entrada."""
    guardrails = payload.guardrails
    models: list[str | None] = []
    for settings in parts(guardrails):
        if settings is None:
            continue
        rule = settings.output.classifier if stage == "output" else settings.classifier
        models.append(rule.model_id if rule is not None else None)
    if stage == "tool_result" and (payload.mcp_servers or payload.knowledge):
        # sem classificador configurado, o resultado externo é julgado pelo modelo do agente
        models.append(payload.model_id)
    return tuple(dict.fromkeys(model_id for model_id in models if model_id))


def _check_budgets(config: AgentConfig, actor: str, model_ids: tuple[str, ...]) -> None:
    """Os mesmos orçamentos com bloqueio do run: a simulação com modelo também gasta."""
    limit = budget.hard_limit(config)
    try:
        if limit is not None:
            guard = budget.BudgetGuardrail(config.id, limit, model_ids=model_ids)
            guard.check_spend(budget.cached_spend(config.id))
        caller_budget.check_subject(actor, model_ids)
        instance_budget.check_cached_hard_stop(model_ids)
    except InputCheckError as exc:
        raise HTTPException(status_code=409, detail=exc.message) from exc


@router.post("/{config_id}/guardrails/simulate", response_model=SimulationResponse)
async def simulate_guardrails(
    config_id: UUID, body: SimulationInput, session: SessionDep, request: Request
) -> SimulationResponse:
    """O que cada regra faria com o texto, sem chamar o agente nem gravar o texto.

    A trilha de auditoria leva só o ponto de entrada e se houve chamada de modelo.
    """
    actor = str(getattr(request.state, "user_id", None) or "panel")
    note(request, stage=body.stage, external_checks=body.external_checks)
    limiter = getattr(request.app.state, "rate_limiter", None)
    if limiter is not None:
        await run_in_threadpool(
            limiter.check, f"guardrail-simulate:{actor}", SIMULATIONS_PER_MINUTE
        )
    config, version, payload = await run_in_threadpool(_tested_payload, session, config_id, body)
    version_id = version.id
    if body.external_checks:
        await run_in_threadpool(
            _check_budgets, config, actor, _classifier_models(payload, body.stage)
        )
    # devolve a conexão ao pool antes das chamadas ao provedor, que levam segundos
    await asyncio.to_thread(session.close)
    rules = await simulate(
        payload, config_id, actor, body.stage, body.text, external_checks=body.external_checks
    )
    return SimulationResponse(
        version_id=version_id,
        rules=[
            SimulatedRuleResponse(
                rule=result.rule,
                mode=result.mode,
                outcome=result.outcome,
                detail=result.detail,
                excerpt=result.excerpt,
            )
            for result in rules
        ],
    )


class BlockReviewInput(BaseModel):
    # vazio desfaz a revisão
    verdict: BlockVerdict | None


class BlockReviewResponse(BaseModel):
    run_id: str
    verdict: BlockVerdict | None


@router.put("/{config_id}/runs/{run_id}/block-review", response_model=BlockReviewResponse)
def review_block(
    config_id: UUID, run_id: str, body: BlockReviewInput, session: SessionDep, request: Request
) -> BlockReviewResponse:
    """Marca o bloqueio como certo ou indevido; o indevido pode virar caso de teste.

    Quem revisa precisa poder ler a conversa: sem ela o veredito seria um palpite. Quem
    decidiu e quando ficam na trilha de auditoria.
    """
    run: AgentRun | None = RunRepository(session).get_by_run_id(config_id, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Execução não encontrada")
    if not sees_conversation(request, run.user_id):
        raise HTTPException(status_code=403, detail="Só quem teve a conversa ou um admin")
    if not reviewable(run):
        raise HTTPException(status_code=422, detail="A execução não foi barrada por guardrail")
    note(request, rule=run.blocked_by, before=run.block_review, after=body.verdict)
    run.block_review = body.verdict
    session.commit()
    return BlockReviewResponse(run_id=run_id, verdict=body.verdict)
