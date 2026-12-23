"""Gate de publicação por suíte verde (ADR-0015).

Cada rascunho salvo é uma versão nova, então o resultado vale para o
`draft_version_id` atual e nenhum outro: editar o rascunho invalida a execução
anterior sem precisar comparar payload. Os casos ficam fora da versão, então o
resultado também precisa ser da suíte como ela está agora.
"""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.evals.service import snapshot
from app.models.config import AgentConfig
from app.models.eval import WHOLE_SUITE, EvalRun
from app.repositories.eval import EvalCaseRepository
from app.schemas.eval import EvalCaseInput


@dataclass
class GateVerdict:
    """Se o rascunho pode ser publicado, o motivo da recusa e a execução que decidiu."""

    ok: bool
    reason: str | None
    run: EvalRun | None


def latest_run(session: Session, config: AgentConfig) -> EvalRun | None:
    """Execução mais recente sobre o rascunho atual, de qualquer origem."""
    if config.draft_version_id is None:
        return None
    stmt = (
        select(EvalRun)
        .where(EvalRun.version_id == config.draft_version_id, *WHOLE_SUITE)
        .order_by(EvalRun.created_at.desc())
        .limit(1)
    )
    return session.scalars(stmt).first()


def cases_changed(session: Session, config: AgentConfig, run: EvalRun) -> bool:
    """Se algum caso entrou, saiu ou mudou depois da execução; a ordem não conta."""
    current = snapshot(EvalCaseRepository(session).list_by_config(config.id))
    return _by_id(current) != _by_id(run.cases)


def _by_id(cases: list[dict[str, Any]]) -> dict[str, EvalCaseInput]:
    """Casos com os padrões preenchidos.

    Campo novo com o valor padrão não é mudança: comparar o JSON cru invalidaria a suíte
    verde de antes da atualização.
    """
    return {case["id"]: EvalCaseInput.model_validate(case) for case in cases}


def draft_verdict(session: Session, config: AgentConfig) -> GateVerdict:
    """Libera a publicação só com todos os casos aprovados; não avaliado também barra."""
    if config.draft_version_id is None:
        return GateVerdict(False, "não há rascunho para publicar", None)
    run = latest_run(session, config)
    if run is None:
        return GateVerdict(False, "a suíte ainda não rodou no rascunho atual", None)
    if run.status in ("queued", "running"):
        return GateVerdict(False, "a suíte ainda está rodando no rascunho atual", run)
    if run.status == "failed":
        return GateVerdict(False, "a última execução no rascunho atual falhou", run)
    if run.total == 0 or run.passed != run.total:
        pending = run.total - run.passed
        return GateVerdict(
            False, f"{pending} de {run.total} casos não passaram no rascunho atual", run
        )
    if run.content_expired_at is not None:
        # a retenção apagou os casos congelados: não dá para saber se a suíte é a mesma
        return GateVerdict(False, "o resultado da suíte expirou; rode de novo", run)
    if cases_changed(session, config, run):
        return GateVerdict(False, "os casos mudaram depois da última execução; rode de novo", run)
    return GateVerdict(True, None, run)
