"""Workflow por request a partir da versão publicada (ADR-0014).

A árvore do payload vira Step, Parallel, Condition e Loop do Agno, montados do
zero a cada request: uma instância nova de agente ou time por etapa (ramos
paralelos não podem compartilhar estado nem conexão MCP) e o user_id do run,
que o Agno não repassa às etapas por conta própria.
"""

import asyncio
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from agno.db.base import AsyncBaseDb, BaseDb
from agno.exceptions import RunCancelledException
from agno.factory.utils import FactoryValidationError, RequestContext
from agno.workflow import Condition, Loop, OnError, Parallel, Router, Step, StepInput, StepOutput
from agno.workflow.factory import WorkflowFactory
from agno.workflow.step import UnresolvableCallableError
from agno.workflow.types import HumanReview, OnReject, OnTimeout, StepType
from agno.workflow.workflow import STEP_TYPE_MAPPING
from fastapi import HTTPException

from app.agents.factory import (
    FactoryInput,
    ResolvedTeam,
    ResolvedVersion,
    SuiteOverrides,
    agent_from,
    bind_session,
    load_team,
    load_version,
    requested_version,
    team_from,
)
from app.agents.paused_version import is_continue, paused_versions
from app.agents.tracking import RunTracking, TrackedWorkflow
from app.budget import RULE_BUDGET, budget_model_ids
from app.schemas.config import ConfigPayload
from app.schemas.workflow import (
    STEP_REF,
    ConditionNode,
    LoopNode,
    ParallelNode,
    RouterNode,
    StepNode,
    StepReview,
    WorkflowNode,
    WorkflowRule,
)
from app.settings import demo_replay
from app.workflow_budget import WorkflowBudget, current_workflow_budget


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def rule_matches(rule: WorkflowRule, text: str) -> bool:
    """Regra própria no lugar de CEL: sem pacote extra e sem `False` silencioso."""
    # comparação sem diferença de caixa e sem espaço nas pontas, dos dois lados
    normalized_text = text.strip().casefold()
    normalized_value = rule.value.strip().casefold()
    if rule.kind == "always":
        return True
    if rule.kind == "contains":
        return normalized_value in normalized_text
    if rule.kind == "not_contains":
        return normalized_value not in normalized_text
    if rule.kind == "starts_with":
        return normalized_text.startswith(normalized_value)
    if rule.kind == "empty":
        return normalized_text == ""
    # "not_empty"
    return normalized_text != ""


def condition_evaluator(rule: WorkflowRule) -> Any:
    """`evaluator` da Condition do Agno a partir da regra do payload."""

    def evaluate(step_input: StepInput) -> bool:
        if rule.source == "input":
            return rule_matches(rule, _text(step_input.input))
        # conteúdo mais profundo da última etapa: depois de um paralelo ou condição o
        # previous_step_content do Agno é a frase-resumo do container, não a resposta
        previous = step_input.get_last_step_content() or step_input.previous_step_content
        return rule_matches(rule, _text(previous))

    return evaluate


def _deepest(output: StepOutput) -> str:
    """Texto da última etapa folha: paralelo, condição e laço guardam as filhas em `steps`."""
    if output.steps:
        return _deepest(output.steps[-1])
    return _text(output.content)


def loop_end_condition(rule: WorkflowRule) -> Any:
    """`end_condition` do Loop do Agno: a regra aplicada à saída da última volta."""

    def done(outputs: list[StepOutput]) -> bool:
        return bool(outputs) and rule_matches(rule, _deepest(outputs[-1]))

    return done


@dataclass
class ResolvedStep:
    """Etapa com a versão do agente ou do time que a executa."""

    node: StepNode
    agent: ResolvedVersion | None = None
    team: ResolvedTeam | None = None

    def payloads(self) -> list[ConfigPayload]:
        """Versões que podem chamar modelo nesta etapa: o agente, ou o líder e os membros."""
        if self.agent is not None:
            return [self.agent.payload]
        if self.team is None:
            return []
        return [self.team.leader.payload, *(member.payload for _, member in self.team.members)]


@dataclass
class ResolvedWorkflow:
    """Versão do workflow com a árvore de etapas e o executor de cada uma."""

    name: str
    description: str
    steps: list[WorkflowNode]
    # resolução por etapa: a mesma config em duas etapas ganha instâncias separadas
    executors: dict[str, ResolvedStep]
    history_runs: int = 0
    version_id: UUID | None = None
    # teto do mês e os modelos que as etapas podem chamar (ADR-0065)
    budget_limit_usd: float | None = None
    model_ids: tuple[str, ...] = ()


def history_kwargs(resolved: ResolvedWorkflow) -> dict[str, Any]:
    """Histórico do workflow nas etapas (ADR-0038); desligado, o padrão do Agno."""
    if not resolved.history_runs:
        return {}
    return {"add_workflow_history_to_steps": True, "num_history_runs": resolved.history_runs}


def load_workflow(
    config_id: UUID, version_id: UUID | None, *, suite: SuiteOverrides | None = None
) -> ResolvedWorkflow:
    """Versão do workflow e a de cada agente ou time das etapas, lidas de uma vez."""
    resolved = load_version(config_id, version_id)
    workflow = resolved.payload.workflow
    if workflow is None:
        raise FactoryValidationError(f"Config {config_id} não é um workflow")
    from app.schemas.workflow import step_nodes

    step_suite = suite.for_members() if suite else None
    executors: dict[str, ResolvedStep] = {}
    for node in step_nodes(workflow.steps):
        if node.agent_id is not None:
            executors[node.name] = ResolvedStep(
                node, agent=load_version(node.agent_id, node.version_id, suite=step_suite)
            )
        elif node.team_id is not None:
            executors[node.name] = ResolvedStep(
                node, team=load_team(node.team_id, node.version_id, suite=step_suite)
            )
    return ResolvedWorkflow(
        resolved.name,
        resolved.description,
        workflow.steps,
        executors,
        workflow.history_runs,
        version_id=resolved.version_id,
        budget_limit_usd=resolved.budget_limit_usd,
        model_ids=budget_model_ids(*(p for step in executors.values() for p in step.payloads())),
    )


def track_workflow(
    workflow: TrackedWorkflow, config_id: UUID, resolved: ResolvedWorkflow
) -> TrackedWorkflow:
    """Liga o registro do run e o orçamento ao workflow montado."""
    workflow.automata_config_id = config_id
    workflow.automata_version_id = resolved.version_id
    if resolved.budget_limit_usd is not None:
        workflow.automata_budget = WorkflowBudget(
            # no replay da demo nenhum modelo é chamado, então não há preço a exigir
            config_id,
            resolved.budget_limit_usd,
            () if demo_replay() else resolved.model_ids,
        )
    return workflow


def _find(outputs: dict[str, StepOutput] | None, name: str) -> StepOutput | None:
    """Saída de uma etapa pelo nome, também dentro de paralelo, condição, laço e roteador."""
    return _find_latest(list((outputs or {}).values()), name)


def _find_latest(outputs: list[StepOutput], name: str) -> StepOutput | None:
    # de trás para a frente: o laço guarda todas as voltas, e vale a mais recente
    for output in reversed(outputs):
        if output.step_name == name:
            return output
        nested = _find_latest(output.steps or [], name)
        if nested is not None:
            return nested
    return None


_PLACEHOLDER = re.compile(r"\{entrada\}|\{anterior\}|" + STEP_REF.pattern)


def render_input(
    mode: str, template: str | None, message: Any, outputs: dict[str, StepOutput] | None
) -> Any:
    """Entrada da etapa (ADR-0038); `previous` fica com a montagem do Agno."""
    if mode == "original":
        return message
    previous = _deepest(list(outputs.values())[-1]) if outputs else ""

    original_input = _text(message)

    def fill(match: re.Match[str]) -> str:
        """Troca um marcador pelo texto; etapa citada que não rodou vira vazio."""
        if match.group(0) == "{entrada}":
            return original_input
        if match.group(0) == "{anterior}":
            return previous
        referenced_output = _find(outputs, match.group(1).strip())
        return _deepest(referenced_output) if referenced_output else ""

    # uma passada só: o texto que entra não é relido, e o `{anterior}` digitado pelo
    # usuário chega literal (Fase 43)
    return _PLACEHOLDER.sub(fill, template or "")


class StepStopsWorkflow(UnresolvableCallableError):
    """Etapa "se falhar, para o fluxo" falhou dentro de um contêiner.

    Condição, roteador e paralelo do Agno engolem a exceção da etapa e seguem como
    sucesso. A única que todos repassam, com stream e sem, é a que esta classe estende.
    """


def _previous_content(step_input: StepInput) -> Any:
    """Resposta que já existia antes do nó, para ele repassar quando não produz nada."""
    return step_input.get_last_step_content() or step_input.previous_step_content


class FlowStep(Step):
    """Etapa que cumpre o `on_error` do payload em qualquer nível da árvore.

    "Segue" repassa a resposta anterior: o Agno poria "Step X failed" como entrada da
    próxima etapa ou como resposta ao usuário.
    """

    def __init__(self, *args: Any, nested: bool, stops_on_error: bool, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.nested = nested
        self.stops_on_error = stops_on_error

    def _after_failure(self, error: Exception, step_input: StepInput) -> StepOutput:
        """Saída da etapa que falhou e segue, ou a exceção que para o fluxo."""
        if not self.stops_on_error:
            return StepOutput(
                step_name=self.name,
                step_id=self.step_id,
                content=_previous_content(step_input),
                success=False,
                error=str(error),
            )
        if self.nested:
            raise StepStopsWorkflow(str(error)) from error
        raise error

    async def _check_budget(self) -> None:
        """Para o fluxo antes da etapa quando o gasto do mês chegou ao teto (ADR-0065).

        Toda etapa passa por aqui, em laço, ramo paralelo e retomada. O erro é o que todos os
        contêineres repassam: "se falhar, segue" não vale para orçamento.
        """
        budget = current_workflow_budget.get()
        if budget is not None and await budget.blocks(self.name):
            raise StepStopsWorkflow(RULE_BUDGET)

    async def aexecute(self, step_input: StepInput, *args: Any, **kwargs: Any) -> StepOutput:
        await self._check_budget()
        try:
            return await super().aexecute(step_input, *args, **kwargs)
        except RunCancelledException, UnresolvableCallableError:
            raise
        except Exception as error:
            return self._after_failure(error, step_input)

    async def aexecute_stream(
        self, step_input: StepInput, *args: Any, **kwargs: Any
    ) -> AsyncIterator[Any]:
        await self._check_budget()
        try:
            async for event in super().aexecute_stream(step_input, *args, **kwargs):
                yield event
        except RunCancelledException, UnresolvableCallableError:
            raise
        except Exception as error:
            yield self._after_failure(error, step_input)


def _keep_previous_answer(output: StepOutput, step_input: StepInput) -> StepOutput:
    """Desvio em que nenhuma etapa rodou repassa a resposta anterior.

    Sem stream, o Agno devolve um texto interno em inglês ("not met - skipped"), que
    chegava ao usuário e à próxima etapa; com stream, não devolve nada.
    """
    if not output.steps and not output.is_paused:
        output.content = _previous_content(step_input)
    return output


class FlowCondition(Condition):
    async def aexecute(self, step_input: StepInput, *args: Any, **kwargs: Any) -> StepOutput:
        output = await super().aexecute(step_input, *args, **kwargs)
        return _keep_previous_answer(output, step_input)


class FlowRouter(Router):
    async def aexecute(self, step_input: StepInput, *args: Any, **kwargs: Any) -> StepOutput:
        output = await super().aexecute(step_input, *args, **kwargs)
        return _keep_previous_answer(output, step_input)


class MappedStep(FlowStep):
    """Etapa que escolhe o que o agente recebe, no lugar da saída anterior."""

    def __init__(self, *args: Any, input_mode: str, template: str | None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.input_mode = input_mode
        self.template = template

    # o Step do Agno manda ao agente a saída mais funda da etapa anterior, ou a mensagem
    # original quando não há etapa anterior; aqui quem decide é o modo da etapa
    def _prepare_message(
        self, message: Any, previous_step_outputs: dict[str, StepOutput] | None = None
    ) -> Any:
        return render_input(self.input_mode, self.template, message, previous_step_outputs)


# o Agno descreve as etapas pelo tipo exato (STEP_TYPE_MAPPING[type(step)]): sem isto a
# subclasse quebra ao montar os dados do workflow
STEP_TYPE_MAPPING[FlowStep] = StepType.STEP
STEP_TYPE_MAPPING[MappedStep] = StepType.STEP
STEP_TYPE_MAPPING[FlowCondition] = StepType.CONDITION
STEP_TYPE_MAPPING[FlowRouter] = StepType.ROUTER


def router_selector(routes: list[tuple[WorkflowRule, str]], default: str | None) -> Any:
    """`selector` do Router do Agno: a primeira rota cuja regra bate escolhe a etapa."""

    def select(step_input: StepInput) -> Any:
        previous = step_input.get_last_step_content() or step_input.previous_step_content
        for rule, step_name in routes:
            checked_text = step_input.input if rule.source == "input" else previous
            if rule_matches(rule, _text(checked_text)):
                return step_name
        # nenhum caminho: o padrão, ou nada roda e a saída anterior segue
        return default if default else []

    return select


def _step(resolved: ResolvedStep, *, nested: bool) -> Step:
    """Step do Agno com uma instância nova do agente ou do time, que grava o próprio run.

    `nested` diz se a etapa está dentro de paralelo, condição, laço ou roteador.
    """
    node = resolved.node
    if resolved.agent is not None:
        assert node.agent_id is not None
        executor: RunTracking = agent_from(node.agent_id, resolved.agent, tracked=True)  # type: ignore[assignment]
        executor_kwargs = {"agent": executor}
    else:
        assert node.team_id is not None and resolved.team is not None
        executor = team_from(node.team_id, resolved.team)
        executor_kwargs = {"team": executor}
    # erro ou bloqueio na etapa vira exceção: on_error e max_retries do Agno passam a valer
    executor.automata_raise_on_error = True
    if node.input != "previous":
        return MappedStep(
            name=node.name,
            max_retries=node.max_retries,
            human_review=human_review_for(node),
            input_mode=node.input,
            template=node.template,
            nested=nested,
            stops_on_error=node.on_error == "stop",
            **executor_kwargs,
        )
    return FlowStep(
        name=node.name,
        nested=nested,
        stops_on_error=node.on_error == "stop",
        max_retries=node.max_retries,
        human_review=human_review_for(node),
        **executor_kwargs,
    )


# refazer na recusa: até 3 vezes, como o max_retries da etapa
REVIEW_RETRIES = 3


def human_review_for(node: StepNode) -> HumanReview:
    """HumanReview da etapa: o `on_error` sempre, e a revisão antes ou depois quando há.

    No Agno 3 o `on_error` da etapa mora no HumanReview, por isso ele sai mesmo sem revisão.
    """
    on_error = OnError.fail if node.on_error == "stop" else OnError.skip
    review: StepReview | None = node.review
    if review is None:
        return HumanReview(on_error=on_error)
    message = review.message.strip() or None
    return HumanReview(
        requires_confirmation=review.when == "before",
        confirmation_message=message if review.when == "before" else None,
        requires_output_review=review.when == "after",
        output_review_message=message if review.when == "after" else None,
        on_reject=OnReject(review.on_reject),
        on_error=on_error,
        max_retries=REVIEW_RETRIES,
        timeout=review.timeout_hours * 3600 if review.timeout_hours else None,
        on_timeout=OnTimeout.cancel,
    )


def loop_review_for(node: LoopNode) -> HumanReview | None:
    """Revisão ao fim de cada volta (ADR-0028): recusar sempre pede outra volta."""
    if node.review is None:
        return None
    hours = node.review.timeout_hours
    return HumanReview(
        requires_iteration_review=True,
        iteration_review_message=node.review.message.strip() or None,
        on_reject=OnReject.retry,
        timeout=hours * 3600 if hours else None,
        on_timeout=OnTimeout.cancel,
    )


def build_nodes(
    nodes: list[WorkflowNode], resolved: ResolvedWorkflow, *, nested: bool = False
) -> list[Any]:
    """Converte a árvore do payload nos nós do Agno, recursivamente."""
    built: list[Any] = []
    for node in nodes:
        if isinstance(node, StepNode):
            built.append(_step(resolved.executors[node.name], nested=nested))
        elif isinstance(node, ParallelNode):
            branches: list[Any] = [
                _step(resolved.executors[branch.name], nested=True) for branch in node.branches
            ]
            built.append(Parallel(*branches, name=node.name))
        elif isinstance(node, ConditionNode):
            built.append(
                FlowCondition(
                    name=node.name,
                    evaluator=condition_evaluator(node.rule),
                    steps=build_nodes(node.steps, resolved, nested=True),
                    else_steps=build_nodes(node.else_steps, resolved, nested=True) or None,
                )
            )
        elif isinstance(node, RouterNode):
            # o caminho padrão também precisa estar entre as escolhas do Router
            route_steps = [route.step for route in node.routes] + (
                [node.default] if node.default else []
            )
            built.append(
                FlowRouter(
                    name=node.name,
                    choices=[
                        _step(resolved.executors[route_step.name], nested=True)
                        for route_step in route_steps
                    ],
                    selector=router_selector(
                        [(route.rule, route.step.name) for route in node.routes],
                        node.default.name if node.default else None,
                    ),
                )
            )
        elif isinstance(node, LoopNode):
            built.append(
                Loop(
                    name=node.name,
                    steps=build_nodes(node.steps, resolved, nested=True),
                    max_iterations=node.max_iterations,
                    end_condition=loop_end_condition(node.until) if node.until else None,
                    human_review=loop_review_for(node),
                )
            )
    return built


def workflow_from(
    config_id: UUID, resolved: ResolvedWorkflow, user_id: str | None
) -> TrackedWorkflow:
    """Workflow com instâncias novas dos executores, que grava o próprio run."""
    workflow = TrackedWorkflow(
        id=str(config_id),
        name=resolved.name,
        description=resolved.description,
        steps=build_nodes(resolved.steps, resolved),
        # sem isso as etapas rodam com o user_id da instância (None) e viram anônimas
        user_id=user_id,
        **history_kwargs(resolved),
    )
    return track_workflow(workflow, config_id, resolved)


def make_workflow_factory(config_id: UUID, db: BaseDb | AsyncBaseDb) -> WorkflowFactory:
    """Workflow por request, montado do zero a partir da versão vigente ou da pedida."""

    async def build(ctx: RequestContext) -> TrackedWorkflow:
        if is_continue(ctx):
            paused = await paused_versions(ctx, config_id)
            if paused is None:
                raise HTTPException(status_code=404, detail="Execução pausada não encontrada")
            version_id = paused.version_id
        else:
            version_id = requested_version(ctx)
        # as etapas gravam na mesma sessão: o vínculo do titular vale para elas também
        await bind_session(ctx)
        resolved = await asyncio.to_thread(load_workflow, config_id, version_id)
        return workflow_from(config_id, resolved, ctx.user_id)

    return WorkflowFactory(
        id=str(config_id),
        db=db,
        factory=build,
        input_schema=FactoryInput,
    )
