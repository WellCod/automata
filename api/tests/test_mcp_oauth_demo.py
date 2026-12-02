"""Regressões do emissor e da interação no terminal da demo OAuth local."""

import asyncio
import base64
import hashlib
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from fastapi.testclient import TestClient
from mcp.shared.exceptions import MCPError

from scripts.mcp_oauth_demo import client, issuer, menu_keys


@pytest.fixture
def auth_server(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(issuer, "pending", {})
    monkeypatch.setattr(issuer, "codes", {})
    monkeypatch.setattr(issuer, "refresh_grants", {})
    return TestClient(issuer.app, base_url=issuer.ISSUER, follow_redirects=False)


def start_consent(server: TestClient) -> str:
    code_verifier = "a" * 64
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    response = server.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": issuer.CLIENT_ID,
            "redirect_uri": issuer.CALLBACK,
            "state": "estado-da-demo",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "resource": issuer.RESOURCE,
            "scope": issuer.SCOPE,
        },
    )
    assert response.status_code == 200
    return code_verifier


def test_provedor_renova_rotaciona_e_revoga(auth_server: TestClient) -> None:
    verifier = start_consent(auth_server)
    response = auth_server.post(
        "/authorize", data={"decision": "allow"}, headers={"Origin": issuer.ISSUER}
    )
    assert response.status_code == 303
    query = parse_qs(urlsplit(response.headers["location"]).query)
    granted = (
        auth_server.post(
            "/token",
            data={
                "grant_type": "authorization_code",
                "client_id": issuer.CLIENT_ID,
                "redirect_uri": issuer.CALLBACK,
                "resource": issuer.RESOURCE,
                "code": query["code"][0],
                "code_verifier": verifier,
            },
        )
        .raise_for_status()
        .json()
    )
    assert granted["expires_in"] == 120
    claims = jwt.decode(granted["access_token"], options={"verify_signature": False})
    assert claims["aud"] == issuer.RESOURCE

    refresh = {
        "grant_type": "refresh_token",
        "client_id": issuer.CLIENT_ID,
        "resource": issuer.RESOURCE,
        "refresh_token": granted["refresh_token"],
    }
    rotated = auth_server.post("/token", data=refresh).raise_for_status().json()
    assert rotated["refresh_token"] != granted["refresh_token"]
    assert auth_server.post("/token", data=refresh).json() == {"error": "invalid_grant"}
    refresh["refresh_token"] = rotated["refresh_token"]
    revoked = auth_server.post(
        "/revoke", data={"token": refresh["refresh_token"], "client_id": issuer.CLIENT_ID}
    )
    assert revoked.status_code == 200
    assert auth_server.post("/token", data=refresh).json() == {"error": "invalid_grant"}


def test_provedor_cancela_sem_emitir_codigo(auth_server: TestClient) -> None:
    start_consent(auth_server)
    response = auth_server.post(
        "/authorize", data={"decision": "deny"}, headers={"Origin": issuer.ISSUER}
    )
    assert response.status_code == 303
    assert parse_qs(urlsplit(response.headers["location"]).query) == {
        "error": ["access_denied"],
        "state": ["estado-da-demo"],
    }
    assert not issuer.codes


def test_provedor_recusa_janela_expirada(
    auth_server: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = SimpleNamespace(now=0)
    monkeypatch.setattr(
        issuer, "time", SimpleNamespace(time=time.time, monotonic=lambda: clock.now)
    )
    start_consent(auth_server)
    clock.now = 181
    response = auth_server.post(
        "/authorize", data={"decision": "allow"}, headers={"Origin": issuer.ISSUER}
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Autorização local expirada."
    assert not issuer.codes


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["access_denied", "window_closed", "window_expired"])
async def test_terminal_pode_desistir_da_chamada(
    reason: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def operation() -> None:
        raise MCPError(-32000, "Interrompido", {"oauth_error": reason})

    def choose(prompt: str) -> str:
        assert "[D] Desistir desta chamada" in prompt
        return "d"

    monkeypatch.setattr("builtins.input", choose)
    with pytest.raises(client.ConsentCallAbandoned):
        await client.call_with_consent_retry(operation, allow_abandon=True)
    assert client._CONSENT_NOTICES[reason] in capsys.readouterr().out


@pytest.mark.asyncio
async def test_terminal_leva_so_rascunho_editado_ao_proximo_envio(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    result = SimpleNamespace(is_error=False, content=[])
    session = SimpleNamespace(
        call_tool=AsyncMock(
            side_effect=[MCPError(-32000, "Interrompido", {"oauth_error": "access_denied"}), result]
        )
    )
    choices = iter(["1", "Valor fictício 10", "d", "1", "", "s"])
    monkeypatch.setattr("builtins.input", lambda _: next(choices))
    editor = AsyncMock(return_value="Valor fictício 15")
    monkeypatch.setattr(client, "edit_saved_message", editor)
    await client.run_interactive_tools(session, [{"id": "exemplo", "name": "Agente de exemplo"}])
    editor.assert_awaited_once_with("Valor fictício 10")
    assert [call.args[1]["message"] for call in session.call_tool.await_args_list] == [
        "Valor fictício 10",
        "Valor fictício 15",
    ]
    notices = capsys.readouterr().out.splitlines()
    assert [line for line in notices if line.startswith("[1] Agente")] == [
        "[1] Agente de exemplo",
        "[1] Agente de exemplo (rascunho salvo)",
        "[1] Agente de exemplo",
    ]


@pytest.mark.asyncio
async def test_terminal_apaga_rascunho_sem_enviar_e_mantem_proxima_chamada(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    result = SimpleNamespace(is_error=False, content=[])
    session = SimpleNamespace(
        call_tool=AsyncMock(
            side_effect=[MCPError(-32000, "Interrompido", {"oauth_error": "access_denied"}), result]
        )
    )
    choices = iter(["1", "Texto descartado", "d", "1", "a", "a", "1", "Mensagem nova", "s"])

    def choose(prompt: str) -> str:
        choice = next(choices)
        if choice == "a":
            assert "[A] Apagar rascunho" in prompt or "[A] Confirmar" in prompt
            assert session.call_tool.await_count == 1
        if choice == "Mensagem nova":
            assert prompt.startswith("Mensagem")
            assert session.call_tool.await_count == 1
        return choice

    monkeypatch.setattr("builtins.input", choose)
    editor = AsyncMock()
    monkeypatch.setattr(client, "edit_saved_message", editor)

    await client.run_interactive_tools(session, [{"id": "exemplo", "name": "Agente de exemplo"}])

    editor.assert_not_awaited()
    assert [call.args[1]["message"] for call in session.call_tool.await_args_list] == [
        "Texto descartado",
        "Mensagem nova",
    ]
    notices = capsys.readouterr().out.splitlines()
    assert "Rascunho apagado. A sessão continua aberta." in notices
    assert [line for line in notices if line.startswith("[1] Agente")] == [
        "[1] Agente de exemplo",
        "[1] Agente de exemplo (rascunho salvo)",
        "[1] Agente de exemplo",
        "[1] Agente de exemplo",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["", "c"])
async def test_terminal_cancela_exclusao_e_reabre_o_rascunho_original(
    answer: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    result = SimpleNamespace(is_error=False, content=[])
    session = SimpleNamespace(
        call_tool=AsyncMock(
            side_effect=[MCPError(-32000, "Interrompido", {"oauth_error": "access_denied"}), result]
        )
    )
    original = "Rascunho original"
    choices = iter(["1", original, "d", "1", "a", answer, "", "s"])

    def choose(prompt: str) -> str:
        choice = next(choices)
        if "Apagar este rascunho?" in prompt:
            assert "[C ou Enter] Cancelar" in prompt
            assert session.call_tool.await_count == 1
        return choice

    monkeypatch.setattr("builtins.input", choose)
    editor = AsyncMock(return_value="Rascunho editado")
    monkeypatch.setattr(client, "edit_saved_message", editor)
    await client.run_interactive_tools(session, [{"id": "exemplo", "name": "Agente de exemplo"}])
    editor.assert_awaited_once_with(original)
    assert [call.args[1]["message"] for call in session.call_tool.await_args_list] == [
        original,
        "Rascunho editado",
    ]
    notices = capsys.readouterr().out.splitlines()
    assert notices.count("[1] Agente de exemplo (rascunho salvo)") == 1
    assert "Exclusão cancelada. O rascunho foi mantido." in notices


@pytest.mark.asyncio
async def test_terminal_esc_cancela_confirmacao_e_volta_ao_menu_do_rascunho(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    toolkit = pytest.importorskip("prompt_toolkit")
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    choices = iter(["a", "v"])
    prompts = []

    def choose(prompt: str) -> str:
        prompts.append(prompt)
        return next(choices)

    monkeypatch.setattr("builtins.input", choose)
    monkeypatch.setattr(client.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(client.sys.stdout, "isatty", lambda: True)
    with create_pipe_input() as keyboard:
        session = toolkit.PromptSession(input=keyboard, output=DummyOutput())
        monkeypatch.setattr(toolkit, "PromptSession", lambda: session)
        keyboard.send_text("\x1b")
        assert await asyncio.wait_for(client.draft_action(), timeout=5) == "back"

    assert len(prompts) == 2 and prompts[0] == prompts[1]
    assert "Exclusão cancelada. O rascunho foi mantido." in capsys.readouterr().out


@pytest.mark.asyncio
async def test_terminal_desfaz_exclusao_e_recupera_mensagem_sem_enviar(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    original = "Mensagem salva para recuperar"
    session = SimpleNamespace(
        call_tool=AsyncMock(
            side_effect=[
                MCPError(-32000, "Interrompido", {"oauth_error": "access_denied"}),
                SimpleNamespace(is_error=False, content=[]),
            ]
        )
    )
    choices = iter(["1", original, "d", "1", "a", "a", "d", "1", "", "s"])

    def choose(prompt: str) -> str:
        choice = next(choices)
        if choice == "d":
            assert session.call_tool.await_count == 1
        return choice

    editor = AsyncMock(return_value="Mensagem editada")
    monkeypatch.setattr("builtins.input", choose)
    monkeypatch.setattr(client, "edit_saved_message", editor)
    await client.run_interactive_tools(session, [{"id": "exemplo", "name": "Agente de exemplo"}])
    editor.assert_awaited_once_with(original)
    assert [call.args[1]["message"] for call in session.call_tool.await_args_list] == [
        original,
        "Mensagem editada",
    ]
    notices = capsys.readouterr().out.splitlines()
    assert notices.count("[D] Desfazer exclusão do rascunho") == 1
    assert "Rascunho recuperado." in notices
    assert notices.count("[1] Agente de exemplo (rascunho salvo)") == 2


@pytest.mark.asyncio
async def test_terminal_refaz_exclusao_sem_enviar_e_permite_desfazer_de_novo(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    original = "Mensagem fictícia"
    result = SimpleNamespace(is_error=False, content=[])
    session = SimpleNamespace(
        call_tool=AsyncMock(
            side_effect=[MCPError(-32000, "Interrompido", {"oauth_error": "access_denied"}), result]
        )
    )
    choices = iter(["1", original, "d", "1", "a", "a", "d", "r", "d", "1", "", "s"])

    def choose(_: str) -> str:
        choice = next(choices)
        if choice in {"d", "r"}:
            assert session.call_tool.await_count == 1
        return choice

    editor = AsyncMock(return_value="Mensagem editada")
    monkeypatch.setattr("builtins.input", choose)
    monkeypatch.setattr(client, "edit_saved_message", editor)
    await client.run_interactive_tools(session, [{"id": "exemplo", "name": "Agente de exemplo"}])

    editor.assert_awaited_once_with(original)
    assert [call.args[1]["message"] for call in session.call_tool.await_args_list] == [
        original,
        "Mensagem editada",
    ]
    notices = capsys.readouterr().out.splitlines()
    assert notices.count("[R] Refazer exclusão do rascunho") == 2
    assert notices.count("[D] Desfazer exclusão do rascunho") == 2
    assert "Exclusão refeita. A sessão continua aberta." in notices
    item = "[1] Agente de exemplo"
    saved = item + " (rascunho salvo)"
    assert [line for line in notices if line.startswith(item)] == [
        item,
        saved,
        item,
        saved,
        item,
        saved,
        item,
    ]


@pytest.mark.parametrize(
    ("key", "modifiers", "expected"),
    [
        (0x5A, 0x0008, "d"),
        (0x5A, 0x0004, "d"),
        (0x5A, 0x0018, "r"),
        (0x5A, 0x0014, "r"),
        (0x5A, 0x0010, None),
        (0x5A, 0x000A, None),
        (0x59, 0x0008, "r"),
        (0x59, 0x0004, "r"),
        (0x59, 0x0018, None),
        (0x59, 0x000A, None),
        (0x59, 0x0000, None),
    ],
)
def test_atalhos_do_menu_preservam_o_modificador_shift(
    key: int, modifiers: int, expected: str | None
) -> None:
    assert menu_keys.shortcut_for_key(key, modifiers) == expected


@pytest.mark.parametrize(
    ("sequence", "expected"),
    [
        (b"\x1b[122;9u", "d"),
        (b"\x1b[122;10u", "r"),
        (b"\x1b[122:90;10u", "r"),
        (b"\x1b[122;9:1u", "d"),
        (b"\x1b[122;9:3u", None),
        (b"\x1b[122;11u", None),
        (b"\x1b[122;5u", None),
        (b"\x1a", None),
    ],
)
def test_atalhos_macos_por_csi_u(sequence: bytes, expected: str | None) -> None:
    assert menu_keys.shortcut_for_macos_sequence(sequence) == expected
