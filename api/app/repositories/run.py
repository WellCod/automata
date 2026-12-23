from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Date, bindparam, cast, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.member_shares import merge_shares
from app.models.feedback import RunFeedback
from app.models.run import AgentRun
from app.models.usage import UsageEvent


@dataclass
class AgentRunSummary:
    """Contagem de runs de um config no período."""

    agent_config_id: UUID
    total_runs: int
    error_count: int
    blocked_count: int = 0
    step_count: int = 0
    step_error_count: int = 0
    step_blocked_count: int = 0


@dataclass
class DailyRunStats:
    """Runs, erros, bloqueios e latência de um dia (UTC)."""

    day: date
    total_runs: int
    error_count: int
    p50_ms: float | None
    p95_ms: float | None
    blocked_count: int = 0
    success_count: int = 0


@dataclass
class RunMetrics:
    """Totais e latência p50/p95 do período, de um config ou da instância."""

    total_runs: int
    error_rate: float
    p50_ms: float | None
    p95_ms: float | None
    period_days: int
    # barrados por guardrail (ADR-0013): contam no total, não na taxa de erro
    blocked_runs: int = 0
    latency_samples: int = 0


class RunRepository:
    """Runs registrados pelo tracking; as leituras de métrica deixam de fora os runs da suíte."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(
        self,
        *,
        agent_config_id: UUID,
        user_id: str,
        status: str,
        run_id: str | None = None,
        duration_ms: int | None = None,
        error: str | None = None,
        error_type: str | None = None,
        error_request_id: str | None = None,
        session_id: str | None = None,
        pending_tools: list[dict[str, Any]] | None = None,
        blocked_by: str | None = None,
        block_detail: dict[str, Any] | None = None,
        parent_run_id: str | None = None,
        eval_run_id: UUID | None = None,
        share_link_id: UUID | None = None,
        pending_steps: list[dict[str, Any]] | None = None,
        screened_tools: list[dict[str, Any]] | None = None,
        observed_by: list[str] | None = None,
        observed_detail: list[dict[str, Any]] | None = None,
        stop_reason: str | None = None,
        version_id: UUID | None = None,
        member_usage: list[dict[str, Any]] | None = None,
    ) -> AgentRun:
        run = AgentRun(
            agent_config_id=agent_config_id,
            user_id=user_id,
            run_id=run_id,
            status=status,
            duration_ms=duration_ms,
            error=error,
            error_type=error_type,
            error_request_id=error_request_id,
            session_id=session_id,
            pending_tools=pending_tools,
            blocked_by=blocked_by,
            block_detail=block_detail,
            parent_run_id=parent_run_id,
            eval_run_id=eval_run_id,
            share_link_id=share_link_id,
            pending_steps=pending_steps,
            screened_tools=screened_tools,
            observed_by=observed_by,
            observed_detail=observed_detail,
            stop_reason=stop_reason,
            version_id=version_id,
            member_usage=member_usage,
        )
        self._session.add(run)
        self._session.flush()
        return run

    def pending_steps(self, run_id: str) -> list[dict[str, Any]]:
        """Etapas do workflow pausado que esperam revisão humana."""
        stmt = select(AgentRun.pending_steps).where(AgentRun.run_id == run_id)
        return list(self._session.scalar(stmt) or [])

    def get_by_run_id(self, config_id: UUID, run_id: str) -> AgentRun | None:
        stmt = select(AgentRun).where(
            AgentRun.agent_config_id == config_id,
            AgentRun.run_id == run_id,
            AgentRun.is_conversation,
        )
        return self._session.scalars(stmt).first()

    def error_diagnostics(self, run_id: str, user_id: str) -> tuple[str | None, str | None]:
        """Diagnóstico do run que corresponde ao sujeito da árvore de execução."""
        row = self._session.execute(
            select(AgentRun.error_type, AgentRun.error_request_id)
            .where(AgentRun.run_id == run_id, AgentRun.user_id == user_id)
            .order_by(AgentRun.created_at.desc())
            .limit(1)
        ).first()
        return (row.error_type, row.error_request_id) if row else (None, None)

    def recorded_cost(self, config_id: UUID, run_id: str) -> float | None:
        """Custo registrado no run e, para workflow, nos runs das etapas."""
        children = select(AgentRun.run_id).where(AgentRun.parent_run_id == run_id)
        stmt = select(
            func.count(UsageEvent.id).label("events"),
            func.count(UsageEvent.cost).label("priced"),
            func.sum(UsageEvent.cost).label("total"),
        ).where(
            or_(
                (UsageEvent.run_id == run_id) & (UsageEvent.agent_config_id == config_id),
                UsageEvent.run_id.in_(children),
            ),
            UsageEvent.is_conversation,
        )
        row = self._session.execute(stmt).one()
        return float(row.total) if row.total is not None and row.events == row.priced else None

    def append_reviews(self, run_id: str, entries: list[dict[str, Any]]) -> None:
        """Acrescenta ao registro do run num UPDATE só: dois continues ao mesmo tempo não
        perdem entrada (ADR-0028, auditoria da Fase 33)."""
        # `||` do JSONB concatena no próprio banco, sem ler o registro antes
        current = func.coalesce(AgentRun.review_log, cast(literal("[]"), JSONB))
        added = bindparam("entries", entries, type_=JSONB)
        self._session.execute(
            update(AgentRun)
            .where(AgentRun.run_id == run_id)
            .values(review_log=current.op("||")(added))
        )

    def reviews(self, run_id: str) -> tuple[str | None, list[dict[str, Any]]] | None:
        """Dono do run e o registro das decisões; None quando o run não existe."""
        row = self._session.execute(
            select(AgentRun.user_id, AgentRun.review_log).where(AgentRun.run_id == run_id)
        ).first()
        return None if row is None else (row.user_id, list(row.review_log or []))

    def upsert(
        self,
        *,
        agent_config_id: UUID,
        user_id: str,
        status: str,
        run_id: str | None = None,
        duration_ms: int | None = None,
        error: str | None = None,
        error_type: str | None = None,
        error_request_id: str | None = None,
        session_id: str | None = None,
        pending_tools: list[dict[str, Any]] | None = None,
        blocked_by: str | None = None,
        block_detail: dict[str, Any] | None = None,
        parent_run_id: str | None = None,
        eval_run_id: UUID | None = None,
        share_link_id: UUID | None = None,
        pending_steps: list[dict[str, Any]] | None = None,
        screened_tools: list[dict[str, Any]] | None = None,
        observed_by: list[str] | None = None,
        observed_detail: list[dict[str, Any]] | None = None,
        stop_reason: str | None = None,
        version_id: UUID | None = None,
        member_usage: list[dict[str, Any]] | None = None,
    ) -> AgentRun:
        """Atualiza o run de mesmo run_id (pausado e retomado) ou cria um novo."""
        existing = None
        if run_id is not None:
            existing = self._session.scalars(
                select(AgentRun).where(
                    AgentRun.run_id == run_id, AgentRun.agent_config_id == agent_config_id
                )
            ).first()
        if existing is None:
            return self.record(
                agent_config_id=agent_config_id,
                user_id=user_id,
                run_id=run_id,
                status=status,
                duration_ms=duration_ms,
                error=error,
                error_type=error_type,
                error_request_id=error_request_id,
                session_id=session_id,
                pending_tools=pending_tools,
                blocked_by=blocked_by,
                block_detail=block_detail,
                parent_run_id=parent_run_id,
                eval_run_id=eval_run_id,
                share_link_id=share_link_id,
                pending_steps=pending_steps,
                screened_tools=screened_tools,
                observed_by=observed_by,
                observed_detail=observed_detail,
                stop_reason=stop_reason,
                version_id=version_id,
                member_usage=member_usage,
            )
        existing.status = status
        existing.error = error
        existing.error_type = error_type
        existing.error_request_id = error_request_id
        existing.pending_tools = pending_tools
        existing.pending_steps = pending_steps
        existing.stop_reason = stop_reason
        if version_id is not None:
            existing.version_id = version_id
        if member_usage:
            # o continue traz só o que os membros gastaram depois da pausa
            existing.member_usage = merge_shares(existing.member_usage, member_usage)
        if screened_tools:
            # o continue do run pausado traz só as retiradas da rodada nova
            existing.screened_tools = [*(existing.screened_tools or []), *screened_tools]
        if observed_by:
            rules = [*(existing.observed_by or []), *observed_by]
            existing.observed_by = list(dict.fromkeys(rules))
            existing.observed_detail = [
                *(existing.observed_detail or []),
                *(observed_detail or []),
            ]
        existing.blocked_by = blocked_by
        existing.block_detail = block_detail
        existing.session_id = session_id or existing.session_id
        if duration_ms is not None:
            existing.duration_ms = (existing.duration_ms or 0) + duration_ms
        self._session.flush()
        return existing

    def child_consumption(self, run_ids: list[str]) -> dict[str, tuple[int, int, float | None]]:
        """run do workflow -> (etapas, tokens, custo), somando as etapas filhas."""
        if not run_ids:
            return {}
        children = (
            select(
                AgentRun.parent_run_id.label("parent"),
                func.count(AgentRun.id).label("steps"),
            )
            .where(AgentRun.parent_run_id.in_(run_ids))
            .group_by(AgentRun.parent_run_id)
        )
        usage = (
            select(
                AgentRun.parent_run_id.label("parent"),
                func.coalesce(func.sum(UsageEvent.total_tokens), 0).label("tokens"),
                func.sum(UsageEvent.cost).label("cost"),
            )
            .join(UsageEvent, UsageEvent.run_id == AgentRun.run_id)
            .where(AgentRun.parent_run_id.in_(run_ids))
            .group_by(AgentRun.parent_run_id)
        )
        # contagem e consumo em consultas separadas: o join com usage_event multiplicaria
        # as etapas pelo número de eventos de cada uma
        totals = {
            row.parent: (int(row.tokens), float(row.cost) if row.cost is not None else None)
            for row in self._session.execute(usage)
        }
        return {
            row.parent: (int(row.steps), *totals.get(row.parent, (0, None)))
            for row in self._session.execute(children)
        }

    def list_paused(
        self, config_ids: list[UUID] | None = None, *, user_id: str | None = None
    ) -> list[AgentRun]:
        """Runs pausados com pendência, fora da suíte; filtra por configs e por dono."""
        stmt = (
            select(AgentRun)
            .where(
                AgentRun.status == "paused",
                # pendência consumida vira `null` de JSON, que não é NULL do banco
                or_(
                    func.jsonb_typeof(AgentRun.pending_tools) == "array",
                    func.jsonb_typeof(AgentRun.pending_steps) == "array",
                ),
                AgentRun.is_conversation,
            )
            .order_by(AgentRun.created_at.desc())
        )
        if config_ids is not None:
            stmt = stmt.where(AgentRun.agent_config_id.in_(config_ids))
        if user_id is not None:
            stmt = stmt.where(AgentRun.user_id == user_id)
        return list(self._session.scalars(stmt))

    def list_by_config(
        self,
        config_id: UUID,
        *,
        page: int = 1,
        page_size: int = 50,
        status: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        record_id: UUID | None = None,
        user_id: str | None = None,
        observed: bool = False,
        rating: str | None = None,
    ) -> tuple[list[AgentRun], int]:
        """Página de runs do config, mais recentes primeiro, com o total para a paginação."""
        base = select(AgentRun).where(
            AgentRun.agent_config_id == config_id, AgentRun.is_conversation
        )
        if record_id is not None:
            base = base.where(AgentRun.id == record_id)
        if user_id is not None:
            base = base.where(AgentRun.user_id == user_id)
        if status:
            base = base.where(AgentRun.status == status)
        if observed:
            base = base.where(AgentRun.observed_by.is_not(None))
        if rating is not None:
            base = base.where(
                AgentRun.run_id.in_(
                    select(RunFeedback.run_id).where(
                        RunFeedback.agent_config_id == config_id, RunFeedback.rating == rating
                    )
                )
            )
        if since is not None:
            base = base.where(AgentRun.created_at >= since)
        if until is not None:
            base = base.where(AgentRun.created_at < until)
        total: int = self._session.execute(
            select(func.count()).select_from(base.subquery())
        ).scalar_one()
        runs = (
            self._session.execute(
                base.order_by(AgentRun.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
            .scalars()
            .all()
        )
        return list(runs), total

    def metrics(
        self,
        config_id: UUID,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
        period_days: int = 30,
    ) -> RunMetrics:
        """Métricas de um config; sem `since`, os últimos `period_days` dias."""
        if since is None:
            since = datetime.now(UTC) - timedelta(days=period_days)
        base_filter = [
            AgentRun.agent_config_id == config_id,
            AgentRun.created_at >= since,
            AgentRun.is_conversation,
        ]
        if until is not None:
            base_filter.append(AgentRun.created_at <= until)

        stats = self._session.execute(
            select(
                func.count(AgentRun.id).label("total"),
                func.count(AgentRun.id).filter(AgentRun.status == "error").label("errors"),
                func.count(AgentRun.id).filter(AgentRun.status == "blocked").label("blocked"),
            ).where(*base_filter)
        ).one()

        total = int(stats.total)
        error_rate = int(stats.errors) / total if total > 0 else 0.0

        p50: float | None = None
        p95: float | None = None
        if total > 0:
            percentiles = self._session.execute(
                select(
                    func.percentile_cont(0.5).within_group(AgentRun.duration_ms).label("p50"),
                    func.percentile_cont(0.95).within_group(AgentRun.duration_ms).label("p95"),
                ).where(*base_filter, AgentRun.duration_ms.isnot(None))
            ).one()
            p50 = float(percentiles.p50) if percentiles.p50 is not None else None
            p95 = float(percentiles.p95) if percentiles.p95 is not None else None

        return RunMetrics(
            total_runs=total,
            error_rate=error_rate,
            blocked_runs=int(stats.blocked),
            p50_ms=p50,
            p95_ms=p95,
            period_days=period_days,
        )

    def runs_by_agent(
        self,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
        period_days: int = 30,
        config_id: UUID | None = None,
    ) -> list[AgentRunSummary]:
        """Contagens por config no período, do que mais rodou ao que menos rodou."""
        if since is None:
            since = datetime.now(UTC) - timedelta(days=period_days)
        where_clauses = [AgentRun.created_at >= since, AgentRun.is_conversation]
        if until is not None:
            where_clauses.append(AgentRun.created_at < until)
        if config_id is not None:
            where_clauses.append(AgentRun.agent_config_id == config_id)
        rows = self._session.execute(
            select(
                AgentRun.agent_config_id,
                func.count(AgentRun.id).filter(AgentRun.parent_run_id.is_(None)).label("total"),
                func.count(AgentRun.id).filter(AgentRun.parent_run_id.is_not(None)).label("steps"),
                func.count(AgentRun.id)
                .filter(AgentRun.parent_run_id.is_(None), AgentRun.status == "error")
                .label("errors"),
                func.count(AgentRun.id)
                .filter(AgentRun.parent_run_id.is_(None), AgentRun.status == "blocked")
                .label("blocked"),
                func.count(AgentRun.id)
                .filter(AgentRun.parent_run_id.is_not(None), AgentRun.status == "error")
                .label("step_errors"),
                func.count(AgentRun.id)
                .filter(AgentRun.parent_run_id.is_not(None), AgentRun.status == "blocked")
                .label("step_blocked"),
            )
            .where(*where_clauses)
            .group_by(AgentRun.agent_config_id)
            .order_by(func.count(AgentRun.id).desc())
        ).all()
        return [
            AgentRunSummary(
                agent_config_id=row.agent_config_id,
                step_count=int(row.steps),
                step_error_count=int(row.step_errors),
                step_blocked_count=int(row.step_blocked),
                total_runs=int(row.total),
                error_count=int(row.errors),
                blocked_count=int(row.blocked),
            )
            for row in rows
        ]

    def metrics_global(
        self,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
        period_days: int = 30,
        config_id: UUID | None = None,
    ) -> RunMetrics:
        """Métricas da instância ou de um recurso; sem `since`, os últimos `period_days` dias."""
        if since is None:
            since = datetime.now(UTC) - timedelta(days=period_days)
        where_clauses = [AgentRun.created_at >= since, AgentRun.is_conversation]
        if until is not None:
            where_clauses.append(AgentRun.created_at < until)

        if config_id is None:
            where_clauses.append(AgentRun.parent_run_id.is_(None))
        else:
            where_clauses.append(AgentRun.agent_config_id == config_id)
        stats = self._session.execute(
            select(
                func.count(AgentRun.id).label("total"),
                func.count(AgentRun.duration_ms).label("latency_samples"),
                func.count(AgentRun.id).filter(AgentRun.status == "error").label("errors"),
                func.count(AgentRun.id).filter(AgentRun.status == "blocked").label("blocked"),
            ).where(*where_clauses)
        ).one()

        total = int(stats.total)
        error_rate = int(stats.errors) / total if total > 0 else 0.0

        p50: float | None = None
        p95: float | None = None
        if total > 0:
            percentiles = self._session.execute(
                select(
                    func.percentile_cont(0.5).within_group(AgentRun.duration_ms).label("p50"),
                    func.percentile_cont(0.95).within_group(AgentRun.duration_ms).label("p95"),
                ).where(*where_clauses, AgentRun.duration_ms.isnot(None))
            ).one()
            p50 = float(percentiles.p50) if percentiles.p50 is not None else None
            p95 = float(percentiles.p95) if percentiles.p95 is not None else None

        return RunMetrics(
            total_runs=total,
            error_rate=error_rate,
            blocked_runs=int(stats.blocked),
            latency_samples=int(stats.latency_samples),
            p50_ms=p50,
            p95_ms=p95,
            period_days=period_days,
        )

    def daily(
        self,
        *,
        since: datetime,
        until: datetime | None = None,
        config_id: UUID | None = None,
        top_level: bool = False,
    ) -> list[DailyRunStats]:
        """Runs por dia (UTC); dias sem run não aparecem."""
        day = cast(func.timezone("UTC", AgentRun.created_at), Date).label("day")
        where_clauses = [AgentRun.created_at >= since, AgentRun.is_conversation]
        if until is not None:
            where_clauses.append(AgentRun.created_at < until)
        if top_level:
            where_clauses.append(AgentRun.parent_run_id.is_(None))
        if config_id is not None:
            where_clauses.append(AgentRun.agent_config_id == config_id)
        rows = self._session.execute(
            select(
                day,
                func.count(AgentRun.id).label("total"),
                func.count(AgentRun.id).filter(AgentRun.status == "success").label("successes"),
                func.count(AgentRun.id).filter(AgentRun.status == "error").label("errors"),
                func.count(AgentRun.id).filter(AgentRun.status == "blocked").label("blocked"),
                func.percentile_cont(0.5).within_group(AgentRun.duration_ms).label("p50"),
                func.percentile_cont(0.95).within_group(AgentRun.duration_ms).label("p95"),
            )
            .where(*where_clauses)
            .group_by(day)
            .order_by(day)
        ).all()
        return [
            DailyRunStats(
                day=row.day,
                success_count=int(row.successes),
                total_runs=int(row.total),
                error_count=int(row.errors),
                blocked_count=int(row.blocked),
                p50_ms=float(row.p50) if row.p50 is not None else None,
                p95_ms=float(row.p95) if row.p95 is not None else None,
            )
            for row in rows
        ]

    def blocked_by_rule(
        self,
        *,
        since: datetime,
        until: datetime | None = None,
        config_id: UUID | None = None,
        top_level: bool = False,
    ) -> dict[str, int]:
        """Runs bloqueados por regra; bloqueio sem regra gravada conta como "desconhecido"."""
        where = [
            AgentRun.status == "blocked",
            AgentRun.created_at >= since,
            AgentRun.is_conversation,
        ]
        if until is not None:
            where.append(AgentRun.created_at < until)
        if top_level:
            where.append(AgentRun.parent_run_id.is_(None))
        if config_id is not None:
            where.append(AgentRun.agent_config_id == config_id)
        rows = self._session.execute(
            select(AgentRun.blocked_by, func.count(AgentRun.id))
            .where(*where)
            .group_by(AgentRun.blocked_by)
        ).all()
        return {str(rule or "desconhecido"): int(count) for rule, count in rows}

    def observed_by_rule(
        self,
        *,
        since: datetime,
        until: datetime | None = None,
        config_id: UUID | None = None,
        top_level: bool = False,
    ) -> tuple[int, dict[str, int]]:
        """Runs com alguma regra em observação que teria barrado, no total e por regra.

        Um run com duas regras conta uma vez no total e uma em cada regra.
        """
        where = [
            AgentRun.observed_by.is_not(None),
            AgentRun.created_at >= since,
            AgentRun.is_conversation,
        ]
        if until is not None:
            where.append(AgentRun.created_at < until)
        if top_level:
            where.append(AgentRun.parent_run_id.is_(None))
        if config_id is not None:
            where.append(AgentRun.agent_config_id == config_id)
        total = self._session.scalar(select(func.count(AgentRun.id)).where(*where))
        rule = func.unnest(AgentRun.observed_by).label("rule")
        rules = select(rule).where(*where).subquery()
        rows = self._session.execute(
            select(rules.c.rule, func.count()).group_by(rules.c.rule)
        ).all()
        return int(total or 0), {str(name): int(count) for name, count in rows}
