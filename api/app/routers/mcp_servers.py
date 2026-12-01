import logging
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool

from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.mcp.client import McpUnavailable, discover_tools
from app.mcp.egress import EgressDenied, check_mcp_url, mcp_origin, public_mcp_url
from app.models.mcp_server import McpServer
from app.repositories.mcp_server import McpServerRepository
from app.schemas.mcp_server import McpServerInput, McpServerResponse, McpToolInfo
from app.secrets import SecretsKeyMissing, encrypt_json


class McpServerRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                # Os detalhes padrão podem incluir o corpo ou os valores dos headers.
                raise HTTPException(status_code=422, detail="Configuração MCP inválida") from exc

        return handle


router = APIRouter(
    prefix="/api/v1/mcp-servers",
    tags=["mcp-servers"],
    dependencies=[Depends(require_scopes(Scope.MCP_SERVERS_READ))],
    route_class=McpServerRoute,
)
logger = logging.getLogger(__name__)

_WRITE = [Depends(require_scopes(Scope.MCP_SERVERS_WRITE))]


def to_response(s: McpServer) -> McpServerResponse:
    """Servidor com o nome dos headers, nunca os valores, e o retrato das tools."""
    tools = (
        [McpToolInfo.model_validate(tool) for tool in s.tools_snapshot]
        if s.tools_snapshot is not None
        else None
    )
    return McpServerResponse(
        id=s.id,
        name=s.name,
        slug=s.slug,
        url=public_mcp_url(s.url),
        timeout_seconds=s.timeout_seconds,
        header_names=list(s.header_names),
        tools=tools,
        tools_discovered_at=s.tools_discovered_at,
        updated_by=s.updated_by,
        created_at=s.created_at,
        updated_at=s.updated_at,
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
    server_repo.delete(_get_or_404(server_repo, server_id))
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
    server.tools_snapshot = [tool.model_dump(mode="json") for tool in tools]
    server.tools_discovered_at = datetime.now(UTC)
    await run_in_threadpool(session.commit)
    await run_in_threadpool(session.refresh, server)
    logger.info("tools mcp descobertas", extra={"server_id": str(server_id), "count": len(tools)})
    return to_response(server)
