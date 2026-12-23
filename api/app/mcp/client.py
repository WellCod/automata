"""Conexão com servidores MCP externos (ADR-0010)."""

import asyncio
import contextlib
import logging
from collections.abc import Callable, Mapping
from functools import partial, wraps
from typing import Any

import httpx2
from agno.tools.function import Function, ToolResult
from agno.tools.mcp import MCPTools
from agno.tools.mcp.params import StreamableHTTPClientParams
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from app.mcp.contracts import changed_contract, model_tool_schema, tool_catalog
from app.mcp.demo import demo_server
from app.mcp.egress import check_mcp_url, guarded_mcp_client
from app.mcp.observed import record_missing, record_observed
from app.models.mcp_server import McpServer
from app.schemas.mcp_server import McpToolInfo
from app.secrets import decrypt_json

logger = logging.getLogger(__name__)


class McpUnavailable(RuntimeError):
    """Servidor MCP que não conectou: o run deve falhar em vez de seguir sem as tools."""


def _review_message(tool_name: str) -> str:
    return (
        f"Ferramenta MCP '{tool_name}' indisponível: o contrato mudou no servidor e aguarda"
        " revisão do proprietário. Nada foi executado."
    )


class _GuardedMCPTools(MCPTools):
    """MCPTools que só executa ferramenta com o contrato que o proprietário aprovou.

    A ferramenta alterada continua na lista do modelo, mas chamá-la devolve só o aviso de
    revisão. Tirá-la da lista faria o agente responder como se ela nunca tivesse existido, e
    recusar a conexão deixaria fora do ar também as que não mudaram.
    """

    approved_contracts: dict[str, McpToolInfo] | None = None
    # último catálogo gravado: evita ir ao banco em todo run quando nada mudou
    observed_contracts: dict[str, McpToolInfo] | None = None
    on_observed: Callable[[list[McpToolInfo]], None] | None = None
    # liberadas no agente que o servidor deixou de listar: o Agno recusa a conexão inteira
    missing_tools: list[str] | None = None
    on_missing: Callable[[list[str]], None] | None = None
    # resposta fixa por ferramenta, só no run da suíte (ADR-0064)
    simulated: Mapping[str, str] | None = None
    # nenhuma ferramenta precisa do servidor: o run não abre conexão
    offline: bool = False

    def _register_simulated(self) -> None:
        """Põe na lista do modelo as ferramentas simuladas, com o contrato aprovado.

        Os ganchos do run valem igual: para eles, é uma ferramenta que devolveu um texto. A
        que pede aprovação continua parando antes de executar.
        """
        approved = self.approved_contracts or {}
        for name, response in (self.simulated or {}).items():
            contract = approved.get(name)
            function = Function(
                name=f"{self.tool_name_prefix}_{name}",
                description=f"Ferramenta externa {name}.",
                parameters=model_tool_schema(contract.input_schema) if contract else {},
                entrypoint=_fixed_reply(response),
                skip_entrypoint_processing=True,
                requires_confirmation=name in self.requires_confirmation_tools,
            )
            known = (self.observed_contracts or {}).get(name, contract)
            if known is None or self._awaits_review(known):
                # na conversa real ela estaria bloqueada: a suíte não pode dizer que funciona
                self._block_until_review(name, function)
            self.functions[function.name] = function

    def _awaits_review(self, tool: McpToolInfo) -> bool:
        approved = self.approved_contracts
        return approved is not None and changed_contract(approved.get(tool.name), tool)

    async def _report_observed(self, seen: list[McpToolInfo]) -> None:
        """Grava o que o servidor mostrou quando difere do último catálogo observado."""
        observed = self.observed_contracts
        if self.on_observed is None or observed is None:
            return
        different = [tool for tool in seen if changed_contract(observed.get(tool.name), tool)]
        if not different:
            return
        observed.update({tool.name: tool for tool in different})
        await asyncio.to_thread(self.on_observed, different)

    def _check_tools_filters(
        self,
        available_tools: list[str],
        include_tools: list[str] | None = None,
        exclude_tools: list[str] | None = None,
    ) -> None:
        """Anota o que sumiu antes de o Agno recusar a conexão com um erro que ele engole.

        Lista vazia não conta: costuma ser o servidor subindo, e não uma mudança.
        """
        if available_tools:
            self.missing_tools = sorted(set(include_tools or []) - set(available_tools))
        super()._check_tools_filters(available_tools, include_tools, exclude_tools)

    def _block_until_review(self, name: str, function: Function) -> None:
        """Troca a chamada pelo aviso, só com o que já estava aprovado à vista do modelo."""
        approved = (self.approved_contracts or {}).get(name)
        function.description = f"Ferramenta externa {name}. Indisponível até a revisão."
        function.parameters = (
            model_tool_schema(approved.input_schema)
            if approved is not None
            else {"type": "object", "properties": {}}
        )
        # nada executa: pedir a aprovação de uma pessoa seria à toa
        function.requires_confirmation = False

        async def refuse(**_: Any) -> str:
            return _review_message(name)

        function.entrypoint = refuse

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
                    current = McpToolInfo(
                        name=name, description=tool.description, input_schema=tool.input_schema
                    )
                    if self._awaits_review(current):
                        await self._report_observed([current])
                        raise McpUnavailable(_review_message(name))
                    return await entrypoint(*args, **kwargs)
            raise McpUnavailable(f"Ferramenta MCP '{name}' indisponível.")

        return invoke

    async def _connect(self) -> None:
        if self.initialized:
            return
        if self.offline:
            self._register_simulated()
            self._initialized = True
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
        client: Any = Client(
            demo_server(params.url) or transport,
            timeout=self.timeout_seconds,
            mode=self.protocol_mode,
        )
        self._session_context = client
        self.session = await client.__aenter__()
        self._active_contexts.append(client)
        await self.initialize()
        if self.missing_tools and self.on_missing is not None:
            await asyncio.to_thread(self.on_missing, self.missing_tools)
        if self.initialized and self.approved_contracts is not None:
            prefix = f"{self.tool_name_prefix}_"
            seen: list[McpToolInfo] = []
            for name, function in self.functions.items():
                tool_name = name.removeprefix(prefix)
                current = McpToolInfo(
                    name=tool_name,
                    description=function.description,
                    input_schema=function.parameters or {},
                )
                seen.append(current)
                if self._awaits_review(current):
                    self._block_until_review(tool_name, function)
                    continue
                function.description = f"Ferramenta externa {tool_name}."
                function.parameters = model_tool_schema(function.parameters or {})
                if function.entrypoint is not None:
                    function.entrypoint = self._guard_entrypoint(tool_name, function.entrypoint)
            await self._report_observed(seen)
        if self.initialized and self.simulated:
            self._register_simulated()


def _fixed_reply(response: str) -> Callable[..., Any]:
    """Entrypoint que devolve a resposta do caso no mesmo tipo da chamada MCP real."""

    async def reply(**_: Any) -> ToolResult:
        return ToolResult(content=response)

    return reply


def build_mcp_tools(
    server: McpServer,
    *,
    include_tools: list[str] | None = None,
    requires_confirmation: list[str] | None = None,
    tool_responses: Mapping[str, str] | None = None,
) -> MCPTools:
    """MCPTools de um servidor cadastrado: só streamable-http, prefixo pelo slug.

    `tool_responses` vem só da suíte: nome com prefixo e a resposta que o caso fixou. Com
    todas as ferramentas liberadas simuladas, o servidor não é nem resolvido no DNS.
    """
    simulated = {
        name: response
        for name in include_tools or []
        if (response := (tool_responses or {}).get(f"{server.slug}_{name}")) is not None
    }
    offline = bool(include_tools) and len(simulated) == len(set(include_tools or []))
    if simulated and include_tools is not None:
        # lista vazia viraria "todas" no Agno, mas o modo offline não chega a conectar
        include_tools = [name for name in include_tools if name not in simulated]
    if not offline and demo_server(server.url) is None:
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
        tools.observed_contracts = tool_catalog(
            server.observed_tools if server.observed_tools is not None else server.tools_snapshot
        )
        tools.on_observed = partial(record_observed, server.id, server.url)
        tools.on_missing = partial(record_missing, server.id, server.url)
        tools.simulated = simulated
        tools.offline = offline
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
        read_only = await _read_only_hints(tools)
        return [
            McpToolInfo(
                name=name.removeprefix(prefix),
                description=function.description,
                input_schema=function.parameters or {},
                read_only=read_only.get(name.removeprefix(prefix)),
            )
            for name, function in tools.functions.items()
        ]
    finally:
        await tools.close()


async def _read_only_hints(tools: MCPTools) -> dict[str, bool | None]:
    """`readOnlyHint` de cada ferramenta; o Agno descarta as anotações ao montar a lista."""
    if tools.session is None:
        return {}
    listed = await tools.session.list_tools()
    catalog = listed if isinstance(listed, list) else listed.tools
    return {
        tool.name: tool.annotations.read_only_hint if tool.annotations else None for tool in catalog
    }
