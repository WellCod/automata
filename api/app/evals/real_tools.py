"""Ferramentas MCP que a suíte chama de verdade e as que os casos simulam (ADR-0064)."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from app.mcp.contracts import tool_catalog
from app.models.config import AgentConfig
from app.models.eval import EvalCase
from app.repositories.config import ConfigRepository
from app.repositories.mcp_server import McpServerRepository
from app.schemas.config import ConfigPayload
from app.schemas.eval import SuiteTool, SuiteToolsReport
from app.schemas.workflow import step_nodes


@dataclass
class _Reach:
    """Como a versão alcança uma ferramenta, somando agente, membros e etapas."""

    read_only: bool | None
    requires_confirmation: bool


def _payload(session: Session, version_id: UUID | None) -> ConfigPayload | None:
    version = ConfigRepository(session).get_version(version_id) if version_id else None
    return ConfigPayload.model_validate(version.payload) if version is not None else None


def cited_versions(
    session: Session, payload: ConfigPayload
) -> list[tuple[UUID, UUID | None, bool]]:
    """Membros e etapas do payload: config, versão que roda hoje e se ela é fixa.

    Sem versão fixa vale a vigente do citado, que é None quando ele nunca foi publicado.
    """
    cited: list[tuple[UUID, UUID | None]] = []
    if payload.team is not None:
        cited += [(member.agent_id, member.version_id) for member in payload.team.members]
    if payload.workflow is not None:
        cited += [
            (config_id, step.version_id)
            for step in step_nodes(payload.workflow.steps)
            if (config_id := step.agent_id or step.team_id) is not None
        ]
    found: list[tuple[UUID, UUID | None, bool]] = []
    for config_id, version_id in cited:
        fixed = version_id is not None
        if version_id is None:
            config = ConfigRepository(session).get_config(config_id)
            version_id = config.current_version_id if config is not None else None
        found.append((config_id, version_id, fixed))
    return found


def payloads(session: Session, payload: ConfigPayload) -> Iterator[ConfigPayload]:
    """O payload e os de quem ele cita, na versão fixada ou na vigente, como no run."""
    yield payload
    for _, version_id, _ in cited_versions(session, payload):
        nested = _payload(session, version_id)
        if nested is not None:
            yield from payloads(session, nested)


def _reachable(session: Session, version_id: UUID | None) -> dict[str, _Reach]:
    """Ferramentas MCP da versão pelo nome que o modelo vê (`<slug>_<tool>`)."""
    payload = _payload(session, version_id)
    if payload is None:
        return {}
    bindings = [binding for each in payloads(session, payload) for binding in each.mcp_servers]
    servers = {
        server.id: server
        for server in McpServerRepository(session).get_many(
            list({binding.server_id for binding in bindings})
        )
    }
    reachable: dict[str, _Reach] = {}
    for binding in bindings:
        server = servers.get(binding.server_id)
        if server is None:
            continue
        # a dica vem do que o servidor mostrou por último, não do contrato aprovado
        observed = tool_catalog(server.observed_tools or server.tools_snapshot)
        for tool_name in binding.tools or []:
            name = f"{server.slug}_{tool_name}"
            known = observed.get(tool_name)
            confirms = tool_name in binding.require_confirmation
            reach = reachable.setdefault(name, _Reach(known.read_only if known else None, confirms))
            # basta um agente chamar sem pedir aprovação para a ferramenta executar
            reach.requires_confirmation = reach.requires_confirmation and confirms
    return reachable


def exposed_tools(session: Session, version_id: UUID) -> tuple[list[str], list[str]]:
    """Para o link de teste (ADR-0059): as que alteram dados e rodam, e as que ficam de fora.

    Ficam de fora as que pedem aprovação. Sem dica do servidor, a ferramenta conta como quem
    altera dados, como no relatório da suíte.
    """
    reachable = sorted(_reachable(session, version_id).items())
    writes = [
        name for name, reach in reachable if not reach.requires_confirmation and not reach.read_only
    ]
    return writes, [name for name, reach in reachable if reach.requires_confirmation]


def report(session: Session, version_id: UUID | None, cases: list[EvalCase]) -> SuiteToolsReport:
    """O que a suíte executa de verdade nesta versão.

    Sem dica do servidor a ferramenta conta como quem altera dados: calar seria pior do que
    pedir um aceite a mais.
    """
    reachable = _reachable(session, version_id)
    tools = []
    for name, reach in sorted(reachable.items()):
        simulated_cases = sum(1 for case in cases if name in case.tool_responses)
        tools.append(
            SuiteTool(
                name=name,
                read_only=reach.read_only,
                requires_confirmation=reach.requires_confirmation,
                simulated_cases=simulated_cases,
                real=not reach.requires_confirmation and simulated_cases < len(cases),
            )
        )
    simulated = {name for case in cases for name in case.tool_responses}
    return SuiteToolsReport(
        version_id=version_id,
        total_cases=len(cases),
        tools=tools,
        real=[tool.name for tool in tools if tool.real],
        writes=[tool.name for tool in tools if tool.real and not tool.read_only],
        unmatched=sorted(simulated - reachable.keys()),
    )


def simulation_problem(session: Session, config: AgentConfig, names: Iterable[str]) -> str | None:
    """Motivo de não aceitar as simulações do caso, ou None.

    Nome errado não simularia nada, e a ferramenta de verdade seria chamada sem ninguém notar.
    """
    wanted = set(names)
    if not wanted:
        return None
    known = {
        name
        for version_id in (config.draft_version_id, config.current_version_id)
        for name in _reachable(session, version_id)
    }
    missing = sorted(wanted - known)
    if not missing:
        return None
    return f"ferramentas MCP que o agente não usa: {', '.join(missing)}"
