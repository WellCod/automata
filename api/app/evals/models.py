"""A mesma suíte em vários modelos (ADR-0064).

Cada modelo é uma execução comum da suíte na mesma versão, com o modelo trocado só em
memória. Elas ficam ligadas por `comparison_id` e não contam como resultado da suíte.
"""

import uuid
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.capabilities import validate_capabilities
from app.agents.models_map import has_provider_key
from app.agents.shutdowns import is_retired
from app.evals.runner import execute
from app.evals.service import EvalRunRefused, prepare_run, snapshot
from app.models.config import AgentConfig
from app.models.eval import EvalResult, EvalRun
from app.schemas.config import ConfigKind, ConfigPayload
from app.schemas.eval import EvalRunCreate, ModelComparisonCreate


def _model_problems(model_id: str, payload: ConfigPayload) -> list[str]:
    """Por que o modelo não serve: fora da matriz, sem capability, desligado ou sem chave."""
    try:
        problems = validate_capabilities(model_id, payload.capabilities)
    except ValueError as exc:
        return [str(exc)]
    if is_retired(model_id):
        problems.append(f"'{model_id}' foi desligado pelo provedor")
    if not has_provider_key(model_id):
        problems.append(f"'{model_id}' está sem chave do provedor na instância")
    return problems


def create_comparison(
    session: Session, config: AgentConfig, body: ModelComparisonCreate, *, actor: str
) -> list[EvalRun]:
    """Valida e enfileira uma execução por modelo, na ordem pedida; não roda nada."""
    if config.kind == ConfigKind.workflow:
        raise EvalRunRefused(422, "workflow não tem modelo próprio para comparar")
    config, version, cases = prepare_run(
        session, config, EvalRunCreate(version_id=body.version_id, judge_model=body.judge_model)
    )
    payload = ConfigPayload.model_validate(version.payload)
    problems = [problem for model in body.models for problem in _model_problems(model, payload)]
    if problems:
        raise EvalRunRefused(422, "; ".join(problems))
    comparison_id = uuid.uuid4()
    frozen_cases = snapshot(cases)
    now = datetime.now(UTC)
    runs = [
        EvalRun(
            agent_config_id=config.id,
            version_id=version.id,
            status="queued",
            total=len(cases),
            cases=frozen_cases,
            judge_model=body.judge_model,
            started_by=actor,
            trigger="manual",
            comparison_id=comparison_id,
            model_id=model_id,
            # um microssegundo entre elas guarda a ordem em que os modelos foram pedidos
            created_at=now + timedelta(microseconds=position),
        )
        for position, model_id in enumerate(body.models)
    ]
    session.add_all(runs)
    session.commit()
    for run in runs:
        session.refresh(run)
    return runs


async def execute_comparison(run_ids: list[UUID]) -> None:
    """Um modelo por vez: em paralelo, o tempo de um pesaria no do outro."""
    for run_id in run_ids:
        # `execute` nunca levanta: o modelo que não monta falha sozinho e o próximo roda
        await execute(run_id)


def comparison_runs(session: Session, config_id: UUID, comparison_id: UUID) -> list[EvalRun]:
    stmt = select(EvalRun).where(
        EvalRun.agent_config_id == config_id, EvalRun.comparison_id == comparison_id
    )
    return list(session.scalars(stmt.order_by(EvalRun.created_at)))


def recent_comparisons(session: Session, config_id: UUID, limit: int = 5) -> list[UUID]:
    """Comparações mais recentes do config, da mais nova para a mais antiga."""
    stmt = (
        select(EvalRun.comparison_id)
        .where(EvalRun.agent_config_id == config_id, EvalRun.comparison_id.is_not(None))
        .group_by(EvalRun.comparison_id)
        .order_by(func.max(EvalRun.created_at).desc())
        .limit(limit)
    )
    return [comparison_id for comparison_id in session.scalars(stmt) if comparison_id is not None]


def average_duration(session: Session, run_id: UUID) -> int | None:
    """Média por caso dos que rodaram, em milissegundos."""
    average = session.scalar(
        select(func.avg(EvalResult.duration_ms)).where(EvalResult.eval_run_id == run_id)
    )
    return round(average) if average is not None else None
