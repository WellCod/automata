"""Cliente MCP da demo. Sem argumentos, abre a página de autorização no navegador."""

import argparse
import asyncio
import json
import logging
import os
import secrets
import sys
from collections.abc import Awaitable, Callable
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Queue
from threading import Thread
from typing import Literal
from urllib.parse import parse_qs, urlsplit

import httpx2
import jwt
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider
from mcp.client.auth.oauth2 import AuthorizationCodeResult
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientMetadata
from mcp.shared.exceptions import MCPError
from pydantic import AnyUrl

if __package__:
    from .menu_keys import PROMPT, read_macos_menu, read_windows_menu
else:
    from menu_keys import PROMPT, read_macos_menu, read_windows_menu

_MENU_PLATFORM = sys.platform

ISSUER = os.environ.get("DEMO_OAUTH_ISSUER_URL", "http://127.0.0.1:9015")
RESOURCE = os.environ.get("DEMO_OAUTH_MCP_URL", "http://127.0.0.1:8015/mcp")
CALLBACK = os.environ.get("DEMO_OAUTH_CALLBACK", "http://127.0.0.1:9415/callback")


class ConsentInterrupted(Exception):
    reason: str
    message: str


class ConsentDeclined(ConsentInterrupted):
    reason = "access_denied"
    message = "Consentimento OAuth cancelado"


class ConsentWindowClosed(ConsentInterrupted):
    reason = "window_closed"
    message = "Janela de consentimento OAuth fechada"


class ConsentWindowExpired(ConsentInterrupted):
    reason = "window_expired"
    message = "A janela de consentimento OAuth expirou"


class ConsentRetryStopped(Exception):
    """O usuário escolheu encerrar o cliente após interromper o consentimento."""


class ConsentCallAbandoned(Exception):
    """O usuário desistiu da chamada e pode enviar outra na sessão."""


_CONSENT_NOTICES = {
    ConsentDeclined.reason: "O consentimento foi cancelado. A chamada ficou bloqueada.",
    ConsentWindowClosed.reason: "A janela de consentimento foi fechada. A chamada ficou bloqueada.",
    ConsentWindowExpired.reason: "O consentimento expirou. A chamada ficou bloqueada.",
}


class _ExpectedConsentInterruption(logging.Filter):
    def filter(self, record):
        return not (record.exc_info and isinstance(record.exc_info[1], ConsentInterrupted))


logging.getLogger(OAuthClientProvider.__module__).addFilter(_ExpectedConsentInterruption())


async def call_with_consent_retry[T](
    operation: Callable[[], Awaitable[T]], *, allow_abandon: bool = False
) -> T:
    """Trata interrupções de consentimento sem reiniciar a sessão."""
    choices = "[R] Tentar autorizar novamente"
    if allow_abandon:
        choices += "  [D] Desistir desta chamada"
    choices += "  [S] Sair: "
    while True:
        try:
            return await operation()
        except MCPError as exc:
            data = exc.error.data
            reason = data.get("oauth_error") if isinstance(data, dict) else None
            if not isinstance(reason, str) or reason not in _CONSENT_NOTICES:
                raise

        print(_CONSENT_NOTICES[reason], flush=True)
        while True:
            try:
                choice = await asyncio.to_thread(input, choices)
            except EOFError, KeyboardInterrupt:
                raise ConsentRetryStopped() from None
            choice = choice.strip().lower()
            if choice == "r":
                break
            if choice == "d" and allow_abandon:
                raise ConsentCallAbandoned()
            if choice == "s":
                raise ConsentRetryStopped()
            print("Escolha uma das opções exibidas.", flush=True)


async def open_consent_window(url, mode="--visible"):
    window = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("consent_window.cjs")),
        url,
        mode,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        status = await window.wait()
    finally:
        if window.returncode is None:
            window.terminate()
            await window.wait()
    if status == 20:
        raise ConsentWindowClosed()
    if status == 21:
        raise ConsentWindowExpired()
    if status != 0:
        raise RuntimeError("Não foi possível concluir o consentimento no navegador local.")


class ConsentAwareClient(httpx2.AsyncClient):
    """Entrega a recusa ao chamador sem derrubar o transporte MCP."""

    async def send(self, request, **kwargs):
        try:
            return await super().send(request, **kwargs)
        except ConsentInterrupted as exc:
            if request.url != httpx2.URL(RESOURCE) or request.method != "POST":
                raise
            return httpx2.Response(
                401,
                request=request,
                json={
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {
                        "code": -32000,
                        "message": exc.message,
                        "data": {"oauth_error": exc.reason},
                    },
                },
            )


def consent_result(query, expected_state):
    state = query.get("state", [""])[0]
    if not state or not secrets.compare_digest(state, expected_state):
        raise ValueError("Estado inválido no callback OAuth.")
    if query.get("error") == ["access_denied"]:
        raise ConsentDeclined()
    return AuthorizationCodeResult(code=query["code"][0], state=state)


class MemoryStorage:
    token = None
    client = None

    async def get_tokens(self):
        return self.token

    async def set_tokens(self, tokens):
        self.token = tokens

    async def get_client_info(self):
        return self.client

    async def set_client_info(self, client_info):
        self.client = client_info


async def edit_saved_message(draft: str) -> str:
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            from prompt_toolkit import PromptSession
        except ImportError:
            pass
        else:
            return await PromptSession().prompt_async("Editar rascunho: ", default=draft)

    print(f"Rascunho atual: {draft}", flush=True)
    edited = await asyncio.to_thread(input, "Editar rascunho (Enter para manter): ")
    return edited or draft


async def confirm_draft_deletion() -> bool:
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.key_binding import KeyBindings
        except ImportError:
            pass
        else:
            keys = KeyBindings()

            @keys.add("escape", eager=True)
            @keys.add("enter")
            @keys.add("c")
            @keys.add("C")
            def cancel(event):
                event.app.exit(result="")

            @keys.add("a")
            @keys.add("A")
            def confirm(event):
                event.app.exit(result="a")

            answer = await PromptSession().prompt_async(
                "Apagar este rascunho? [A] Confirmar  [Esc, C ou Enter] Cancelar: ",
                key_bindings=keys,
            )
            return answer == "a"

    answer = await asyncio.to_thread(
        input, "Apagar este rascunho? [A] Confirmar  [C ou Enter] Cancelar: "
    )
    return answer.strip().lower() == "a"


async def draft_action() -> Literal["edit", "delete", "back"]:
    while True:
        answer = await asyncio.to_thread(
            input, "[Enter] Editar rascunho  [A] Apagar rascunho  [V] Voltar: "
        )
        match answer.strip().lower():
            case "":
                return "edit"
            case "v":
                return "back"
            case "a":
                if await confirm_draft_deletion():
                    return "delete"
                print("Exclusão cancelada. O rascunho foi mantido.", flush=True)
            case _:
                print("Escolha uma das opções exibidas.", flush=True)


async def read_agent_selection(can_undo: bool, can_redo: bool) -> str:
    if sys.stdin.isatty() and sys.stdout.isatty() and (can_undo or can_redo):
        reader = {"win32": read_windows_menu, "darwin": read_macos_menu}.get(_MENU_PLATFORM)
        if reader is not None:
            selection = await asyncio.to_thread(reader, can_undo, can_redo)
            if selection is not None:
                return selection.strip().lower()
    return (await asyncio.to_thread(input, PROMPT)).strip().lower()


async def run_interactive_tools(session: ClientSession, agents: list[dict[str, str]]) -> None:
    options = {str(index): agent for index, agent in enumerate(agents[:2], start=1)}
    drafts: dict[str, str] = {}
    deleted_draft: tuple[str, str] | None = None
    redo_agent_id: str | None = None
    while True:
        print("\nEscolha um agente para enviar uma chamada:", flush=True)
        for key, agent in options.items():
            saved = " (rascunho salvo)" if agent["id"] in drafts else ""
            print(f"[{key}] {agent['name']}{saved}")
        if deleted_draft is not None:
            print("[D] Desfazer exclusão do rascunho")
        if redo_agent_id is not None:
            print("[R] Refazer exclusão do rascunho")
        if sys.stdin.isatty() and sys.stdout.isatty():
            modifier = {"win32": "Ctrl", "darwin": "Cmd"}.get(_MENU_PLATFORM)
            if modifier and deleted_draft is not None:
                print(f"Atalho: {modifier}+Z para desfazer.")
            if modifier and redo_agent_id is not None:
                redo_shortcuts = "Ctrl+Shift+Z ou Ctrl+Y" if modifier == "Ctrl" else "Cmd+Shift+Z"
                print(f"Atalho: {redo_shortcuts} para refazer.")
        try:
            selection = await read_agent_selection(
                deleted_draft is not None, redo_agent_id is not None
            )
            if selection == "s":
                return
            if selection == "d" and deleted_draft is not None:
                restored_id, restored_message = deleted_draft
                drafts[restored_id] = restored_message
                deleted_draft = None
                redo_agent_id = restored_id
                print("Rascunho recuperado.", flush=True)
                continue
            if selection == "r" and redo_agent_id is not None:
                deleted_draft = (redo_agent_id, drafts.pop(redo_agent_id))
                redo_agent_id = None
                print("Exclusão refeita. A sessão continua aberta.", flush=True)
                continue
            if selection not in options:
                print("Escolha um dos agentes da lista.", flush=True)
                continue
            agent = options[selection]
            agent_id = agent["id"]
            draft = drafts.get(agent_id)
            if draft is None:
                message = (
                    await asyncio.to_thread(input, "Mensagem (Enter para usar o exemplo): ")
                ).strip()
                message = message or "Responda com um exemplo fictício breve."
            else:
                action = await draft_action()
                if action == "delete":
                    deleted_draft = (agent_id, drafts.pop(agent_id))
                    redo_agent_id = None
                    print("Rascunho apagado. A sessão continua aberta.", flush=True)
                    continue
                if action == "back":
                    continue
                message = (await edit_saved_message(draft)).strip()
                if not message:
                    print("Escreva uma mensagem para enviar o rascunho.", flush=True)
                    continue
                drafts[agent_id] = message
                if redo_agent_id == agent_id and message != draft:
                    redo_agent_id = None
        except EOFError, KeyboardInterrupt:
            return
        try:
            result = await call_with_consent_retry(
                partial(session.call_tool, "run_agent", {"agent_id": agent_id, "message": message}),
                allow_abandon=True,
            )
        except ConsentCallAbandoned:
            drafts[agent_id] = message
            if deleted_draft is not None and deleted_draft[0] == agent_id:
                deleted_draft = None
            print("Chamada descartada. Mensagem salva como rascunho neste agente.", flush=True)
            continue

        if result.is_error:
            print(f"{agent['name']}: chamada recusada.", flush=True)
        else:
            drafts.pop(agent_id, None)
            if redo_agent_id == agent_id:
                redo_agent_id = None
            print(f"{agent['name']}: execução concluída.", flush=True)
        for part in result.content:
            if part.type == "text":
                print(part.text)


async def main():
    answers = Queue(maxsize=1)
    parser = argparse.ArgumentParser(description="Cliente da demo OAuth MCP em loopback")
    parser.add_argument("agents", type=Path, help="arquivo de agentes exibido pelo inicializador")
    parser.add_argument("--auto", action="store_true", help="verifica acesso sem abrir o navegador")
    args = parser.parse_args()
    automatic = args.auto
    expected_state = ""

    class CallbackHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            denied = query.get("error") == ["access_denied"]
            if url.path != "/callback" or not (denied or "code" in query) or "state" not in query:
                self.send_error(400, "Callback OAuth inválido")
                return
            if not answers.full():
                answers.put_nowait(query)
            message = "Autorização cancelada." if denied else "Autorização recebida."
            body = f"{message} Você pode voltar ao terminal.".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    async def redirect(url):
        nonlocal expected_state
        expected_state = parse_qs(urlsplit(url).query)["state"][0]
        if automatic:
            async with httpx2.AsyncClient(trust_env=False, follow_redirects=False) as browser:
                (await browser.get(url)).raise_for_status()
                consent = await browser.post(ISSUER + "/authorize", headers={"Origin": ISSUER})
                if consent.status_code != 303:
                    raise RuntimeError(f"Autorização local retornou {consent.status_code}")
                (await browser.get(consent.headers["location"])).raise_for_status()
        else:
            print(
                "Autorize o cliente na janela do navegador. O terminal aguarda o callback.",
                flush=True,
            )
            await open_consent_window(url)

    async def callback():
        query = await asyncio.to_thread(answers.get, True, 160)
        return consent_result(query, expected_state)

    agents = json.loads(args.agents.read_text(encoding="utf-8"))
    storage = MemoryStorage()
    oauth = OAuthClientProvider(
        RESOURCE,
        OAuthClientMetadata(
            client_name="Cliente MCP local",
            redirect_uris=[AnyUrl(CALLBACK)],
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            token_endpoint_auth_method="none",
            scope="mcp:access",
        ),
        storage,
        redirect_handler=redirect,
        callback_handler=callback,
    )
    callback_port = urlsplit(CALLBACK).port
    assert callback_port is not None
    with ThreadingHTTPServer(("127.0.0.1", callback_port), CallbackHandler) as listener:
        thread = Thread(target=listener.serve_forever, daemon=True)
        thread.start()
        try:
            async with (
                ConsentAwareClient(auth=oauth, timeout=180, trust_env=False) as client,
                streamable_http_client(RESOURCE, http_client=client) as (read, write),
                ClientSession(read, write) as session,
            ):
                handshake = await call_with_consent_retry(session.initialize)
                tools = await call_with_consent_retry(session.list_tools)
                assert "run_agent" in [tool.name for tool in tools.tools]
                claims = jwt.decode(storage.token.access_token, options={"verify_signature": False})
                assert claims["aud"] == RESOURCE and claims["exp"] - claims["iat"] == 120
                print(f"MCP {handshake.protocol_version} conectado. Token válido por 120 segundos.")
                if not automatic:
                    await run_interactive_tools(session, agents)
                    return
                allowed = await call_with_consent_retry(
                    lambda: session.call_tool(
                        "run_agent",
                        {
                            "agent_id": agents[0]["id"],
                            "message": "Crie um breve exemplo de análise financeira fictícia.",
                        },
                    )
                )
                assert not allowed.is_error, allowed
                print(f"{agents[0]['name']}: execução autorizada.")
                denied = await call_with_consent_retry(
                    lambda: session.call_tool(
                        "run_agent",
                        {"agent_id": agents[1]["id"], "message": "Teste de permissão."},
                    )
                )
                assert denied.is_error and "insufficient" in denied.model_dump_json().lower(), (
                    denied
                )
                print(f"{agents[1]['name']}: execução bloqueada pela autorização do Automata.")
        except ConsentRetryStopped:
            print("Cliente encerrado. A chamada ficou bloqueada.", flush=True)
        finally:
            listener.shutdown()
            thread.join(timeout=2)


if __name__ == "__main__":
    asyncio.run(main())
