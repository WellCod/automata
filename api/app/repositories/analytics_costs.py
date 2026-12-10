from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Integer,
    Numeric,
    case,
    cast,
    func,
    literal,
    or_,
    select,
    true,
    union_all,
)
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session, aliased
from sqlalchemy.sql.selectable import LateralFromClause

from app.analytics_range import AnalyticsRange
from app.models.config import AgentConfig, AgentConfigVersion
from app.models.embedding_usage import EmbeddingUsage
from app.models.run import AgentRun
from app.models.usage import UsageEvent

CostSource = Literal["runs", "evals", "embeddings"]
BillingOrigin = Literal[
    "openai",
    "azure_openai",
    "external",
    "anthropic",
    "voyage",
    "rerank_cohere",
    "rerank_bedrock",
    "replay",
    "unknown",
]
ResourceKind = Literal["agent", "team", "workflow"]


@dataclass(frozen=True)
class CostFilters:
    source: CostSource | None = None
    kind: ResourceKind | None = None
    name: str | None = None
    model: str | None = None
    version: int | None = None
    agent_id: UUID | None = None
    billing_origin: BillingOrigin | None = None


def _billing_origin(source: ColumnElement[str | None]) -> ColumnElement[str]:
    return case(
        (source.in_(("external_openai", "external_anthropic")), "external"),
        (
            source.in_(
                (
                    "openai",
                    "azure_openai",
                    "anthropic",
                    "voyage",
                    "rerank_cohere",
                    "rerank_bedrock",
                    "replay",
                )
            ),
            source,
        ),
        else_="unknown",
    )


def _billing_breakdown() -> LateralFromClause:
    sources = func.jsonb_each(UsageEvent.billing_costs).table_valued("key", "value")
    amounts = func.jsonb_array_elements_text(sources.c.value).table_valued("value")
    origin = _billing_origin(sources.c.key)
    cost = func.round(func.sum(cast(amounts.c.value, Numeric())), 8)
    return (
        select(
            origin.label("origin"),
            cost.label("cost"),
            func.bool_or(amounts.c.value.is_(None)).label("unpriced"),
            func.count().over().label("origins"),
            func.sum(cost).over().label("total"),
        )
        .select_from(sources.join(amounts, true()))
        .group_by(origin)
        .lateral("billing_breakdown")
    )


def cost_rows(session: Session, window: AnalyticsRange, filters: CostFilters) -> list[RowMapping]:
    # Atribui eventos de modelo no máximo a um registro da mesma execução e config.
    # Eventos históricos sem vínculo e embeddings mantêm a versão em branco.
    version = (
        select(AgentConfigVersion.version_number)
        .join(AgentRun, AgentRun.version_id == AgentConfigVersion.id)
        .where(
            AgentRun.agent_config_id == UsageEvent.agent_config_id,
            AgentRun.run_id == UsageEvent.run_id,
        )
        .order_by(AgentRun.created_at.desc(), AgentRun.id)
        .limit(1)
        .correlate(UsageEvent)
        .scalar_subquery()
    )
    config_id = UsageEvent.agent_config_id.expression
    workflow_config: ColumnElement[UUID] = config_id
    workflow_version: ColumnElement[int | None] = version
    parent_query = None
    selected_kind = (
        session.scalar(select(AgentConfig.kind).where(AgentConfig.id == filters.agent_id))
        if filters.agent_id is not None
        else None
    )
    if filters.kind == "workflow" or selected_kind == "workflow":
        # No recorte de workflows, as chamadas das etapas pertencem ao fluxo pai.
        parent = aliased(AgentRun)
        parent_select = (
            select(parent.agent_config_id, parent.version_id)
            .select_from(AgentRun)
            .join(parent, parent.run_id == AgentRun.parent_run_id)
            .join(AgentConfig, AgentConfig.id == parent.agent_config_id)
            .where(
                AgentRun.agent_config_id == UsageEvent.agent_config_id,
                AgentRun.run_id == UsageEvent.run_id,
                AgentConfig.kind == "workflow",
            )
            .order_by(parent.created_at.desc(), parent.id, AgentRun.id)
            .limit(1)
            .correlate(UsageEvent)
        )
        if filters.agent_id is not None:
            parent_select = parent_select.where(parent.agent_config_id == filters.agent_id)
        parent_query = parent_select.lateral("parent_workflow")
        workflow_config = func.coalesce(parent_query.c.agent_config_id, config_id)
        workflow_version = case(
            (
                parent_query.c.agent_config_id.is_not(None),
                select(AgentConfigVersion.version_number)
                .where(AgentConfigVersion.id == parent_query.c.version_id)
                .correlate(parent_query)
                .scalar_subquery(),
            ),
            else_=version,
        )
    billing = _billing_breakdown()
    multiple_origins = billing.c.origins > 1
    # O registro agregado não tem tokens por origem. Só reparte um custo que
    # reconcilia com o total registrado; fora disso preserva o evento sem atribuição.
    event_cost = case((multiple_origins, billing.c.cost), else_=UsageEvent.cost)
    models = (
        select(
            case((UsageEvent.eval_run_id.is_not(None), "evals"), else_="runs").label("source"),
            workflow_config.label("config_id"),
            UsageEvent.model_id.label("model"),
            workflow_version.label("version"),
            func.coalesce(billing.c.origin, "unknown").label("billing_origin"),
            case((multiple_origins, None), else_=UsageEvent.total_tokens).label("tokens"),
            event_cost.label("cost"),
            or_(event_cost.is_(None), func.coalesce(billing.c.unpriced, False)).label("unpriced"),
        )
        .select_from(UsageEvent)
        .outerjoin(
            billing,
            or_(billing.c.origins == 1, billing.c.total.is_not_distinct_from(UsageEvent.cost)),
        )
        .where(UsageEvent.created_at >= window.since, UsageEvent.created_at < window.until)
    )
    if parent_query is not None:
        models = models.outerjoin(parent_query, literal(True))
    embeddings = select(
        literal("embeddings").label("source"),
        EmbeddingUsage.agent_config_id.label("config_id"),
        EmbeddingUsage.model.label("model"),
        literal(None, type_=Integer).label("version"),
        _billing_origin(EmbeddingUsage.billing_source.expression).label("billing_origin"),
        EmbeddingUsage.tokens.label("tokens"),
        EmbeddingUsage.cost.label("cost"),
        EmbeddingUsage.cost.is_(None).label("unpriced"),
    ).where(EmbeddingUsage.created_at >= window.since, EmbeddingUsage.created_at < window.until)
    if filters.source == "runs":
        models = models.where(UsageEvent.eval_run_id.is_(None))
    if filters.source == "evals":
        models = models.where(UsageEvent.eval_run_id.is_not(None))
    if filters.source == "embeddings":
        events = embeddings.subquery()
    elif filters.source or filters.version is not None:
        events = models.subquery()
    else:
        events = union_all(models, embeddings).subquery()

    dimensions = (
        events.c.source,
        events.c.config_id,
        AgentConfig.name,
        AgentConfig.kind,
        events.c.model,
        events.c.version,
        events.c.billing_origin,
    )
    total_cost = func.sum(events.c.cost)
    query = (
        select(
            *dimensions,
            case(
                (func.count(events.c.tokens) == func.count(), func.sum(events.c.tokens)),
                else_=None,
            ).label("tokens"),
            total_cost.label("total_cost"),
            func.count().label("cost_events"),
            func.count().filter(events.c.unpriced).label("unpriced_events"),
        )
        .select_from(events)
        .outerjoin(AgentConfig, AgentConfig.id == events.c.config_id)
        .group_by(*dimensions)
        .order_by(total_cost.desc().nulls_last(), *dimensions)
    )
    if filters.agent_id is not None:
        query = query.where(events.c.config_id == filters.agent_id)
    if filters.kind:
        query = query.where(AgentConfig.kind == filters.kind)
    if filters.name:
        query = query.where(AgentConfig.name.icontains(filters.name, autoescape=True))
    if filters.model:
        query = query.where(events.c.model.icontains(filters.model, autoescape=True))
    if filters.version is not None:
        query = query.where(events.c.version == filters.version)
    if filters.billing_origin is not None:
        query = query.where(events.c.billing_origin == filters.billing_origin)
    return list(session.execute(query).mappings())
