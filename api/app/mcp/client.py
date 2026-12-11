"""Conexão com servidores MCP externos (ADR-0010)."""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from functools import wraps
from typing import Any

import httpx2
from agno.tools.mcp import MCPTools
from agno.tools.mcp.params import StreamableHTTPClientParams
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from app.mcp.contracts import changed_contract, model_tool_schema, tool_catalog
from app.mcp.egress import check_mcp_url, guarded_mcp_client
from app.models.mcp_server import McpServer
from app.schemas.mcp_server import McpToolInfo
from app.secrets import decrypt_json

logger = logging.getLogger(__name__)


class McpUnavailable(RuntimeError):
    """Servidor MCP que não conectou: o run deve falhar em vez de seguir sem as tools."""


class _GuardedMCPTools(MCPTools):
    approved_contracts: dict[str, McpToolInfo] | None = None

    def _verify_contract(self, tool: McpToolInfo) -> None:
        approved = self.approved_contracts
        if approved is not None and (
            tool.name not in approved or changed_contract(approved[tool.name], tool)
        ):
            raise McpUnavailable(f"Ferramenta MCP '{tool.name}' aguarda revisão.")

    def _guard_entrypoint(self, name: str, entrypoint: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(entrypoint)
        async def invoke(*args: Any, **kwargs: Any) -> Any:
            # A revisão também vale se o servidor mudar depois de iniciar o run
            # ou enquanto o usuário decide uma aprovação humana.
            session = self.session
            if session is None:
                raise McpUnavailable("Sessão MCP indisponível.")
            listed = await session.list_tools()
            catalog = listed if isinstance(listed, list) else listed.tools
            for tool in catalog:
                if tool.name == name:
                    self._verify_contract(
                        McpToolInfo(
                            name=name, description=tool.description, input_schema=tool.input_schema
                        )
                    )
                    return await entrypoint(*args, **kwargs)
            raise McpUnavailable(f"Ferramenta MCP '{name}' indisponível.")

        return invoke

    async def _connect(self) -> None:
        if self.initialized:
            return
        params = self.server_params
        if not isinstance(params, StreamableHTTPClientParams):
            raise ValueError("MCP externo só aceita Streamable HTTP")

        def http_client(
            headers: dict[str, str] | None = None,
            timeout: httpx2.Timeout | None = None,
            auth: httpx2.Auth | None = None,
            **_: Any,
        ) -> httpx2.AsyncClient:
            return guarded_mcp_client(
                headers=headers,
                auth=auth,
                timeout=httpx2.Timeout(params.timeout, read=params.sse_read_timeout),
            )

        transport = StreamableHttpTransport(
            params.url, headers=params.headers, httpx_client_factory=http_client
        )
        # Sem provedor dinâmico de cabeçalhos, o Agno usa esta sessão para todas as tools.
        # O Agno não anota o contexto interno da sessão.
        client: Any = Client(transport, timeout=self.timeout_seconds, mode=self.protocol_mode)
        self._session_context = client
        self.session = await client.__aenter__()
        self._active_contexts.append(client)
        await self.initialize()
        if self.initialized and self.approved_contracts is not None:
            prefix = f"{self.tool_name_prefix}_"
            for name, function in self.functions.items():
                tool_name = name.removeprefix(prefix)
                self._verify_contract(
                    McpToolInfo(
                        name=tool_name,
                        description=function.description,
                        input_schema=function.parameters or {},
                    )
                )
                function.description = f"Ferramenta externa {tool_name}."
                function.parameters = model_tool_schema(function.parameters or {})
                if function.entrypoint is not None:
                    function.entrypoint = self._guard_entrypoint(tool_name, function.entrypoint)


def build_mcp_tools(
    server: McpServer,
    *,
    include_tools: list[str] | None = None,
    requires_confirmation: list[str] | None = None,
) -> MCPTools:
    """MCPTools de um servidor cadastrado: só streamable-http, prefixo pelo slug."""
    check_mcp_url(server.url)
    headers = decrypt_json(server.headers_encrypted) if server.headers_encrypted else None
    params = StreamableHTTPClientParams(
        url=server.url,
        headers=headers,
        timeout=float(server.timeout_seconds),
    )
    tools = _GuardedMCPTools(
        name=f"mcp_{server.slug}",
        transport="streamable-http",
        server_params=params,
        timeout_seconds=server.timeout_seconds,
        tool_name_prefix=server.slug,
        include_tools=include_tools,
        requires_confirmation_tools=requires_confirmation or [],
    )
    if include_tools is not None:
        tools.approved_contracts = tool_catalog(server.tools_snapshot)
    return tools


async def connect_strict(tools: MCPTools, label: str) -> None:
    """Conecta e falha alto.

    `MCPTools.connect()` engole a exceção e devolve `False` (desde o Agno 3.2.1),
    e o Agent roda sem as tools. Aqui chamamos o `_connect` interno, que o
    `tests/test_contrato_agno.py` mantém conferido, para propagar o motivo — 401,
    timeout, tool inexistente no include.
    """
    if tools.initialized:
        return
    task = asyncio.current_task()
    baseline = task.cancelling() if task is not None else 0
    try:
        await tools._connect()
    except asyncio.CancelledError as exc:
        # 401 ou conexão recusada: o task group do cliente streamable-http cancela
        # a task que conectou, porque o Agno mantém o contexto aberto fora do
        # `async with`. Cancelamento externo (cliente desconectou) é repassado.
        if task is None or task.cancelling() <= baseline:
            raise
        while task.cancelling() > baseline:
            task.uncancel()
        await _cleanup(tools)
        raise McpUnavailable(f"servidor MCP '{label}' indisponível") from exc
    except McpUnavailable:
        await _cleanup(tools)
        raise
    except Exception as exc:
        await _cleanup(tools)
        logger.warning(
            "servidor MCP indisponível",
            extra={"server": label, "error_type": type(exc).__name__},
        )
        raise McpUnavailable(f"servidor MCP '{label}' indisponível") from exc
    if not tools.initialized:
        # o `initialize()` do Agno engole o erro do handshake e da descoberta de tools:
        # o `_connect` volta sem exceção, mas com a sessão aberta, que precisa fechar
        await _cleanup(tools)
        raise McpUnavailable(f"servidor MCP '{label}' indisponível")


async def _cleanup(tools: MCPTools) -> None:
    # best-effort: a conexão já falhou
    with contextlib.suppress(Exception):
        await tools._safe_cleanup()


async def discover_tools(server: McpServer) -> list[McpToolInfo]:
    """Conecta, lista as tools (nomes sem prefixo) e fecha."""
    # check_url resolve DNS: fora do event loop
    tools = await asyncio.to_thread(build_mcp_tools, server)
    await connect_strict(tools, server.slug)
    try:
        prefix = f"{server.slug}_"
        return [
            McpToolInfo(
                name=name.removeprefix(prefix),
                description=function.description,
                input_schema=function.parameters or {},
            )
            for name, function in tools.functions.items()
        ]
    finally:
        await tools.close()
