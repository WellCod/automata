"""Contrato que o run encontrou no servidor MCP, gravado para o painel pedir a revisão."""

import logging
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db import get_engine
from app.mcp.contracts import changed_contract, tool_catalog
from app.models.mcp_server import McpServer
from app.schemas.mcp_server import McpToolInfo

logger = logging.getLogger(__name__)


def record_observed(server_id: UUID, url: str, seen: list[McpToolInfo]) -> None:
    """Atualiza no catálogo observado só as ferramentas vistas; nunca aprova nada.

    Sem isto, o contrato alterado só aparecia no painel depois que alguém testasse a conexão.
    A falha ao gravar não derruba o run: a ferramenta alterada já está bloqueada.
    """
    try:
        with Session(get_engine()) as session:
            server = session.get(McpServer, server_id, with_for_update=True)
            # sem catálogo ou com outra URL, o cadastro mudou depois que o run começou
            if server is None or server.url != url or server.tools_snapshot is None:
                return
            stored = server.observed_tools
            if stored is None:
                stored = server.tools_snapshot
            observed = tool_catalog(stored)
            different = [tool for tool in seen if changed_contract(observed.get(tool.name), tool)]
            if not different:
                return
            observed.update({tool.name: tool for tool in different})
            session.execute(
                update(McpServer)
                .where(McpServer.id == server_id)
                .values(
                    observed_tools=[tool.model_dump(mode="json") for tool in observed.values()],
                    # o onupdate faria uma descoberta em andamento responder "o servidor mudou"
                    updated_at=McpServer.updated_at,
                )
            )
            session.commit()
        logger.warning(
            "contrato mcp diferente do último observado",
            extra={"server_id": str(server_id), "tools": [tool.name for tool in different]},
        )
    except Exception as exc:
        logger.warning(
            "contrato mcp observado não foi gravado",
            extra={"server_id": str(server_id), "error_type": type(exc).__name__},
        )


def record_missing(server_id: UUID, url: str, names: list[str]) -> None:
    """Tira do catálogo observado as ferramentas que o servidor deixou de listar.

    É o que o teste de conexão gravaria. O contrato aprovado fica: se a ferramenta voltar
    igual, ela serve de novo sem revisão. A falha ao gravar não muda o desfecho do run.
    """
    try:
        with Session(get_engine()) as session:
            server = session.get(McpServer, server_id, with_for_update=True)
            if server is None or server.url != url or server.tools_snapshot is None:
                return
            stored = server.observed_tools
            if stored is None:
                stored = server.tools_snapshot
            kept = [tool for tool in stored if tool["name"] not in names]
            if len(kept) == len(stored):
                return
            session.execute(
                update(McpServer)
                .where(McpServer.id == server_id)
                .values(observed_tools=kept, updated_at=McpServer.updated_at)
            )
            session.commit()
        logger.warning(
            "ferramenta mcp sumiu do servidor", extra={"server_id": str(server_id), "tools": names}
        )
    except Exception as exc:
        logger.warning(
            "ferramenta mcp ausente não foi gravada",
            extra={"server_id": str(server_id), "error_type": type(exc).__name__},
        )
