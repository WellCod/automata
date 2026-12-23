import logging
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool

from app.audit import note
from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.mcp.client import McpUnavailable, discover_tools
from app.mcp.contracts import changed_contract, contract_revision, tool_catalog
from app.mcp.egress import EgressDenied, check_mcp_url, mcp_origin, public_mcp_url
from app.models.mcp_server import McpServer, McpToolReviewApproval
from app.privacy import redact_data
from app.repositories.config import ConfigRepository
from app.repositories.mcp_server import McpServerRepository
from app.repositories.user import emails_by_id
from app.schemas.mcp_server import (
    McpServerInput,
    McpServerResponse,
    McpToolApproval,
    McpToolChange,
    McpToolImpact,
    McpToolInfo,
    McpToolReviewApprover,
    McpToolReviewPage,
    McpToolReviewRecord,
)
from app.schemas.names import NAME_TOO_LONG
from app.secrets import SecretsKeyMissing, encrypt_json
from app.services.dependencies import mcp_tool_impact


class McpServerRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                # Os detalhes padrão podem incluir o corpo ou os valores dos headers.
                name_too_long = any(error["type"] == "name_too_long" for error in exc.errors())
                detail = NAME_TOO_LONG if name_too_long else "Configuração MCP inválida"
                raise HTTPException(status_code=422, detail=detail) from exc

        return handle


router = APIRouter(
    prefix="/api/v1/mcp-servers",
    tags=["mcp-servers"],
    dependencies=[Depends(require_scopes(Scope.MCP_SERVERS_READ))],
    route_class=McpServerRoute,
)
logger = logging.getLogger(__name__)

_WRITE = [Depends(require_scopes(Scope.MCP_SERVERS_WRITE))]
_HISTORY_READ = [Depends(require_scopes(Scope.AUDIT_READ))]


def to_response(s: McpServer) -> McpServerResponse:
    """Servidor com o nome dos headers, nunca os valores, e o retrato das tools."""
    approved = tool_catalog(s.tools_snapshot)
    observed = tool_catalog(s.observed_tools if s.observed_tools is not None else s.tools_snapshot)
    changes = [
        McpToolChange(
            name=name,
            approved=_public_contract(approved[name]) if name in approved else None,
            observed=_public_contract(tool),
            revision=contract_revision(tool),
        )
        for name, tool in observed.items()
        if changed_contract(approved.get(name), tool)
    ]
    tools = [_public_contract(tool) for name, tool in approved.items() if name in observed]
    return McpServerResponse(
        id=s.id,
        name=s.name,
        slug=s.slug,
        url=public_mcp_url(s.url),
        timeout_seconds=s.timeout_seconds,
        header_names=list(s.header_names),
        tools=tools if s.tools_snapshot is not None else None,
        tool_changes=changes,
        tools_discovered_at=s.tools_discovered_at,
        updated_by=s.updated_by,
        created_at=s.created_at,
        updated_at=s.updated_at,
    )


def _public_contract(tool: McpToolInfo) -> McpToolInfo:
    return McpToolInfo(
        name=tool.name,
        description=redact_data(tool.description, personal=True),
        input_schema=redact_data(tool.input_schema, personal=True),
        read_only=tool.read_only,
    )


def actor(request: Request) -> str:
    """Quem fez a escrita; "panel" quando a requisição não traz usuário."""
    return str(getattr(request.state, "user_id", None) or "panel")


def _apply(server: McpServer, body: McpServerInput, author: str) -> None:
    """Copia o corpo para o servidor, conferindo a URL e cifrando os headers.

    `headers` ausente mantém os gravados; vazio apaga.
    """
    url = str(body.url)
    try:
        check_mcp_url(url)
        if (
            server.headers_encrypted
            and body.headers is None
            and mcp_origin(server.url) != mcp_origin(url)
        ):
            raise EgressDenied("Para trocar a origem, substitua ou remova os headers salvos.")
        if body.headers is not None:
            server.headers_encrypted = encrypt_json(body.headers) if body.headers else None
            server.header_names = sorted(body.headers)
    except (EgressDenied, SecretsKeyMissing) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if server.url != url:
        # tools descobertas valem para a URL antiga
        server.tools_snapshot = None
        server.observed_tools = None
        server.tools_discovered_at = None
    server.name = body.name
    server.slug = body.slug
    server.url = url
    server.timeout_seconds = body.timeout_seconds
    server.updated_by = author


def _get_or_404(server_repo: McpServerRepository, server_id: UUID) -> McpServer:
    server = server_repo.get(server_id)
    if server is None:
        raise HTTPException(status_code=404, detail="Servidor MCP não encontrado")
    return server


@router.get("", response_model=list[McpServerResponse])
def list_servers(session: SessionDep) -> list[McpServerResponse]:
    return [to_response(server) for server in McpServerRepository(session).list_all()]


@router.get("/{server_id}", response_model=McpServerResponse)
def get_server(server_id: UUID, session: SessionDep) -> McpServerResponse:
    return to_response(_get_or_404(McpServerRepository(session), server_id))


@router.post("", response_model=McpServerResponse, status_code=201, dependencies=_WRITE)
def create_server(body: McpServerInput, session: SessionDep, request: Request) -> McpServerResponse:
    server_repo = McpServerRepository(session)
    if server_repo.find_conflict(body.name, body.slug) is not None:
        raise HTTPException(status_code=409, detail="Já existe servidor com esse nome ou slug")
    server = McpServer(header_names=[], url="")
    _apply(server, body, actor(request))
    server_repo.add(server)
    session.commit()
    session.refresh(server)
    logger.info("mcp server criado", extra={"server_id": str(server.id), "slug": server.slug})
    return to_response(server)


@router.put("/{server_id}", response_model=McpServerResponse, dependencies=_WRITE)
def update_server(
    server_id: UUID, body: McpServerInput, session: SessionDep, request: Request
) -> McpServerResponse:
    server_repo = McpServerRepository(session)
    server = _get_or_404(server_repo, server_id)
    if server_repo.find_conflict(body.name, body.slug, exclude=server_id) is not None:
        raise HTTPException(status_code=409, detail="Já existe servidor com esse nome ou slug")
    _apply(server, body, actor(request))
    session.commit()
    session.refresh(server)
    logger.info("mcp server alterado", extra={"server_id": str(server.id)})
    return to_response(server)


@router.delete("/{server_id}", status_code=204, dependencies=_WRITE)
def delete_server(server_id: UUID, session: SessionDep) -> None:
    server_repo = McpServerRepository(session)
    server = session.get(McpServer, server_id, with_for_update=True)
    if server is None:
        raise HTTPException(status_code=404, detail="Servidor MCP não encontrado")
    dependents = mcp_tool_impact(ConfigRepository(session), server_id, None)
    if dependents:
        names = ", ".join(item.name for item in dependents)
        raise HTTPException(status_code=409, detail=f"Servidor MCP em uso por: {names}")
    server_repo.delete(server)
    session.commit()
    logger.info("mcp server removido", extra={"server_id": str(server_id)})


@router.post(
    "/{server_id}/discover",
    response_model=McpServerResponse,
    dependencies=[Depends(require_scopes(Scope.CONFIGS_WRITE))],
)
async def discover(server_id: UUID, session: SessionDep) -> McpServerResponse:
    """Testa a conexão e salva o retrato das tools do servidor.

    Liberado para quem edita agentes (não só owner): não muda URL nem
    credencial, só atualiza a lista de tools que o painel oferece.
    """
    server_repo = McpServerRepository(session)
    server = await run_in_threadpool(_get_or_404, server_repo, server_id)
    try:
        tools = await discover_tools(server)
    except (McpUnavailable, EgressDenied, SecretsKeyMissing) as exc:
        logger.warning("descoberta mcp falhou", extra={"server_id": str(server_id)})
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return await run_in_threadpool(_save_discovery, session, server_id, server.updated_at, tools)


def _locked_server(session: SessionDep, server_id: UUID, updated_at: datetime) -> McpServer:
    server = session.get(McpServer, server_id, populate_existing=True, with_for_update=True)
    if server is None:
        raise HTTPException(status_code=404, detail="Servidor MCP não encontrado")
    if server.updated_at != updated_at:
        raise HTTPException(status_code=409, detail="O servidor mudou. Teste a conexão novamente.")
    return server


def _save_discovery(
    session: SessionDep, server_id: UUID, updated_at: datetime, tools: list[McpToolInfo]
) -> McpServerResponse:
    server = _locked_server(session, server_id, updated_at)
    if server.tools_snapshot is None:
        server.tools_snapshot = []
    server.observed_tools = [tool.model_dump(mode="json") for tool in tools]
    server.tools_discovered_at = datetime.now(UTC)
    session.commit()
    return to_response(server)


@router.get("/{server_id}/tool-impact", dependencies=[Depends(require_scopes(Scope.CONFIGS_READ))])
def tool_impact(server_id: UUID, tool: str, session: SessionDep) -> list[McpToolImpact]:
    _get_or_404(McpServerRepository(session), server_id)
    return mcp_tool_impact(ConfigRepository(session), server_id, tool)


@router.get("/{server_id}/tool-review-approvers", dependencies=_HISTORY_READ)
def tool_review_approvers(server_id: UUID, session: SessionDep) -> list[McpToolReviewApprover]:
    repo = McpServerRepository(session)
    _get_or_404(repo, server_id)
    actors = repo.review_approvers(server_id)
    emails = emails_by_id(session, actors)
    return [
        McpToolReviewApprover(id=actor_id, email=emails.get(actor_id))
        for actor_id in sorted(
            actors, key=lambda value: ((emails.get(value) or value).casefold(), value)
        )
    ]


@router.get("/{server_id}/tool-review-history", dependencies=_HISTORY_READ)
def tool_review_history(
    server_id: UUID,
    session: SessionDep,
    cursor: UUID | None = None,
    limit: int = Query(default=10, ge=1, le=50),
    approver: str | None = Query(default=None, min_length=1, max_length=255),
) -> McpToolReviewPage:
    repo = McpServerRepository(session)
    _get_or_404(repo, server_id)
    rows = repo.review_history(server_id, before=cursor, limit=limit + 1, approver=approver)
    page = rows[:limit]
    labels = emails_by_id(session, {row.approved_by for row in page})
    return McpToolReviewPage(
        items=[
            McpToolReviewRecord(
                id=row.id,
                approved_at=row.approved_at,
                approved_by=row.approved_by,
                approver_email=labels.get(row.approved_by),
                before=McpToolInfo.model_validate(row.previous_contract)
                if row.previous_contract
                else None,
                after=McpToolInfo.model_validate(row.approved_contract),
            )
            for row in page
        ],
        next_cursor=page[-1].id if len(rows) > limit else None,
    )


@router.post("/{server_id}/approve-tool-change", dependencies=_WRITE)
async def approve_tool_change(
    server_id: UUID, body: McpToolApproval, session: SessionDep, request: Request
) -> McpServerResponse:
    server = await run_in_threadpool(_get_or_404, McpServerRepository(session), server_id)
    try:
        tools = await discover_tools(server)
    except (McpUnavailable, EgressDenied, SecretsKeyMissing) as exc:
        raise HTTPException(
            status_code=502, detail="Não foi possível verificar o contrato MCP."
        ) from exc
    return await run_in_threadpool(
        _approve_change, session, server_id, server.updated_at, body, tools, request
    )


def _approve_change(
    session: SessionDep,
    server_id: UUID,
    updated_at: datetime,
    body: McpToolApproval,
    tools: list[McpToolInfo],
    request: Request,
) -> McpServerResponse:
    server = _locked_server(session, server_id, updated_at)
    approved = tool_catalog(server.tools_snapshot)
    observed = {tool.name: tool for tool in tools}
    current = observed.get(body.name)
    previous = approved.get(body.name)
    if (
        current is None
        or not changed_contract(previous, current)
        or contract_revision(current) != body.revision
    ):
        raise HTTPException(status_code=409, detail="O contrato mudou. Teste a conexão novamente.")
    approved[body.name] = current
    server.tools_snapshot = [tool.model_dump(mode="json") for tool in approved.values()]
    server.observed_tools = [tool.model_dump(mode="json") for tool in tools]
    server.tools_discovered_at = datetime.now(UTC)
    server.updated_by = actor(request)
    session.add(
        McpToolReviewApproval(
            server_id=server.id,
            approved_by=server.updated_by,
            approved_at=server.tools_discovered_at,
            previous_contract=(
                redact_data(previous.model_dump(mode="json"), personal=True) if previous else {}
            ),
            approved_contract=redact_data(current.model_dump(mode="json"), personal=True),
        )
    )
    note(request, tool=body.name, approved_revision=body.revision)
    session.commit()
    return to_response(server)
