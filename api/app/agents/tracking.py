"""Registro de execução e consumo por run.

Post-hooks do Agno só rodam quando o run termina bem: erro e cancelamento
nunca chegavam ao agent_run. TrackedAgent e TrackedTeam envolvem
arun/acontinue_run e gravam o desfecho real (status, duração, erro, tokens)
numa transação só, fora do event loop.

Em time, só o run do time é gravado, com o consumo do líder somado ao dos membros. O
run do time no Agno não soma os membros (só a sessão soma), então cada membro anota o
próprio consumo no `MemberUsage` e o tracking soma ao gravar. Gravar os membros como runs
próprios duplicaria o custo no analytics (ADR-0011).
"""

import asyncio
import contextlib
import logging
import re
from collections.abc import AsyncIterator, Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Any
from uuid import UUID, uuid4

from agno.agent import Agent
from agno.run import RunContext
from agno.run.agent import RunContentEvent, RunErrorEvent, RunOutput
from agno.run.base import RunStatus
from agno.run.team import RunContentEvent as TeamRunContentEvent
from agno.run.team import RunErrorEvent as TeamRunErrorEvent
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowErrorEvent, WorkflowRunOutput
from agno.team import Team
from agno.tools.mcp import MCPTools
from agno.workflow import Workflow
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import run_guard
from app.agents.member_usage import MemberTotals, MemberUsage
from app.agents.run_cost import COST_LIMIT_MESSAGE, STOP_RUN_COST
from app.agents.run_usage import InterruptedUsage, metrics_dict, metrics_since
from app.billing_source import BillingCosts, merge_billing_costs
from app.continue_guard import (
    APPROVAL_KEPT,
    MISMATCH,
    claim_approvals,
    refuse_undecided,
    requirement_origin,
)
from app.db import get_engine
from app.guardrails.input import BlockLog
from app.knowledge.gaps import KnowledgeLog, UsedSource, save_gaps, save_sources
from app.logging_config import request_id_var
from app.mcp.client import McpUnavailable, connect_strict
from app.member_shares import add_costs
from app.pricing import answered_by, billing_costs, run_cost
from app.privacy import EXECUTION_ERROR
from app.repositories.run import RunRepository
from app.repositories.usage import UsageRepository
from app.spend_scope import attribution, current_share_link, current_workflow_config
from app.workflow_budget import WorkflowBudget, current_workflow_budget

logger = logging.getLogger(__name__)

_STATUS = {
    RunStatus.completed: "success",
    RunStatus.error: "error",
    RunStatus.cancelled: "cancelled",
    RunStatus.paused: "paused",
}

_ERROR_EVENTS = {"RunError", "TeamRunError"}
_CANCELLED_EVENTS = {"RunCancelled", "TeamRunCancelled"}
_PAUSED_EVENTS = {"RunPaused", "TeamRunPaused"}

_WORKFLOW_END_EVENTS = {
    "WorkflowCompleted": "success",
    "WorkflowError": "error",
    "WorkflowCancelled": "cancelled",
    "WorkflowPaused": "paused",
    # no stream em primeiro plano o WorkflowPaused é montado pela rota do AgentOS depois do
    # gerador (Agno 3.1.8): aqui só passa a pausa da etapa, sem os requisitos
    "StepPaused": "paused",
    "StepOutputReview": "paused",
    "StepExecutorPaused": "paused",
    "ConditionPaused": "paused",
    "RouterPaused": "paused",
}

AnyOutput = RunOutput | TeamRunOutput
_OUTPUT_TYPES = (RunOutput, TeamRunOutput)


@dataclass
class RunRecord:
    """Desfecho de um run, gravado em agent_run e, com tokens, em usage_event."""

    agent_config_id: UUID
    model_id: str
    user_id: str
    run_id: str | None
    status: str
    duration_ms: int
    error: str | None = None
    error_type: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost: float | None = None
    billing_costs: BillingCosts | None = None
    session_id: str | None = None
    pending_tools: list[dict[str, Any]] | None = None
    blocked_by: str | None = None
    block_detail: dict[str, Any] | None = None
    parent_run_id: str | None = None
    eval_run_id: UUID | None = None
    pending_steps: list[dict[str, Any]] | None = None
    screened_tools: list[dict[str, Any]] | None = None
    observed_by: list[str] | None = None
    observed_detail: list[dict[str, Any]] | None = None
    stop_reason: str | None = None
    version_id: UUID | None = None
    # consumo de cada membro, só em run de time (ADR-0065)
    member_usage: list[dict[str, Any]] | None = None
    # de quem é o gasto além do agente; no registro porque o run cancelado é gravado numa
    # thread que não herda o contexto
    person_key: str | None = None
    workflow_config_id: UUID | None = None
    # link de teste em que o visitante falou (ADR-0059)
    share_link_id: UUID | None = None
    # canal em que a pessoa falou, para o teto do chat do site (ADR-0060)
    channel_id: UUID | None = None
    # documentos usados e perguntas que as bases não responderam (ADR-0054)
    sources: list[UsedSource] = field(default_factory=list)
    gaps: list[tuple[UUID, str]] = field(default_factory=list)


# run do workflow em andamento; etapas (inclusive ramos paralelos, que copiam o contexto)
# gravam esse id como pai
current_workflow_run: ContextVar[str | None] = ContextVar("current_workflow_run", default=None)


@dataclass(frozen=True)
class EvalContext:
    """Execução da suíte a que o run pertence."""

    eval_run_id: UUID
    # o runner de suíte do Agno não passa user_id: o run fica com quem disparou a suíte
    actor: str


# suíte de testes em andamento (ADR-0015): o run sai das métricas de conversa
current_eval_run: ContextVar[EvalContext | None] = ContextVar("current_eval_run", default=None)


def _error_request_id() -> str | None:
    """Correlaciona IDs UUID sem copiar identificadores arbitrários de cabeçalho."""
    request_id = request_id_var.get()
    try:
        return request_id if str(UUID(request_id)) == request_id.lower() else None
    except ValueError:
        return None


def persist(record: RunRecord) -> None:
    """Grava o run, o consumo e o evento do webhook numa transação só.

    Síncrono: roda fora do event loop.
    """
    # importado aqui: `app.outbound` depende de módulos que importam este
    from app import outbound

    has_delivery = False
    with Session(get_engine()) as session:
        RunRepository(session).upsert(
            agent_config_id=record.agent_config_id,
            user_id=record.user_id,
            run_id=record.run_id,
            status=record.status,
            duration_ms=record.duration_ms,
            error=EXECUTION_ERROR if record.status == "error" else record.error,
            error_type=record.error_type
            if record.status == "error"
            and record.error_type
            and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", record.error_type)
            else None,
            error_request_id=_error_request_id() if record.status == "error" else None,
            session_id=record.session_id,
            pending_tools=record.pending_tools,
            blocked_by=record.blocked_by,
            block_detail=record.block_detail,
            parent_run_id=record.parent_run_id,
            eval_run_id=record.eval_run_id,
            share_link_id=record.share_link_id,
            pending_steps=record.pending_steps,
            screened_tools=record.screened_tools,
            observed_by=record.observed_by,
            observed_detail=record.observed_detail,
            stop_reason=record.stop_reason,
            version_id=record.version_id,
            member_usage=record.member_usage,
        )
        if record.total_tokens:
            UsageRepository(session).record_event(
                agent_config_id=record.agent_config_id,
                user_id=record.user_id,
                run_id=record.run_id,
                model_id=record.model_id,
                input_tokens=record.input_tokens,
                output_tokens=record.output_tokens,
                total_tokens=record.total_tokens,
                cost=record.cost,
                billing_costs=record.billing_costs,
                period=datetime.now(UTC).strftime("%Y%m"),
                eval_run_id=record.eval_run_id,
                person_key=record.person_key,
                workflow_config_id=record.workflow_config_id,
                share_link_id=record.share_link_id,
                channel_id=record.channel_id,
            )
        if record.run_id and record.sources:
            try:
                with session.begin_nested():
                    save_sources(session, record.run_id, record.agent_config_id, record.sources)
            except Exception as exc:
                # sem a versão dos documentos, o run e o custo continuam valendo
                logger.warning(
                    "documentos do run não gravados", extra={"error_type": type(exc).__name__}
                )
        with outbound.guarded(session, "run"):
            has_delivery = outbound.emit_run(
                session,
                config_id=record.agent_config_id,
                user_id=record.user_id,
                run_id=record.run_id,
                session_id=record.session_id,
                status=record.status,
                parent_run_id=record.parent_run_id,
                eval_run_id=record.eval_run_id,
            )
        session.commit()
    if has_delivery:
        outbound.wake()


def _persist_all(record: RunRecord) -> None:
    """Run e lacunas na mesma thread, quando já não dá para aguardar a gravação."""
    persist(record)
    if record.run_id and record.gaps:
        save_gaps(record.run_id, record.agent_config_id, record.gaps)


@dataclass(frozen=True)
class ApprovalPolicies:
    """Políticas de aprovação do run, já em JSON: a do componente e, em time, as dos membros."""

    own: dict[str, Any] | None
    members: dict[str, dict[str, Any]] = field(default_factory=dict)

    def for_member(self, member_id: str | None) -> dict[str, Any] | None:
        """A do líder vale para o time todo; sem ela, a do membro não se perde no time."""
        return self.own or self.members.get(member_id or "")


def _pending_tools(
    output: AnyOutput | None,
    member_versions: dict[str, str] | None = None,
    timeout_hours: int | None = None,
    approvers: ApprovalPolicies | None = None,
) -> list[dict[str, Any]] | None:
    """Tools que pausaram o run aguardando confirmação humana, inclusive as de membro.

    A tool do membro não está em `output.tools`: o time só traz o requisito dela, com o
    membro e o run em que parou. Esses dados vão junto em `requirement`, porque o Agno
    precisa deles para devolver a decisão ao membro certo. `member_versions` acompanha a
    pendência de um time para a retomada montar os membros como estavam, e `timeout_hours`
    vira o prazo da decisão (ADR-0049). `approvers` diz quem decide (ADR-0050): fica gravado
    aqui para a pendência seguir a política de quando pausou.
    """
    if output is None or output.status != RunStatus.paused:
        return None
    pending: list[dict[str, Any]] = []
    own_calls: set[str | None] = set()
    for requirement in output.requirements or []:
        tool = requirement.tool_execution
        if requirement.member_run_id is None and tool is not None:
            own_calls.add(tool.tool_call_id)
        if tool is None or not tool.requires_confirmation or tool.confirmed is not None:
            continue
        pending.append({**tool.to_dict(), "requirement": requirement_origin(requirement)})
    pending += [
        tool.to_dict()
        for tool in output.tools or []
        if tool.requires_confirmation
        and tool.confirmed is None
        and tool.tool_call_id not in own_calls
    ]
    now = datetime.now(UTC)
    stamps: dict[str, Any] = {"paused_at": now.isoformat()}
    if timeout_hours is not None:
        stamps["timeout_at"] = (now + timedelta(hours=timeout_hours)).isoformat()
    if member_versions:
        stamps["member_versions"] = member_versions
    stamped: list[dict[str, Any]] = []
    for call in pending:
        member_id = (call.get("requirement") or {}).get("member_agent_id")
        policy = approvers.for_member(member_id) if approvers is not None else None
        stamped.append({**call, **stamps, **({"approvers": policy} if policy else {})})
    return stamped or None


def _status_of(output: AnyOutput | None, last_event: str | None) -> str:
    """Status do run pela saída do Agno ou, sem ela, pelo último evento do stream."""
    if output is not None and output.status in _STATUS:
        return _STATUS[output.status]
    if last_event in _ERROR_EVENTS:
        return "error"
    if last_event in _CANCELLED_EVENTS:
        return "cancelled"
    if last_event in _PAUSED_EVENTS:
        return "paused"
    return "success"


class StepFailed(RuntimeError):
    """Etapa de workflow terminou em erro ou bloqueio (ADR-0014)."""


class RunTracking:
    """Registro de run e conexão estrita de MCP, comum a agente e time.

    Mixin: vem antes de Agent/Team na herança, e `super().arun` cai no Agno.
    """

    automata_config_id: UUID | None = None
    # versão que respondeu (ADR-0040)
    automata_version_id: UUID | None = None
    # versão de cada membro neste run, por id do config; só o time tem
    automata_member_versions: dict[str, str] | None = None
    # prazo da aprovação de tool; em time, o do líder vale também para as dos membros
    automata_approval_timeout_hours: int | None = None
    automata_approvers: ApprovalPolicies | None = None
    automata_model_id: str = ""
    # buscas do agente ou, em time, as do líder e de cada membro
    automata_knowledge: tuple[KnowledgeLog, ...] = ()
    # preenchido pelos guardrails de entrada da factory
    automata_blocks: BlockLog | None = None
    # só no time: consumo anotado pelos membros, somado ao do líder ao gravar o run
    automata_member_usage: MemberUsage | None = None
    # consumo do run que não chega ao fim; a factory liga o gancho que o alimenta
    automata_interrupted: InterruptedUsage | None = None
    # métricas do run retomado no momento da pausa: já foram gravadas
    automata_resumed_from: dict[str, Any] | None = None
    # só no agente: saída do run retomado, com as métricas que o Agno segue somando
    automata_resumed_run: RunOutput | None = None
    # em etapa de workflow: erro ou bloqueio vira exceção, para o on_error do Agno valer
    automata_raise_on_error: bool = False
    tools: Any
    id: Any
    name: Any
    _mcp_tools_initialized_on_run: Any

    def arun(self, *args: Any, **kwargs: Any) -> Any:
        if self.automata_config_id is not None:
            # id definido aqui: cancelado sem stream, o run não devolve o que o Agno geraria
            kwargs["run_id"] = kwargs.get("run_id") or str(uuid4())
        if self.automata_blocks is not None:
            # a etapa de workflow roda com a mesma instância em cada volta e tentativa
            self.automata_blocks.clear()
        result = super().arun(*args, **kwargs)  # type: ignore[misc]
        return self._track(result, kwargs)

    def acontinue_run(self, *args: Any, **kwargs: Any) -> Any:
        """Retoma o run; com decisão humana, só depois de conferi-la e consumi-la.

        A ordem importa: primeiro conecta os servidores MCP, depois consome a aprovação e
        só então chama o Agno. Servidor fora do ar não gasta a decisão, porque nada rodou.
        Depois de consumida ela não volta, mesmo com falha: a tool pode ter executado.
        """
        resume = super().acontinue_run  # type: ignore[misc]
        config_id = self.automata_config_id
        given = kwargs.get("run_response") or (args[0] if args else None)
        if config_id is None or (given is not None and not kwargs.get("requirements")):
            self.automata_resumed_from = metrics_dict(getattr(given, "metrics", None))
            return self._track(resume(*args, **kwargs), kwargs)
        run_id = kwargs.get("run_id") or getattr(given, "run_id", None)

        async def decided() -> Any:
            """Consome a decisão e devolve o run retomado pelo Agno, ainda sem rodar."""
            paused = given
            if not run_id:
                raise HTTPException(status_code=409, detail=MISMATCH)
            if paused is None:
                paused = await self.aget_run_output(  # type: ignore[attr-defined]
                    run_id=run_id,
                    session_id=kwargs.get("session_id"),
                    user_id=kwargs.get("user_id"),
                )
            if paused is None:
                raise HTTPException(status_code=409, detail=MISMATCH)
            kwargs["requirements"] = await asyncio.to_thread(
                claim_approvals,
                run_id,
                config_id,
                kwargs["requirements"],
                paused.requirements or [],
            )
            self.automata_resumed_from = metrics_dict(getattr(paused, "metrics", None))
            return resume(*args, **kwargs)

        async def resumed() -> Any:
            """Saída ou stream já registrado, pronto para ser aguardado ou iterado."""
            if not kwargs.get("requirements"):
                if run_id and not (kwargs.get("fork") or kwargs.get("regenerate")):
                    await asyncio.to_thread(refuse_undecided, run_id, config_id)
                return self._track(resume(*args, **kwargs), kwargs)
            if kwargs.get("background"):
                # o Agno roda em outra task e conecta lá: a conexão daqui não serviria
                return self._track(await decided(), kwargs)
            members = await self._connect_mcp()
            try:
                result = await decided()
            except BaseException:
                # o Agno não chegou a rodar, então ninguém fecharia estas conexões
                await _close_all([*self._mcp_tools(), *members])
                self._mcp_tools_initialized_on_run.clear()
                raise
            return self._track(result, kwargs, members)

        async def finish() -> Any:
            try:
                tracked = await resumed()
            except McpUnavailable as exc:
                raise HTTPException(status_code=424, detail=APPROVAL_KEPT) from exc
            return await tracked

        async def stream() -> AsyncIterator[Any]:
            try:
                tracked = await resumed()
            except McpUnavailable:
                # sem registro: o run segue pausado, com a mesma pendência
                yield self._error_event(self._error_output(kwargs, APPROVAL_KEPT), APPROVAL_KEPT)
                return
            async for event in tracked:
                yield event

        streaming = kwargs.get("stream")
        if streaming is None:
            streaming = getattr(self, "stream", False)
        return stream() if streaming else finish()

    def _track(
        self, result: Any, kwargs: dict[str, Any], members: list[MCPTools] | None = None
    ) -> Any:
        """Envolve a corrotina ou o stream devolvido pelo Agno com o registro do run.

        Componente montado fora da factory (sem config) e run em background, que o Agno
        devolve na hora e a fila executa depois, passam sem registro aqui. `members` vem
        preenchido quando quem chamou já conectou os servidores MCP.
        """
        if self.automata_config_id is None or kwargs.get("background"):
            return result
        evaluation = current_eval_run.get()
        subjects = run_guard.subjects_of(
            kwargs.get("user_id") or (evaluation.actor if evaluation else None),
            kwargs.get("session_id"),
        )
        run_id = kwargs.get("run_id") or str(uuid4())
        if asyncio.iscoroutine(result):
            tracked = self._track_output(result, kwargs, members)
            return run_guard.guarded_output(result, tracked, subjects, run_id)

        def refusal(message: str) -> Any:
            return self._error_event(self._error_output(kwargs, message), message)

        stream = self._track_stream(result, kwargs, members)
        return run_guard.guarded_stream(result, stream, subjects, run_id, refusal)

    def _mcp_tools(self) -> list[MCPTools]:
        """Tools MCP do próprio componente."""
        tools = self.tools if isinstance(self.tools, list) else []
        return [tool for tool in tools if isinstance(tool, MCPTools)]

    def _member_mcp_tools(self) -> list[MCPTools]:
        """Tools MCP dos membros; só o time tem."""
        return []

    async def _connect_mcp(self) -> list[MCPTools]:
        """Conecta os servidores MCP antes do run, falhando alto (ADR-0010).

        Roda na mesma task que o run do Agno. As tools do próprio componente
        entram em _mcp_tools_initialized_on_run, e o Agno as fecha no finally
        do run. As dos membros de time ficam abertas entre delegações e são
        devolvidas para o wrapper fechar ao fim, na mesma task.
        """
        connected: list[MCPTools] = []
        own = self._mcp_tools()
        try:
            for server_tools in [*own, *self._member_mcp_tools()]:
                await connect_strict(
                    server_tools, server_tools.tool_name_prefix or server_tools.name
                )
                connected.append(server_tools)
        except McpUnavailable:
            await _close_all(connected)
            raise
        self._mcp_tools_initialized_on_run.extend(
            server_tools for server_tools in connected if server_tools in own
        )
        return [server_tools for server_tools in connected if server_tools not in own]

    def _is_own_event(self, event: Any) -> bool:
        """Se o evento do stream é do componente, e não de um membro do time."""
        return True

    def _error_output(self, kwargs: dict[str, Any], message: str) -> AnyOutput:
        """Saída de erro montada à mão quando o MCP falha e o Agno nem chega a rodar."""
        raise NotImplementedError

    def _error_event(self, failed: AnyOutput, message: str) -> Any:
        """Evento de erro equivalente a `_error_output`, para o stream."""
        raise NotImplementedError

    async def _track_output(
        self, coro: Any, kwargs: dict[str, Any], members: list[MCPTools] | None = None
    ) -> Any:
        """Run sem stream: aguarda a saída e grava o desfecho, inclusive erro e cancelamento."""
        start = monotonic()
        try:
            if members is None:
                members = await self._connect_mcp()
        except McpUnavailable as exc:
            coro.close()
            output = self._error_output(kwargs, EXECUTION_ERROR)
            record = self._record(
                kwargs,
                start,
                output,
                output.run_id,
                "error",
                EXECUTION_ERROR,
                error_type=type(exc).__name__,
            )
            await self._save(record)
            self._fail_step(record)
            return output
        try:
            output = await coro
        except asyncio.CancelledError:
            self._schedule(
                self._record(kwargs, start, None, kwargs.get("run_id"), "cancelled", None)
            )
            raise
        except Exception as exc:
            await self._save(
                self._record(
                    kwargs,
                    start,
                    None,
                    kwargs.get("run_id"),
                    "error",
                    EXECUTION_ERROR,
                    error_type=type(exc).__name__,
                )
            )
            raise
        finally:
            await _close_all(members)
        if isinstance(output, _OUTPUT_TYPES) and self._stopped_by_cost() and not output.content:
            # o Agno não chama o modelo depois do StopAgentRun: a resposta viria vazia
            output.content = COST_LIMIT_MESSAGE
        if isinstance(output, _OUTPUT_TYPES):
            record = self._record(
                kwargs,
                start,
                output,
                output.run_id,
                None,
                None,
                error_type=getattr(output, "error_type", None),
            )
            await self._save(record)
            self._fail_step(record)
        return output

    async def _track_stream(
        self,
        stream: AsyncIterator[Any],
        kwargs: dict[str, Any],
        members: list[MCPTools] | None = None,
    ) -> Any:
        """Run em stream: repassa cada evento e grava o desfecho quando o stream acaba."""
        start = monotonic()
        run_id: str | None = kwargs.get("run_id")
        session_id: str | None = kwargs.get("session_id")
        last_event: str | None = None
        error_type: str | None = None
        output: AnyOutput | None = None
        try:
            if members is None:
                members = await self._connect_mcp()
        except McpUnavailable as exc:
            await stream.aclose()  # type: ignore[attr-defined]
            failed = self._error_output(kwargs, EXECUTION_ERROR)
            yield self._error_event(failed, EXECUTION_ERROR)
            record = self._record(
                kwargs,
                start,
                failed,
                failed.run_id,
                "error",
                EXECUTION_ERROR,
                error_type=type(exc).__name__,
            )
            await self._save(record)
            self._fail_step(record)
            return
        try:
            async for event in stream:
                # eventos de membro chegam no mesmo stream; o id e o desfecho são os do componente
                if self._is_own_event(event):
                    run_id = getattr(event, "run_id", None) or run_id
                    session_id = getattr(event, "session_id", None) or session_id
                    last_event = getattr(event, "event", None) or last_event
                    if last_event in _ERROR_EVENTS:
                        error_type = getattr(event, "error_type", None)
                if isinstance(event, _OUTPUT_TYPES):
                    output = event
                elif self.automata_interrupted is not None:
                    self.automata_interrupted.saw(event)
                yield event
        except asyncio.CancelledError, GeneratorExit:
            self._schedule(self._record(kwargs, start, output, run_id, "cancelled", None))
            raise
        except Exception as exc:
            await self._save(
                self._record(
                    kwargs,
                    start,
                    output,
                    run_id,
                    "error",
                    EXECUTION_ERROR,
                    error_type=type(exc).__name__,
                )
            )
            raise
        finally:
            await _close_all(members)
        # stream sem o RunOutput no fim: a saída vem do que o Agno gravou na sessão
        if output is None and run_id and session_id:
            try:
                output = await self.aget_run_output(  # type: ignore[attr-defined]
                    run_id=run_id, session_id=session_id
                )
            except Exception:
                logger.warning("run sem saída persistida", extra={"run_id": run_id})
        if self._stopped_by_cost() and run_id:
            yield self._notice_event(run_id, session_id, COST_LIMIT_MESSAGE)
        status = _status_of(output, last_event)
        record = self._record(kwargs, start, output, run_id, status, None, error_type=error_type)
        await self._save(record)
        self._fail_step(record)

    def _stopped_by_cost(self) -> bool:
        """Se o teto de custo (ADR-0031) parou este run."""
        blocks = self.automata_blocks
        return blocks is not None and blocks.stop_reason == STOP_RUN_COST

    def _notice_event(self, run_id: str, session_id: str | None, message: str) -> Any:
        """Evento de conteúdo com um aviso do app, no formato do componente."""
        raise NotImplementedError

    def _fail_step(self, record: RunRecord) -> None:
        """Em etapa de workflow, relança erro ou bloqueio como `StepFailed`."""
        # No Agno, etapa cujo agente falha segue e passa o erro como entrada da próxima
        if self.automata_raise_on_error and record.status in ("error", "blocked"):
            raise StepFailed(record.error or record.status)

    def _record(
        self,
        kwargs: dict[str, Any],
        start: float,
        output: AnyOutput | None,
        run_id: str | None,
        status: str | None,
        error: str | None,
        *,
        error_type: str | None = None,
    ) -> RunRecord:
        """Monta o registro do run; `status` None deixa o status sair da saída do Agno."""
        assert self.automata_config_id is not None
        final_status = status or _status_of(output, None)
        block = self.automata_blocks.last if self.automata_blocks is not None else None
        if final_status == "error" and block is not None:
            # guardrail barrou: não é falha do agente e não entra na taxa de erro
            final_status, error = "blocked", block.message
        if final_status == "error":
            error = EXECUTION_ERROR
        # o que as regras em observação teriam barrado (ADR-0063), à parte do bloqueio
        observed = self.automata_blocks.observed if self.automata_blocks is not None else []
        metrics = metrics_dict(output.metrics) if output is not None else {}
        before = self.automata_resumed_from
        self.automata_resumed_from = None
        if before:
            metrics = metrics_since(metrics, before)
        duration = metrics.get("duration")
        evaluation = current_eval_run.get()
        # no time, as métricas do run são só do líder: os membros entram pelo que anotaram
        members = MemberTotals()
        member_usage: list[dict[str, Any]] | None = None
        if self.automata_member_usage is not None:
            members = self.automata_member_usage.totals()
            member_usage = self.automata_member_usage.by_member() or None
            self.automata_member_usage.clear()
        if self.automata_interrupted is not None:
            if final_status == "cancelled" or output is None:
                counted = self.automata_interrupted.metrics(
                    estimate_pending=final_status == "cancelled",
                    resumed_run=self.automata_resumed_run,
                    before=before,
                )
                known = int(metrics.get("total_tokens") or 0) + members.total_tokens
                if int(counted.get("total_tokens") or 0) > known:
                    # já soma líder e membros
                    metrics, members = counted, MemberTotals()
            self.automata_interrupted.clear()
        sources: list[UsedSource] = []
        gaps: list[tuple[UUID, str]] = []
        for log in self.automata_knowledge:
            used, missed = log.drain()
            sources += used
            gaps += missed
        if evaluation is not None or current_share_link.get() is not None:
            # a pergunta da suíte e a de quem testa pelo link não dizem o que falta na base
            sources, gaps = [], []
        leader_cost = run_cost(metrics, self.automata_model_id)
        by_source = billing_costs(metrics, self.automata_model_id, leader_cost)
        merge_billing_costs(by_source, members.billing_costs)
        return RunRecord(
            agent_config_id=self.automata_config_id,
            version_id=self.automata_version_id,
            member_usage=member_usage,
            **attribution(),
            sources=sources,
            gaps=gaps,
            # com reserva, o modelo que respondeu (ADR-0027)
            model_id=answered_by(metrics, self.automata_model_id),
            user_id=kwargs.get("user_id")
            or (evaluation.actor if evaluation else None)
            or "anonymous",
            run_id=run_id or (output.run_id if output is not None else None),
            status=final_status,
            duration_ms=int((duration if duration is not None else monotonic() - start) * 1000),
            error=error,
            error_type=error_type,
            input_tokens=int(metrics.get("input_tokens") or 0) + members.input_tokens,
            output_tokens=int(metrics.get("output_tokens") or 0) + members.output_tokens,
            total_tokens=int(metrics.get("total_tokens") or 0) + members.total_tokens,
            # Anthropic e OpenAI não informam custo: tabela por modelo (ADR-0021, ADR-0027);
            # cada membro é precificado pelo próprio modelo
            cost=add_costs(leader_cost, members.cost),
            billing_costs=by_source,
            session_id=kwargs.get("session_id") or (output.session_id if output else None),
            pending_tools=_pending_tools(
                output,
                self.automata_member_versions,
                self.automata_approval_timeout_hours,
                self.automata_approvers,
            ),
            parent_run_id=current_workflow_run.get(),
            eval_run_id=evaluation.eval_run_id if evaluation else None,
            blocked_by=block.rule if final_status == "blocked" and block else None,
            block_detail=block.detail if final_status == "blocked" and block else None,
            screened_tools=list(self.automata_blocks.screened)
            if self.automata_blocks is not None and self.automata_blocks.screened
            else None,
            observed_by=list(dict.fromkeys(entry.rule for entry in observed)) or None,
            observed_detail=[{"rule": entry.rule, "detail": entry.detail} for entry in observed]
            or None,
            stop_reason=self.automata_blocks.stop_reason
            if self.automata_blocks is not None
            else None,
        )

    @staticmethod
    async def _save(record: RunRecord) -> None:
        """Grava fora do event loop; falha de banco vira log e não derruba a resposta."""
        try:
            await asyncio.to_thread(persist, record)
        except Exception as exc:
            logger.error("falha ao registrar run", extra={"error": str(exc)})
            return
        if record.run_id and record.gaps:
            # sem aguardar: a lacuna é para o curador, e a resposta não espera por ela
            asyncio.get_running_loop().run_in_executor(
                None, save_gaps, record.run_id, record.agent_config_id, record.gaps
            )

    @staticmethod
    def _schedule(record: RunRecord) -> None:
        # Durante cancelamento não dá para aguardar: grava em thread sem bloquear
        try:
            write = asyncio.get_running_loop().run_in_executor(None, _persist_all, record)
        except RuntimeError:
            _persist_all(record)
        else:
            # a trava do titular só sai depois desta gravação
            run_guard.add_late_write(write)


async def _close_all(tools: list[MCPTools]) -> None:
    """Fecha as conexões MCP ignorando erro: o fechamento não muda o desfecho do run."""
    for server_tools in tools:
        with contextlib.suppress(Exception):
            await server_tools.close()


class TrackedAgent(RunTracking, Agent):
    """Agent que registra o desfecho de cada run em agent_run e usage_event."""

    async def aget_tools(
        self, run_response: RunOutput, run_context: RunContext, *args: Any, **kwargs: Any
    ) -> Any:
        """Guarda a saída do run retomado antes de o Agno voltar a somar as métricas nela.

        Na retomada não há pre hook nem mensagens no `RunContext`: sem isto, o teto de
        custo e o consumo do run interrompido partiam de zero. E o run com erro retomado
        só pelo id gravava de novo o que já tinha sido gravado.
        """
        # run novo chega aqui sem mensagens; a etapa de workflow reusa a instância
        self.automata_resumed_run = run_response if run_response.messages else None
        if self.automata_resumed_run is not None:
            self.automata_resumed_from = metrics_dict(run_response.metrics)
        return await super().aget_tools(run_response, run_context, *args, **kwargs)

    def _error_output(self, kwargs: dict[str, Any], message: str) -> AnyOutput:
        return RunOutput(
            run_id=kwargs.get("run_id") or str(uuid4()),
            agent_id=self.id,
            agent_name=self.name,
            session_id=kwargs.get("session_id"),
            user_id=kwargs.get("user_id"),
            content=message,
            status=RunStatus.error,
        )

    def _notice_event(self, run_id: str, session_id: str | None, message: str) -> Any:
        return RunContentEvent(
            run_id=run_id, agent_id=self.id or "", session_id=session_id, content=message
        )

    def _error_event(self, failed: AnyOutput, message: str) -> Any:
        return RunErrorEvent(
            run_id=failed.run_id,
            agent_id=self.id or "",
            session_id=failed.session_id,
            content=message,
            error_type="mcp_unavailable",
        )


class TrackedTeam(RunTracking, Team):
    """Team que registra o run do time; conecta também o MCP dos membros."""

    def acontinue_run(self, *args: Any, **kwargs: Any) -> Any:
        """Guarda o contexto do líder na retomada, em que o Agno não chama o pre hook."""
        paused = kwargs.get("run_response") or (args[0] if args else None)
        run_id = kwargs.get("run_id") or getattr(paused, "run_id", None)
        if self.automata_interrupted is not None and kwargs.get("requirements") and run_id:
            context = kwargs.get("run_context") or RunContext(
                run_id=run_id,
                session_id=kwargs.get("session_id") or getattr(paused, "session_id", ""),
                user_id=kwargs.get("user_id"),
                session_state={},
            )
            kwargs["run_context"] = context
            self.automata_interrupted.resumed_context = context
            self.automata_interrupted.runs.append((context, self.model))
        return super().acontinue_run(*args, **kwargs)

    def _member_mcp_tools(self) -> list[MCPTools]:
        members = self.members if isinstance(self.members, list) else []
        result: list[MCPTools] = []
        for member in members:
            tools = member.tools if isinstance(member.tools, list) else []
            result.extend(tool for tool in tools if isinstance(tool, MCPTools))
        return result

    def _is_own_event(self, event: Any) -> bool:
        # evento de membro carrega agent_id; o do time, team_id
        return getattr(event, "agent_id", None) in (None, "")

    def _error_output(self, kwargs: dict[str, Any], message: str) -> AnyOutput:
        return TeamRunOutput(
            run_id=kwargs.get("run_id") or str(uuid4()),
            team_id=self.id,
            team_name=self.name,
            session_id=kwargs.get("session_id"),
            user_id=kwargs.get("user_id"),
            content=message,
            status=RunStatus.error,
        )

    def _notice_event(self, run_id: str, session_id: str | None, message: str) -> Any:
        return TeamRunContentEvent(
            run_id=run_id, team_id=self.id or "", session_id=session_id, content=message
        )

    def _error_event(self, failed: AnyOutput, message: str) -> Any:
        return TeamRunErrorEvent(
            run_id=failed.run_id,
            team_id=self.id or "",
            session_id=failed.session_id,
            content=message,
            error_type="mcp_unavailable",
        )


# saída da etapa mostrada na página Aprovações; o resto fica no run do Agno. Mesmo teto da
# edição no painel: com o texto cortado, editar trocaria a saída inteira pelo pedaço
PENDING_OUTPUT_CHARS = 20_000


def pending_steps(requirements: list[Any] | None) -> list[dict[str, Any]] | None:
    """Resumo dos requisitos ativos do workflow pausado (ADR-0023)."""
    active = [
        requirement
        for requirement in requirements or []
        if not getattr(requirement, "is_resolved", False)
    ]
    if not active:
        return None
    summaries: list[dict[str, Any]] = []
    for requirement in active:
        reviews_output = bool(getattr(requirement, "requires_output_review", False))
        # revisão da volta de laço (ADR-0028): a saída é a da volta que acabou
        is_loop_review = getattr(requirement, "step_type", None) == "Loop"
        step_output = getattr(requirement, "step_output", None)
        content = getattr(step_output, "content", None) if step_output is not None else None
        timeout_at = getattr(requirement, "timeout_at", None)
        summaries.append(
            {
                "step_id": requirement.step_id,
                "step_name": requirement.step_name,
                "when": "loop" if is_loop_review else "after" if reviews_output else "before",
                "message": (
                    requirement.output_review_message
                    if reviews_output
                    else requirement.confirmation_message
                )
                or None,
                "output": str(content)[:PENDING_OUTPUT_CHARS]
                if reviews_output and content
                else None,
                "output_truncated": bool(
                    reviews_output and content and len(str(content)) > PENDING_OUTPUT_CHARS
                ),
                "timeout_at": timeout_at.isoformat() if timeout_at else None,
                "retry_count": getattr(requirement, "retry_count", 0),
                "paused_at": datetime.now(UTC).isoformat(),
            }
        )
    return summaries


# resposta quando nenhum desvio casou com a mensagem; o Agno devolveria vazio ou o texto dele
NO_STEP_RAN = "Nenhuma etapa deste fluxo se aplica à sua mensagem."
AGNO_NO_STEP = "No steps executed"


class TrackedWorkflow(Workflow):
    """Workflow que registra o próprio run e transforma etapa que parou em run com erro.

    Com on_error=fail o Agno relança a exceção da etapa sem gravar o run, e a rota
    responde 500. Aqui a falha vira WorkflowRunOutput(status=ERROR) ou WorkflowErrorEvent
    no stream, e o run vai para agent_run com a duração e o motivo (ADR-0014).
    """

    automata_config_id: UUID | None = None
    automata_version_id: UUID | None = None
    # teto do mês; None sem orçamento ou com o bloqueio desligado (ADR-0065)
    automata_budget: WorkflowBudget | None = None

    def arun(self, *args: Any, **kwargs: Any) -> Any:
        if self.automata_config_id is None or kwargs.get("background"):
            return super().arun(*args, **kwargs)
        # run_id definido aqui: as etapas precisam dele como pai antes de o Agno gerá-lo
        kwargs["run_id"] = kwargs.get("run_id") or str(uuid4())
        result = super().arun(*args, **kwargs)
        if asyncio.iscoroutine(result):
            return self._guard(result, self._track_output(result, kwargs, new_run=True), kwargs)
        stream = self._track_stream(result, kwargs, new_run=True)
        return self._guard_stream(result, stream, kwargs)

    def _guard(self, raw: Any, tracked: Any, kwargs: dict[str, Any]) -> Any:
        """A exclusão do titular espera o workflow inteiro, com as etapas dentro dele."""
        subjects = run_guard.subjects_of(
            kwargs.get("user_id") or self.user_id, kwargs.get("session_id")
        )
        return run_guard.guarded_output(raw, tracked, subjects, kwargs["run_id"])

    def _guard_stream(self, raw: Any, tracked: Any, kwargs: dict[str, Any]) -> Any:
        def refusal(message: str) -> WorkflowErrorEvent:
            return WorkflowErrorEvent(
                workflow_id=self.id,
                run_id=kwargs["run_id"],
                session_id=kwargs.get("session_id"),
                error=message,
                error_type="input_check_error",
            )

        subjects = run_guard.subjects_of(
            kwargs.get("user_id") or self.user_id, kwargs.get("session_id")
        )
        return run_guard.guarded_stream(raw, tracked, subjects, kwargs["run_id"], refusal)

    async def acontinue_run(self, *args: Any, **kwargs: Any) -> Any:
        """Continue depois da revisão humana: atualiza o mesmo agent_run (ADR-0023)."""
        if self.automata_config_id is None:
            return await super().acontinue_run(*args, **kwargs)
        paused = kwargs.get("run_response")
        run_id = kwargs.get("run_id") or getattr(paused, "run_id", None)
        if run_id is not None:
            # antes de retomar, ainda no contexto da request que sabe quem decidiu: a
            # decisão vale mesmo que o resto falhe ou que o run siga na fila (ADR-0028)
            await self._record_reviews(run_id, kwargs.get("step_requirements"))
        if kwargs.get("background"):
            return await super().acontinue_run(*args, **kwargs)
        track = {**kwargs, "run_id": run_id}
        if kwargs.get("stream"):
            resumed = await super().acontinue_run(*args, **kwargs)
            stream = self._guard_stream(resumed, self._track_stream(resumed, track), track)
            return self._then_deliver(stream, run_id)
        resuming = super().acontinue_run(*args, **kwargs)
        output = await self._guard(resuming, self._track_output(resuming, track), track)
        self._deliver_to_channel(run_id)
        return output

    async def _then_deliver(self, stream: AsyncIterator[Any], run_id: str | None) -> Any:
        """Repassa o stream do continue e, no fim, entrega a resposta ao canal de origem."""
        async for event in stream:
            yield event
        self._deliver_to_channel(run_id)

    @staticmethod
    def _deliver_to_channel(run_id: str | None) -> None:
        """Quem escreveu pelo canal espera a decisão: responde agora, sem esperar o poller."""
        from app.channels.reviews import deliver_soon

        deliver_soon(run_id)

    @staticmethod
    async def _record_reviews(run_id: str, requirements: list[Any] | None) -> None:
        """Grava as decisões humanas do continue com quem decidiu (ADR-0028)."""
        from app.agents.reviews import record_reviews
        from app.integrations import current_actor

        try:
            await asyncio.to_thread(record_reviews, run_id, requirements, current_actor.get())
        except Exception as exc:
            # sem banco o registro se perde, mas a decisão de quem aprovou segue
            detail = {"run_id": run_id, "error": str(exc)}
            logger.warning("falha ao registrar a revisão", extra=detail)

    def _record(
        self,
        kwargs: dict[str, Any],
        start: float,
        output: WorkflowRunOutput | None,
        run_id: str | None,
        status: str,
        error: str | None,
        pending: list[dict[str, Any]] | None = None,
        *,
        error_type: str | None = None,
    ) -> RunRecord:
        """Registro do run do workflow: sem modelo nem tokens, que ficam nas etapas."""
        assert self.automata_config_id is not None
        # caso da suíte (ADR-0022): o run do workflow fica fora das conversas, como as etapas
        evaluation = current_eval_run.get()
        block = self.automata_budget.block if self.automata_budget is not None else None
        if status == "error" and block is not None:
            # o orçamento parou o fluxo: não é falha e não entra na taxa de erro
            status, error, error_type = "blocked", block.message, None
        return RunRecord(
            agent_config_id=self.automata_config_id,
            version_id=self.automata_version_id,
            blocked_by=block.rule if status == "blocked" and block else None,
            block_detail=block.detail if status == "blocked" and block else None,
            model_id="",
            user_id=kwargs.get("user_id") or self.user_id or "anonymous",
            run_id=run_id or (output.run_id if output is not None else None),
            status=status,
            duration_ms=int((monotonic() - start) * 1000),
            error=error,
            error_type=error_type,
            session_id=kwargs.get("session_id") or (output.session_id if output else None),
            eval_run_id=evaluation.eval_run_id if evaluation else None,
            share_link_id=current_share_link.get(),
            pending_steps=pending if status == "paused" else None,
        )

    def _failed(
        self, kwargs: dict[str, Any], run_id: str | None, message: str
    ) -> WorkflowRunOutput:
        """Saída com erro no lugar da exceção que o Agno relançaria."""
        return WorkflowRunOutput(
            run_id=run_id or kwargs.get("run_id") or str(uuid4()),
            workflow_id=self.id,
            workflow_name=self.name,
            session_id=kwargs.get("session_id"),
            user_id=kwargs.get("user_id") or self.user_id,
            content=message,
            status=RunStatus.error,
        )

    @contextlib.contextmanager
    def _spending(self) -> Iterator[None]:
        """Liga o gasto e o teto das etapas a este workflow enquanto a tarefa dura."""
        tokens = (
            current_workflow_config.set(self.automata_config_id),
            current_workflow_budget.set(self.automata_budget),
        )
        try:
            yield
        finally:
            current_workflow_config.reset(tokens[0])
            current_workflow_budget.reset(tokens[1])

    async def _over_budget(self, new_run: bool) -> bool:
        """Se o run novo nem começa. A retomada começa: recusar ou encerrar não gasta, e a
        etapa que vier depois é conferida por conta própria."""
        return new_run and self.automata_budget is not None and await self.automata_budget.blocks()

    def _stop_message(self) -> str:
        """O que quem chamou lê quando o fluxo para: o orçamento ou a mensagem de falha."""
        block = self.automata_budget.block if self.automata_budget is not None else None
        return block.message if block is not None else EXECUTION_ERROR

    async def _track_output(
        self, coro: Any, kwargs: dict[str, Any], *, new_run: bool = False
    ) -> Any:
        """Workflow sem stream, com o run_id no contexto para as etapas se ligarem a ele."""
        start = monotonic()
        if await self._over_budget(new_run):
            coro.close()
            refused = self._failed(kwargs, None, self._stop_message())
            await RunTracking._save(
                self._record(kwargs, start, refused, refused.run_id, "error", None)
            )
            return refused
        token = current_workflow_run.set(kwargs["run_id"])
        try:
            with self._spending():
                output = await coro
        except asyncio.CancelledError:
            # com o id: na retomada interrompida, é o run pausado que passa a cancelado
            RunTracking._schedule(
                self._record(kwargs, start, None, kwargs["run_id"], "cancelled", None)
            )
            raise
        except Exception as exc:
            failed = self._failed(kwargs, None, self._stop_message())
            await RunTracking._save(
                self._record(
                    kwargs,
                    start,
                    failed,
                    failed.run_id,
                    "error",
                    EXECUTION_ERROR,
                    error_type=type(exc).__name__,
                )
            )
            return failed
        finally:
            current_workflow_run.reset(token)
        status = _STATUS.get(output.status, "success") if output.status else "success"
        error = EXECUTION_ERROR if status == "error" else None
        if error:
            output.content = error
        elif status == "success" and output.content in (None, "", AGNO_NO_STEP):
            output.content = NO_STEP_RAN
        pending = pending_steps(output.step_requirements) if status == "paused" else None
        await RunTracking._save(
            self._record(kwargs, start, output, output.run_id, status, error, pending)
        )
        return output

    def _stopped_event(self, run_id: str | None, session_id: str | None) -> WorkflowErrorEvent:
        """Evento de fim do fluxo parado. O tipo `input_check_error` é o dos bloqueios: sem
        ele, o filtro das respostas trocaria a mensagem de orçamento pela de falha."""
        budget_stop = self.automata_budget is not None and self.automata_budget.block is not None
        return WorkflowErrorEvent(
            workflow_id=self.id,
            run_id=run_id,
            session_id=session_id,
            error=self._stop_message(),
            error_type="input_check_error" if budget_stop else "step_failed",
        )

    async def _track_stream(
        self, stream: AsyncIterator[Any], kwargs: dict[str, Any], *, new_run: bool = False
    ) -> Any:
        """Workflow em stream: o desfecho sai do último evento de fim ou de pausa."""
        start = monotonic()
        if await self._over_budget(new_run):
            await stream.aclose()  # type: ignore[attr-defined]
            yield self._stopped_event(kwargs.get("run_id"), kwargs.get("session_id"))
            await RunTracking._save(
                self._record(kwargs, start, None, kwargs.get("run_id"), "error", None)
            )
            return
        run_id: str | None = kwargs.get("run_id")
        last_event: str | None = None
        error: str | None = None
        pending: list[dict[str, Any]] | None = None
        # gerador: o contexto vale enquanto ele é iterado, na task de quem consome o stream
        current_workflow_run.set(run_id)
        current_workflow_config.set(self.automata_config_id)
        current_workflow_budget.set(self.automata_budget)
        try:
            async for event in stream:
                run_id = getattr(event, "run_id", None) or run_id
                event_name = getattr(event, "event", None)
                if event_name in _WORKFLOW_END_EVENTS:
                    last_event = event_name
                    if event_name == "WorkflowCompleted" and getattr(event, "content", None) in (
                        None,
                        "",
                        AGNO_NO_STEP,
                    ):
                        event.content = NO_STEP_RAN
                    error = getattr(event, "error", None) or error
                elif (
                    event_name == "StepStarted"
                    and _WORKFLOW_END_EVENTS.get(last_event or "") == "paused"
                ):
                    # pausa da etapa já decidida no mesmo stream: o fluxo seguiu
                    last_event = None
                if event_name == "WorkflowPaused":
                    pending = pending_steps(getattr(event, "step_requirements", None))
                yield event
        except asyncio.CancelledError, GeneratorExit:
            RunTracking._schedule(self._record(kwargs, start, None, run_id, "cancelled", None))
            raise
        except Exception as exc:
            yield self._stopped_event(run_id, kwargs.get("session_id"))
            await RunTracking._save(
                self._record(
                    kwargs,
                    start,
                    None,
                    run_id,
                    "error",
                    EXECUTION_ERROR,
                    error_type=type(exc).__name__,
                )
            )
            return
        finally:
            # o gerador divide o contexto com quem o consome: o próximo run da mesma tarefa
            # não pode herdar o workflow nem o teto deste
            current_workflow_config.set(None)
            current_workflow_budget.set(None)
        status = _WORKFLOW_END_EVENTS.get(last_event or "", "success")
        # pausa vista só pela etapa: os requisitos vêm do run que o Agno gravou
        if status == "paused" and pending is None and run_id is not None:
            pending = await self._pending_from_db(run_id, kwargs.get("session_id"))
        await RunTracking._save(self._record(kwargs, start, None, run_id, status, error, pending))

    async def _pending_from_db(
        self, run_id: str, session_id: str | None
    ) -> list[dict[str, Any]] | None:
        """Pendências do workflow pausado lidas do run gravado; falha de leitura dá None."""
        try:
            paused = await self.aget_run_output(run_id, session_id=session_id)

        except Exception as exc:
            logger.warning("pausa sem requisitos", extra={"run_id": run_id, "error": str(exc)})
            return None
        return pending_steps(paused.step_requirements) if paused is not None else None
