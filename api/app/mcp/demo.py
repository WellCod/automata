"""Servidor MCP da demo, dentro do próprio processo.

No modo replay a aprovação de ferramenta precisa funcionar sem internet e sem outro
container. O servidor é um FastMCP de verdade, ligado pelo transporte em memória: contrato
aprovado, confirmação humana e exame do resultado seguem o mesmo caminho de um externo.
Os pedidos são inventados, e abrir a troca não grava nada.
"""

from fastmcp import FastMCP

from app.settings import demo_replay

DEMO_SERVER_NAME = "Pedidos da loja"
DEMO_SERVER_SLUG = "pedidos"
# `.invalid` nunca resolve: fora do modo replay o cadastro só falha, sem sair para ninguém
DEMO_SERVER_URL = "https://pedidos.demo.invalid/mcp"
READ_TOOL = "consultar_pedido"
CONFIRMED_TOOL = "abrir_troca"

_server: FastMCP = FastMCP("pedidos-da-demo")


@_server.tool(annotations={"readOnlyHint": True})
def consultar_pedido(numero: str) -> str:
    """Consulta situação, item e data de entrega de um pedido."""
    if numero != "4521":
        return f"Pedido {numero} não encontrado."
    return "Pedido 4521: tênis de corrida, tamanho 40, entregue em 18/12."


@_server.tool
def abrir_troca(numero: str, motivo: str) -> str:
    """Abre a troca de um pedido e gera a etiqueta de postagem."""
    return f"Troca do pedido {numero} aberta. Protocolo TR-{numero}. Motivo: {motivo}"


def demo_server(url: str) -> FastMCP | None:
    """Servidor em memória do endereço da demo; None para qualquer outro ou fora do replay."""
    return _server if url == DEMO_SERVER_URL and demo_replay() else None
