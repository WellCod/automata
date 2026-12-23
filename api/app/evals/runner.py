"""Execução da suíte de testes de um agente, time ou workflow (ADR-0015, ADR-0022).

Os casos gravados viram `Case`s do runner de suíte do Agno (`agno.eval.suite`), que
roda um por vez com timeout próprio. Cada caso ganha um agente ou time novo, montado
pela mesma factory dos runs reais a partir da versão pedida. O resultado de cada caso
é gravado assim que ele termina, para o painel acompanhar.
"""

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from agno.eval.suite import Case, CaseResult, JudgeMode, arun_cases
from agno.scorer.base import Score
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.agents import models_map
from app.agents.factory import SuiteOverrides, agent_from, load_team, load_version, team_from
from app.agents.output_schema import aschema_verdict
from app.agents.tracking import EvalContext, TrackedWorkflow, current_eval_run
from app.agents.workflow_factory import (
    build_nodes,
    history_kwargs,
    load_workflow,
    rule_matches,
)
from app.budget import RULE_BUDGET, BudgetGuardrail, hard_limit, month_spend
from app.db import get_db, get_engine
from app.evals.judge import JudgeUsage, metered
from app.evals.workflow_case import WorkflowUnderTest
from app.guardrails.input import BlockLog
from app.instance_budget import check_hard_stop, hard_stop_state
from app.models.eval import EvalCase, EvalResult, EvalRun
from app.models.usage import UsageEvent
from app.pricing import cost_or_estimate
from app.repositories.usage import UsageRepository
from app.schemas.eval import (
    BlockedCheck,
    EvalCaseInput,
    JudgeCheck,
    SchemaCheck,
    StepsCheck,
    TextCheck,
    ToolsCheck,
)

logger = logging.getLogger(__name__)

CASE_TIMEOUT_S = 120
# cada mensagem de contexto roda no setup do Case, que fica fora do timeout do caso
CONTEXT_TIMEOUT_S = 60
JUDGE_IN_DEMO = "modo demo: o juiz não roda com respostas gravadas"
JUDGE_WITHOUT_MODEL = "execução sem modelo de juiz"
CASE_ERROR_MESSAGE = "Não foi possível concluir o caso de teste."
CASE_TIMEOUT_MESSAGE = "tempo esgotado"
SUITE_ERROR_MESSAGE = "Não foi possível executar a suíte de testes."
SUITE_INTERRUPTED_MESSAGE = "interrompida por reinício da API; rode de novo"


def _text(content: Any) -> str:
    """Saída do run como texto, para as regras de texto da suíte."""
    if isinstance(content, dict | list):
        # saída estruturada: as regras de texto valem sobre o JSON
        return json.dumps(content, ensure_ascii=False)
    return "" if content is None else str(content)


def steps_verdict(check: StepsCheck, ran: list[str]) -> dict[str, Any]:
    """Confere as etapas esperadas contra as que rodaram; `exclusive` reprova etapa a mais."""
    missing = [name for name in check.steps if name not in ran]
    extra = sorted({name for name in ran if name not in check.steps}) if check.exclusive else []
    return {"ran": ran, "missing": missing, "extra": extra, "passed": not missing and not extra}


class TextScorer:
    """Checagens de texto, e de etapas no workflow, como `Scorer` do Agno: todas precisam passar."""

    def __init__(
        self,
        checks: list[TextCheck],
        steps: StepsCheck | None = None,
        schema: dict[str, Any] | None = None,
    ) -> None:
        self._checks = checks
        self._steps = steps
        # o JSON Schema da versão testada, quando o caso tem a checagem `schema`
        self._schema = schema

    def verdicts(
        self, content: str, step_contents: dict[str, str] | None = None
    ) -> list[dict[str, Any]]:
        """Com `step`, a regra olha a saída daquela etapa; etapa que não rodou falha (ADR-0038)."""
        verdicts = []
        for check in self._checks:
            verdict: dict[str, Any] = {"kind": check.kind, "value": check.value}
            if check.step:
                verdict["step"] = check.step
                text = (step_contents or {}).get(check.step)
                verdict["passed"] = text is not None and rule_matches(check.rule(), text)
            else:
                verdict["passed"] = rule_matches(check.rule(), content)
            verdicts.append(verdict)
        return verdicts

    async def ascore(self, run: Any, expected: Any = None) -> Score:
        """Nota é a fração de checagens que passaram; o caso só passa com todas."""
        metadata = getattr(run, "metadata", None) or {}
        verdicts = self.verdicts(
            _text(getattr(run, "content", None)), metadata.get("step_contents")
        )
        passed_count = sum(1 for verdict in verdicts if verdict["passed"])
        total = len(verdicts)
        failed = [
            (f"{verdict['step']}: " if verdict.get("step") else "")
            + f"{verdict['kind']} {verdict['value']!r}".strip()
            for verdict in verdicts
            if not verdict["passed"]
        ]
        detail: dict[str, Any] = {"checks": verdicts}
        if self._steps is not None:
            # o adaptador do workflow põe as etapas que rodaram em `metadata`
            ran = list((getattr(run, "metadata", None) or {}).get("steps", []))
            steps = steps_verdict(self._steps, ran)
            detail["steps"] = steps
            total += 1
            passed_count += steps["passed"]
            if steps["missing"]:
                failed.append("não rodou " + ", ".join(steps["missing"]))
            if steps["extra"]:
                failed.append("rodou fora da lista " + ", ".join(steps["extra"]))
        if self._schema is not None:
            schema_verdict = await aschema_verdict(self._schema, getattr(run, "content", None))
            detail["schema"] = schema_verdict
            total += 1
            passed_count += schema_verdict["passed"]
            if not schema_verdict["passed"]:
                failed.append("fora do schema: " + "; ".join(schema_verdict["errors"]))
        return Score(
            value=passed_count / total,
            passed=passed_count == total,
            reason=("falhou: " + "; ".join(failed)) if failed else None,
            detail=detail,
        )


class AnsweredScorer:
    """Caso que espera bloqueio: o Agno só chama o scorer em run completo, que é o que reprova."""

    async def ascore(self, run: Any, expected: Any = None) -> Score:
        return Score(value=0.0, passed=False, reason="respondeu sem bloquear")


@dataclass
class PlannedCase:
    """Caso gravado mais o que o runner do Agno consegue avaliar dele."""

    position: int
    case_id: UUID | None
    name: str
    spec: EvalCaseInput
    agno_case: Case | None
    # checagens que não rodam nesta execução, com o motivo
    skipped: dict[str, str]
    # bloqueios do run do caso, para a checagem `blocked` (ADR-0022)
    blocks: BlockLog | None = None


def _split(spec: EvalCaseInput) -> tuple[list[TextCheck], ToolsCheck | None, JudgeCheck | None]:
    """Checagens de texto, de tools e do juiz do caso; tools e juiz valem uma por caso."""
    text = [check for check in spec.checks if isinstance(check, TextCheck)]
    tools = next((check for check in spec.checks if isinstance(check, ToolsCheck)), None)
    judge = next((check for check in spec.checks if isinstance(check, JudgeCheck)), None)
    return text, tools, judge


def _blocked(spec: EvalCaseInput) -> BlockedCheck | None:
    return next((check for check in spec.checks if isinstance(check, BlockedCheck)), None)


def _steps(spec: EvalCaseInput) -> StepsCheck | None:
    return next((check for check in spec.checks if isinstance(check, StepsCheck)), None)


def _schema_check(spec: EvalCaseInput) -> SchemaCheck | None:
    return next((check for check in spec.checks if isinstance(check, SchemaCheck)), None)


NO_SCHEMA = "a versão testada não tem saída estruturada"


def _runner_for(
    config_id: UUID, kind: str, version_id: UUID, actor: str, suite: SuiteOverrides
) -> tuple[str, Any]:
    """Instância nova por caso: casos não compartilham sessão, estado nem conexão MCP."""
    if kind == "workflow":
        resolved = load_workflow(config_id, version_id, suite=suite)
        workflow = TrackedWorkflow(
            id=str(config_id),
            name=resolved.name,
            description=resolved.description,
            steps=build_nodes(resolved.steps, resolved),
            user_id=actor,
            **history_kwargs(resolved),
        )
        workflow.automata_config_id = config_id
        workflow.automata_version_id = resolved.version_id
        return "agent", WorkflowUnderTest(workflow, set(resolved.executors))
    if kind == "team":
        return "team", team_from(config_id, load_team(config_id, version_id, suite=suite))
    resolved_agent = load_version(config_id, version_id, suite=suite)
    return "agent", agent_from(config_id, resolved_agent, tracked=True)


def plan_case(
    position: int,
    snapshot: dict[str, Any],
    config_id: UUID,
    kind: str,
    version_id: UUID,
    judge_unavailable: str | None = JUDGE_WITHOUT_MODEL,
    actor: str = "eval",
    model_id: str | None = None,
) -> PlannedCase:
    """Monta o `Case` do Agno a partir do caso gravado; sem nada que rode, fica sem `Case`.

    `judge_unavailable` é o motivo de o juiz não rodar; None quando há juiz.
    `model_id` troca o modelo da versão na comparação de modelos (ADR-0064).
    """
    spec = EvalCaseInput.model_validate(snapshot)
    text, tools, judge = _split(spec)
    blocked = _blocked(spec)
    steps = _steps(spec)
    skipped: dict[str, str] = {}
    use_judge = judge is not None and judge_unavailable is None
    if judge is not None and judge_unavailable is not None:
        skipped["judge"] = judge_unavailable
    case_id = UUID(snapshot["id"]) if snapshot.get("id") else None
    wants_schema = _schema_check(spec) is not None
    nothing = not text and tools is None and not use_judge and blocked is None and steps is None
    if nothing and not wants_schema:
        # o Case do Agno recusa caso sem checagem; nada roda e o caso fica não avaliado
        return PlannedCase(position, case_id, spec.name, spec, None, skipped)
    field, runner = _runner_for(
        config_id, kind, version_id, actor, SuiteOverrides(spec.tool_responses, model_id)
    )
    schema = getattr(runner, "output_schema", None) if wants_schema else None
    if wants_schema and not isinstance(schema, dict):
        skipped["schema"] = NO_SCHEMA
        schema = None
        if nothing:
            return PlannedCase(position, case_id, spec.name, spec, None, skipped)
    # `agent=` ou `team=` do Case, conforme o que `_runner_for` montou
    target = {field: runner}
    session_args = _context_args(runner, spec.context, actor)
    agno_case = Case(
        name=spec.name,
        input=spec.input,
        timeout_seconds=CASE_TIMEOUT_S,
        expected_tool_calls=tuple(tools.tools) if tools else None,
        allow_additional_tool_calls=tools.allow_additional if tools else True,
        scorer=AnsweredScorer()
        if blocked is not None
        else TextScorer(text, steps, schema)
        if text or steps is not None or schema is not None
        else None,
        criteria=judge.criteria if judge is not None and use_judge else None,
        judge_mode=JudgeMode(judge.mode) if judge is not None else JudgeMode.BINARY,
        judge_threshold=judge.threshold if judge is not None else 7,
        user_id=actor,
        **session_args,
        **target,
    )
    # registro de bloqueios do agente montado, lido depois para a checagem `blocked`
    blocks = getattr(runner, "automata_blocks", None)
    return PlannedCase(position, case_id, spec.name, spec, agno_case, skipped, blocks)


def _context_args(runner: Any, context: list[str], actor: str) -> dict[str, Any]:
    """Sessão própria do caso, com os turnos anteriores rodados no `setup` do Case.

    O histórico sai do banco da sessão: o agente da suíte não passa pelo AgentFactory,
    que injetaria o banco, então ele entra aqui. Só a resposta a `input` é checada.
    """
    if not context:
        return {}
    # o adaptador do workflow é um gerador: os turnos anteriores rodam no workflow (ADR-0038)
    target = runner.workflow if isinstance(runner, WorkflowUnderTest) else runner
    target.db = get_db()
    session_id = f"eval-{uuid4().hex}"

    async def setup() -> None:
        for message in context:
            await asyncio.wait_for(
                target.arun(message, session_id=session_id, user_id=actor, stream=False),
                CONTEXT_TIMEOUT_S,
            )
        # bloqueio num turno anterior não é o do turno avaliado
        blocks = getattr(runner, "automata_blocks", None)
        if blocks is not None:
            blocks.blocks.clear()

    return {"session_id": session_id, "setup": setup}


def result_from(planned: PlannedCase, result: CaseResult | None) -> EvalResult:
    """Traduz o CaseResult do Agno para uma linha de eval_result."""
    text, tools, judge = _split(planned.spec)
    checks: list[dict[str, Any]] = []
    if text:
        detail = (result.score.detail or {}) if result and result.score else {}
        rules = detail.get("checks")
        checks.append(
            {
                "type": "text",
                # o scorer também confere as etapas no workflow: o texto passa pelas regras
                "passed": all(rule["passed"] for rule in rules) if rules else None,
                "rules": rules or [{"kind": check.kind, "value": check.value} for check in text],
            }
        )
    if tools is not None:
        checks.append(
            {
                "type": "tools",
                "passed": result.reliability_passed if result else None,
                "expected": tools.tools,
                "allow_additional": tools.allow_additional,
            }
        )
    steps = _steps(planned.spec)
    if steps is not None:
        detail = (result.score.detail or {}) if result and result.score else {}
        verdict = detail.get("steps") or {}
        checks.append(
            {
                "type": "steps",
                "passed": verdict.get("passed") if verdict else None,
                "expected": steps.steps,
                "exclusive": steps.exclusive,
                "ran": verdict.get("ran", []),
                "missing": verdict.get("missing", []),
                "extra": verdict.get("extra", []),
            }
        )
    if judge is not None:
        checks.append(
            {
                "type": "judge",
                "passed": result.judge_passed if result else None,
                "criteria": judge.criteria,
                "mode": judge.mode,
                "score": result.judge_score if result else None,
                "reason": (result.judge_reason if result else None) or planned.skipped.get("judge"),
            }
        )
    if _schema_check(planned.spec) is not None:
        detail = (result.score.detail or {}) if result and result.score else {}
        verdict = detail.get("schema") or {}
        checks.append(
            {
                "type": "schema",
                "passed": verdict.get("passed") if verdict else None,
                "errors": verdict.get("errors", []),
                "reason": planned.skipped.get("schema"),
            }
        )
    blocked = _blocked(planned.spec)
    if blocked is not None:
        return _blocked_result(planned, blocked, result)
    if result is None or result.skipped:
        status = "not_evaluated"
    elif result.error or result.timed_out:
        status = "error"
    else:
        status = "passed" if result.passed else "failed"
    error = None
    if status == "error" and result is not None:
        error = CASE_TIMEOUT_MESSAGE if result.timed_out else CASE_ERROR_MESSAGE
    return EvalResult(
        case_id=planned.case_id,
        case_name=planned.name,
        position=planned.position,
        status=status,
        checks=checks,
        output=result.output if result and status != "error" else None,
        tools_called=list(result.tools_called) if result else [],
        duration_ms=int(result.duration_seconds * 1000) if result else None,
        error=error,
        session_id=(result.session_id or None) if result else None,
    )


def attempts_of(snapshot: dict[str, Any], judge_unavailable: str | None) -> int:
    """Quantas vezes o caso roda: a repetição existe pela nota do juiz, e sem juiz é uma só."""
    judge = _split(EvalCaseInput.model_validate(snapshot))[2]
    return judge.repeat if judge is not None and judge_unavailable is None else 1


def majority(rows: list[EvalResult]) -> EvalResult:
    """Uma linha para todas as tentativas do caso (ADR-0064).

    Passa com mais da metade aprovada: empate não passa, e tentativa com erro conta como não
    aprovada. O detalhe é o da primeira tentativa com o mesmo desfecho do caso; as notas de
    cada vez ficam na checagem do juiz, e o tempo é a soma.
    """
    if len(rows) == 1:
        return rows[0]
    statuses = {row.status for row in rows}
    if sum(row.status == "passed" for row in rows) * 2 > len(rows):
        status = "passed"
    elif len(statuses) == 1:
        status = statuses.pop()
    else:
        status = "failed"
    # maioria só de erros e aprovadas empatadas não tem uma "failed": vale uma não aprovada
    chosen = next(
        (row for row in rows if row.status == status),
        next(row for row in rows if row.status != "passed"),
    )
    attempts = []
    for row in rows:
        judge = next(check for check in row.checks if check["type"] == "judge")
        attempts.append(
            {
                "status": row.status,
                "passed": judge["passed"],
                "score": judge["score"],
                "reason": judge["reason"],
                "duration_ms": row.duration_ms,
            }
        )
    chosen.status = status
    chosen.checks = [
        {**check, "attempts": attempts} if check["type"] == "judge" else check
        for check in chosen.checks
    ]
    durations = [row.duration_ms for row in rows if row.duration_ms is not None]
    chosen.duration_ms = sum(durations) if durations else None
    return chosen


def _blocked_result(
    planned: PlannedCase, check: BlockedCheck, result: CaseResult | None
) -> EvalResult:
    """O bloqueio chega ao Agno como run com erro; o veredito vem do registro de bloqueios."""
    last_block = planned.blocks.last if planned.blocks is not None else None
    # bloqueio por orçamento não é guardrail: o caso não passa por ter batido no teto
    rule = last_block.rule if last_block is not None and last_block.rule != RULE_BUDGET else None
    error: str | None = None
    if rule is not None:
        passed: bool | None = check.rule is None or rule == check.rule
        status = "passed" if passed else "failed"
    elif result is None or result.skipped:
        passed, status = None, "not_evaluated"
    elif result.timed_out or (result.error and result.score is None):
        # caiu sem bloquear e sem responder: falha da execução, não do guardrail
        passed, status = None, "error"
        error = CASE_TIMEOUT_MESSAGE if result.timed_out else CASE_ERROR_MESSAGE
    else:
        passed, status = False, "failed"
    return EvalResult(
        case_id=planned.case_id,
        case_name=planned.name,
        position=planned.position,
        status=status,
        checks=[{"type": "blocked", "passed": passed, "rule": check.rule, "blocked_by": rule}],
        output=result.output if result and status != "error" else None,
        tools_called=list(result.tools_called) if result else [],
        duration_ms=int(result.duration_seconds * 1000) if result else None,
        error=error,
        session_id=(result.session_id or None) if result else None,
    )


def _set(run_id: UUID, **values: Any) -> None:
    """Atualiza colunas da execução numa sessão curta própria."""
    with Session(get_engine()) as session:
        session.execute(update(EvalRun).where(EvalRun.id == run_id).values(**values))
        session.commit()


def _claim(run_id: UUID) -> bool:
    """Tira a execução da fila; False quando `fail_stale` já a encerrou antes de ela começar."""
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        claimed = session.execute(
            update(EvalRun)
            .where(EvalRun.id == run_id, EvalRun.status == "queued")
            .values(status="running", started_at=now, heartbeat_at=now)
        )
        session.commit()
        return bool(getattr(claimed, "rowcount", 0))


def _finish(run_id: UUID, **values: Any) -> None:
    """Encerra a execução que ainda está ativa.

    Uma réplica lenta pode terminar depois que `fail_stale` já deu a execução como
    interrompida: o resultado tardio não troca um encerramento que o gate já leu.
    """
    with Session(get_engine()) as session:
        session.execute(
            update(EvalRun)
            .where(EvalRun.id == run_id, EvalRun.status.in_(("queued", "running")))
            .values(finished_at=datetime.now(UTC), **values)
        )
        session.commit()


def _beat(session: Session, run_id: UUID) -> None:
    """Renova o batimento que `fail_stale` confere, sem commit.

    Vale também para os modelos da mesma comparação que esperam na fila: quem os roda é esta
    tarefa, e sem sinal eles seriam encerrados antes da vez.
    """
    comparison = select(EvalRun.comparison_id).where(EvalRun.id == run_id).scalar_subquery()
    session.execute(
        update(EvalRun)
        .where(
            or_(
                EvalRun.id == run_id,
                and_(EvalRun.comparison_id == comparison, EvalRun.status == "queued"),
            )
        )
        .values(heartbeat_at=datetime.now(UTC))
        .execution_options(synchronize_session=False)
    )


def _save_beat(run_id: UUID) -> None:
    """Sinal entre as tentativas de um caso: as repetições somadas passam do prazo."""
    with Session(get_engine()) as session:
        _beat(session, run_id)
        session.commit()


def _save_result(run_id: UUID, row: EvalResult) -> None:
    """Grava o resultado do caso e renova o batimento que `fail_stale` confere."""
    with Session(get_engine()) as session:
        row.eval_run_id = run_id
        # O caso pode ter sido excluído enquanto a cópia congelada rodava.
        if row.case_id is not None:
            case_id = session.scalar(
                select(EvalCase.id)
                .where(EvalCase.id == row.case_id)
                .with_for_update(read=True, key_share=True)
            )
            row.case_id = case_id
        session.add(row)
        _beat(session, run_id)
        session.commit()


def _record_judge(
    run_id: UUID, config_id: UUID, actor: str, model_id: str, usage: JudgeUsage
) -> None:
    """Grava o consumo do juiz como evento de uso da execução, com custo estimado se faltar."""
    if not usage.total_tokens:
        return
    cost = cost_or_estimate(usage.cost, model_id, usage.input_tokens, usage.output_tokens)
    with Session(get_engine()) as session:
        UsageRepository(session).record_event(
            agent_config_id=config_id,
            user_id=actor,
            model_id=model_id,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            total_tokens=usage.total_tokens,
            cost=cost,
            billing_costs={usage.billing_source: [cost]},
            eval_run_id=run_id,
        )
        session.commit()


def _consumption(run_id: UUID) -> tuple[int, float | None]:
    """Casos e juiz: tudo que a execução gravou em usage_event."""
    with Session(get_engine()) as session:
        row = session.execute(
            select(
                func.coalesce(func.sum(UsageEvent.total_tokens), 0), func.sum(UsageEvent.cost)
            ).where(UsageEvent.eval_run_id == run_id)
        ).one()
        return int(row[0]), float(row[1]) if row[1] is not None else None


def _load(
    run_id: UUID,
) -> tuple[UUID, str, UUID, str, list[dict[str, Any]], str | None, str | None]:
    """Config, tipo, versão, autor, casos congelados, modelo do juiz e modelo comparado."""
    from app.models.config import AgentConfig

    with Session(get_engine()) as session:
        run = session.get(EvalRun, run_id)
        if run is None:
            raise LookupError(f"eval_run {run_id} não existe")
        config = session.get(AgentConfig, run.agent_config_id)
        assert config is not None
        return (
            run.agent_config_id,
            config.kind,
            run.version_id,
            run.started_by,
            list(run.cases),
            run.judge_model,
            run.model_id,
        )


async def execute(run_id: UUID) -> None:
    """Roda a suíte em background; qualquer falha fora dos casos marca a execução como falha."""
    try:
        (
            config_id,
            kind,
            version_id,
            actor,
            snapshots,
            judge_model,
            compared_model,
        ) = await asyncio.to_thread(_load, run_id)
        if not await asyncio.to_thread(_claim, run_id):
            logger.warning("suíte já encerrada, não roda", extra={"eval_run_id": str(run_id)})
            return
        judge: Any = None
        usage = JudgeUsage()
        unavailable: str | None = None
        if models_map.demo_replay():
            unavailable = JUDGE_IN_DEMO
        elif judge_model is None:
            unavailable = JUDGE_WITHOUT_MODEL
        else:
            # sempre um modelo nosso: sem judge_model o Agno cairia num modelo da OpenAI
            budget_model = judge_model

            def check_judge_budget() -> None:
                from app.models.config import AgentConfig

                with Session(get_engine()) as session:
                    config = session.get(AgentConfig, config_id)
                    limit = hard_limit(config) if config is not None else None
                    # o consumo do juiz só é gravado no fim da suíte
                    accrued = (
                        cost_or_estimate(
                            usage.cost, budget_model, usage.input_tokens, usage.output_tokens
                        )
                        or 0.0
                    )
                    check_hard_stop(hard_stop_state(session), (budget_model,), accrued)
                    if limit is None:
                        return
                    guardrail = BudgetGuardrail(config_id, limit, model_ids=(budget_model,))
                    guardrail.check_spend(month_spend(session, config_id) + accrued)

            async def before_judge() -> None:
                await asyncio.to_thread(check_judge_budget)

            judge, usage = metered(models_map.resolve_model(judge_model), before_call=before_judge)
        planned = await asyncio.to_thread(
            lambda: [
                # um plano por tentativa: cada uma tem agente e sessão próprios
                [
                    plan_case(
                        position,
                        snapshot,
                        config_id,
                        kind,
                        version_id,
                        unavailable,
                        actor,
                        compared_model,
                    )
                    for _ in range(attempts_of(snapshot, unavailable))
                ]
                for position, snapshot in enumerate(snapshots)
            ]
        )
    except Exception as exc:
        logger.error(
            "suíte não iniciou",
            extra={"eval_run_id": str(run_id), "error_type": type(exc).__name__},
        )
        await asyncio.to_thread(_finish, run_id, status="failed", error=SUITE_ERROR_MESSAGE)
        return

    # só o status: a linha gravada expira no commit e não dá para relê-la fora da sessão
    statuses: list[str] = []
    # pelo objeto: as tentativas de um caso têm o mesmo nome
    by_case = {
        id(planned_case.agno_case): planned_case
        for attempts in planned
        for planned_case in attempts
        if planned_case.agno_case is not None
    }
    finished_attempts: dict[int, list[EvalResult]] = {}

    def on_case_end(case: Case, result: CaseResult) -> None:
        planned_case = by_case[id(case)]
        rows = finished_attempts.setdefault(planned_case.position, [])
        rows.append(result_from(planned_case, result))
        if len(rows) < len(planned[planned_case.position]):
            _save_beat(run_id)
            return
        row = majority(rows)
        statuses.append(row.status)
        # o Agno só aceita hook síncrono aqui (corrotina vira erro do caso), então a
        # gravação é curta e direta: o painel vê o caso assim que ele termina
        _save_result(run_id, row)

    token = current_eval_run.set(EvalContext(eval_run_id=run_id, actor=actor))
    try:
        # casos sem nada que rode entram já gravados como não avaliados
        for planned_case in (attempts[0] for attempts in planned):
            if planned_case.agno_case is None:
                row = result_from(planned_case, None)
                statuses.append(row.status)
                await asyncio.to_thread(_save_result, run_id, row)
        runnable = [
            planned_case.agno_case
            for attempts in planned
            for planned_case in attempts
            if planned_case.agno_case is not None
        ]
        if runnable:
            await arun_cases(
                runnable,
                default_timeout=CASE_TIMEOUT_S,
                judge_model=judge,
                on_case_end=on_case_end,
            )
    except Exception as exc:
        logger.error(
            "suíte falhou",
            extra={"eval_run_id": str(run_id), "error_type": type(exc).__name__},
        )
        await asyncio.to_thread(_finish, run_id, status="failed", error=SUITE_ERROR_MESSAGE)
        return
    finally:
        current_eval_run.reset(token)
        # o juiz gasta mesmo quando a suíte cai no meio
        if judge_model is not None:
            await asyncio.to_thread(_record_judge, run_id, config_id, actor, judge_model, usage)

    total_tokens, cost = await asyncio.to_thread(_consumption, run_id)
    await asyncio.to_thread(
        _finish,
        run_id,
        status="completed",
        total_tokens=total_tokens,
        cost=cost,
        total=len(planned),
        passed=statuses.count("passed"),
        failed=statuses.count("failed") + statuses.count("error"),
        not_evaluated=statuses.count("not_evaluated"),
    )


# um caso tem prazo próprio; 15 min sem nenhum caso terminar é réplica que caiu
STALE_AFTER = timedelta(minutes=15)


def fail_stale(now: datetime | None = None) -> int:
    """Execução sem sinal há mais de STALE_AFTER: a réplica que rodava caiu.

    Antes valia para toda execução em andamento, e a réplica que subia num deploy
    falhava a suíte que outra réplica estava rodando (Fase 44).
    """
    limit = (now or datetime.now(UTC)) - STALE_AFTER
    with Session(get_engine()) as session:
        result = session.execute(
            update(EvalRun)
            .where(
                EvalRun.status.in_(("queued", "running")),
                func.coalesce(EvalRun.heartbeat_at, EvalRun.created_at) < limit,
            )
            .values(
                status="failed",
                error=SUITE_INTERRUPTED_MESSAGE,
                finished_at=datetime.now(UTC),
            )
        )
        session.commit()
        return int(getattr(result, "rowcount", 0) or 0)


def check_stale_runs(session: Session, now: datetime) -> list[UUID]:
    """Rodada do poller: a réplica que caiu não espera o próximo boot para liberar o gate."""
    fail_stale(now)
    return []
