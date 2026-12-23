"""Criação de uma execução da suíte, comum ao painel, aos tokens de integração e ao agendamento.

A rota só traduz o `EvalRunRefused` em HTTP; o agendamento registra o motivo e
segue para o próximo horário. Quem chama agenda o `execute(run.id)`.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.capabilities import get_capabilities
from app.agents.models_map import demo_replay
from app.models.config import AgentConfig, AgentConfigVersion
from app.models.eval import EvalCase, EvalRun
from app.repositories.config import ConfigRepository
from app.repositories.eval import EvalCaseRepository, EvalRunRepository
from app.schemas.eval import EvalRunCreate, EvalTrigger


class EvalRunRefused(Exception):
    """Execução recusada, com o status HTTP que a rota devolve e o motivo legível."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def check_judge(cases: list[EvalCase], judge_model: str | None) -> None:
    """Recusa juiz sem saída estruturada e suíte com caso de juiz sem modelo escolhido."""
    if judge_model is not None:
        try:
            capabilities = get_capabilities(judge_model)
        except ValueError as exc:
            raise EvalRunRefused(422, str(exc)) from exc
        # o juiz responde num schema (aprovado e motivo): sem saída estruturada ele não decide
        if not capabilities.structured_output:
            raise EvalRunRefused(422, f"'{judge_model}' não tem saída estruturada para julgar")
        return
    has_judge = any(check.get("type") == "judge" for case in cases for check in case.checks)
    # no modo demo o juiz não roda, então a falta de modelo não impede a execução
    if has_judge and not demo_replay():
        raise EvalRunRefused(422, "Escolha o modelo do juiz: há casos com juiz")


def resolve_version(config: AgentConfig, body: EvalRunCreate) -> UUID:
    """Versão testada pelo apelido do alvo; sem apelido, a pedida ou o rascunho ou a vigente."""
    if body.target == "draft":
        if config.draft_version_id is None:
            raise EvalRunRefused(422, "Config sem rascunho para testar")
        return config.draft_version_id
    if body.target == "current":
        if config.current_version_id is None:
            raise EvalRunRefused(422, "Config sem versão publicada para testar")
        return config.current_version_id
    version_id = body.version_id or config.draft_version_id or config.current_version_id
    if version_id is None:
        raise EvalRunRefused(422, "Config sem versão para testar")
    return version_id


def _lock_config(session: Session, config: AgentConfig) -> AgentConfig:
    # Serializa o enfileiramento e relê o rascunho depois de obter o lock.
    stmt = (
        select(AgentConfig)
        .where(AgentConfig.id == config.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    locked = session.scalar(stmt)
    if locked is None:
        raise EvalRunRefused(404, "Config não encontrada")
    return locked


def snapshot(cases: list[EvalCase]) -> list[dict[str, Any]]:
    """Casos congelados na execução: editar a suíte depois não muda o que rodou."""
    return [
        {
            "id": str(case.id),
            "name": case.name,
            "input": case.input,
            "context": case.context,
            "checks": case.checks,
            "tool_responses": case.tool_responses,
        }
        for case in cases
    ]


def prepare_run(
    session: Session, config: AgentConfig, body: EvalRunCreate
) -> tuple[AgentConfig, AgentConfigVersion, list[EvalCase]]:
    """Trava o config e confere tudo que impede uma execução de entrar na fila."""
    config = _lock_config(session, config)
    if config.archived_at is not None:
        raise EvalRunRefused(409, "Config arquivado: desarquive antes de rodar a suíte")
    version = ConfigRepository(session).get_version(resolve_version(config, body))
    if version is None or version.config_id != config.id:
        raise EvalRunRefused(422, "Versão não é desta config")
    cases = EvalCaseRepository(session).list_by_config(config.id)
    if not cases:
        raise EvalRunRefused(422, "Suíte sem casos")
    check_judge(cases, body.judge_model)
    if EvalRunRepository(session).active(config.id) is not None:
        raise EvalRunRefused(409, "Já há uma execução em andamento")
    return config, version, cases


def create_run(
    session: Session,
    config: AgentConfig,
    body: EvalRunCreate,
    *,
    actor: str,
    trigger: EvalTrigger,
    commit: bool = True,
) -> EvalRun:
    """Valida e grava a execução na fila; não roda nada.

    `commit=False` deixa o commit para quem chama: o agendamento grava a execução e
    o próximo horário juntos, com a linha do agendamento ainda travada.
    """
    config, version, cases = prepare_run(session, config, body)
    run = EvalRunRepository(session).add(
        EvalRun(
            agent_config_id=config.id,
            version_id=version.id,
            status="queued",
            total=len(cases),
            cases=snapshot(cases),
            judge_model=body.judge_model,
            started_by=actor,
            trigger=trigger,
            target=body.target,
        )
    )
    if commit:
        session.commit()
        session.refresh(run)
    return run


def retry_case(
    session: Session, config: AgentConfig, run_id: UUID, case_id: UUID, *, actor: str
) -> EvalRun:
    """Enfileira apenas o caso reprovado, com a entrada e os critérios da suíte original."""
    config = _lock_config(session, config)
    runs = EvalRunRepository(session)
    source = session.get(EvalRun, run_id, with_for_update=True, populate_existing=True)
    if (
        source is None
        or source.agent_config_id != config.id
        or source.is_case_retry
        # o retry rodaria com o modelo da versão, e não com o que falhou
        or source.comparison_id is not None
    ):
        raise EvalRunRefused(404, "Execução da suíte não encontrada")
    if source.content_expired_at is not None:
        raise EvalRunRefused(409, "O conteúdo deste teste expirou. Rode a suíte novamente.")
    if config.draft_version_id != source.version_id:
        raise EvalRunRefused(409, "O rascunho mudou. Rode a suíte no rascunho atual.")
    if source.status != "completed" or not runs.case_failed(source.id, case_id):
        raise EvalRunRefused(422, "O caso precisa ter falhado na execução da suíte")
    frozen_case = next((case for case in source.cases if case["id"] == str(case_id)), None)
    if frozen_case is None:
        raise EvalRunRefused(404, "Caso de teste não encontrado nessa execução")
    if runs.active(config.id) is not None:
        raise EvalRunRefused(409, "Já há uma execução em andamento")
    run = runs.add(
        EvalRun(
            agent_config_id=config.id,
            version_id=source.version_id,
            status="queued",
            total=1,
            cases=[frozen_case],
            judge_model=source.judge_model,
            started_by=actor,
            trigger="manual",
            is_case_retry=True,
        )
    )
    session.commit()
    session.refresh(run)
    return run
