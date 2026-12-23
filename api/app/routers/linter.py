from fastapi import APIRouter, Depends

from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.linter.delegation import MemberText, lint_delegation
from app.linter.prompt import LintWarning, lint_payload
from app.repositories.config import ConfigRepository
from app.schemas.config import ConfigPayload, TeamSettings

router = APIRouter(
    prefix="/api/v1/linter",
    tags=["linter"],
    dependencies=[Depends(require_scopes(Scope.CONFIGS_READ))],
)


def _members(session: SessionDep, team: TeamSettings) -> list[MemberText]:
    """Nome e descrição da versão que o time usaria: a fixada ou a vigente do agente.

    Membro sem versão publicada fica de fora: salvar o time já recusa com o motivo.
    """
    config_repo = ConfigRepository(session)
    members = []
    for member in team.members:
        agent = config_repo.get_config(member.agent_id)
        version_id = member.version_id or (agent.current_version_id if agent else None)
        version = config_repo.get_version(version_id) if version_id is not None else None
        if version is not None and version.config_id == member.agent_id:
            members.append(MemberText(version.name, version.description))
    return members


@router.post("", response_model=list[LintWarning])
def run_linter(payload: ConfigPayload, session: SessionDep) -> list[LintWarning]:
    """Avisos sobre as instruções e, no time, sobre os membros que o líder escolhe."""
    warnings = lint_payload(payload)
    if payload.team is not None:
        warnings += lint_delegation(payload, _members(session, payload.team))
    return warnings
