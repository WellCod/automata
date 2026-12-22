"""Versão em que um run pausou, para o continue retomar nela e não na vigente."""

import asyncio
from dataclasses import dataclass, field
from uuid import UUID

from agno.factory import RequestContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_engine
from app.models.run import AgentRun


@dataclass(frozen=True)
class PausedVersions:
    """`version_id` do componente e, em time, a versão em que cada membro rodava."""

    version_id: UUID | None = None
    members: dict[UUID, UUID] = field(default_factory=dict)


def _load(config_id: UUID, run_id: str, session_id: str | None) -> PausedVersions | None:
    with Session(get_engine()) as session:
        run = session.scalars(
            select(AgentRun)
            .where(
                AgentRun.agent_config_id == config_id,
                AgentRun.run_id == run_id,
                AgentRun.session_id == session_id,
                AgentRun.status == "paused",
            )
            .order_by(AgentRun.created_at.desc())
            .limit(1)
        ).first()
        if run is None:
            return None
        members = {
            UUID(member_id): UUID(version_id)
            for pending in run.pending_tools or []
            for member_id, version_id in (pending.get("member_versions") or {}).items()
        }
        return PausedVersions(run.version_id, members)


def is_continue(ctx: RequestContext) -> bool:
    """Se a request é o continue de um run. Na fila durável não há request."""
    request = ctx.request
    return bool(
        request and request.method == "POST" and request.url.path.rstrip("/").endswith("/continue")
    )


async def paused_versions(ctx: RequestContext, config_id: UUID) -> PausedVersions | None:
    """Versões do run pausado que o continue retoma; None fora do continue ou sem pausa.

    Quem pode retomar é conferido depois, pela rota do AgentOS (dono da sessão) e pelo
    guard do continue: aqui só se escolhe a versão montada.
    """
    if not is_continue(ctx):
        return None
    run_id = ctx.request.path_params["run_id"]
    return await asyncio.to_thread(_load, config_id, run_id, ctx.session_id)
