"""Simulador da Cloud API para desenvolvimento e o endereço trocável do provedor (ADR-0070)."""

import asyncio
import hashlib
import hmac
import json
import time
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.channels import audio, providers, templates
from app.mcp.egress import EgressDenied
from app.settings import Settings, get_settings
from scripts.whatsapp_simulator import server
from tests.test_channels import REPLY, _agent, client, db_url, fake

# as fixtures de banco, app e modelo falso são as mesmas dos testes dos canais
__all__ = ["client", "db_url", "fake"]

HOOK = "/hooks/channels/7b0f4f5e-6f1c-4d5e-9c1a-2f7f3b1f0a11"
CREDS = {
    "access_token": server.ACCESS_TOKEN,
    "phone_number_id": server.PHONE_NUMBER_ID,
    "app_secret": server.APP_SECRET,
    "verify_token": "verifica-123",
}
AUTH = {"Authorization": f"Bearer {server.ACCESS_TOKEN}"}


class Webhook:
    """Lado do Automata: confere a verificação e guarda os eventos assinados."""

    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            params = request.url.params
            if params["hub.verify_token"] != CREDS["verify_token"]:
                return httpx.Response(403)
            return httpx.Response(200, text=params["hub.challenge"])
        signature = request.headers["X-Hub-Signature-256"]
        assert providers.whatsapp_signature_ok(CREDS, request.content, signature)
        self.bodies.append(json.loads(request.content))
        return httpx.Response(200)

    def statuses(self) -> list[dict[str, Any]]:
        values = [body["entry"][0]["changes"][0]["value"] for body in self.bodies]
        return [status for value in values for status in value.get("statuses", [])]


@pytest.fixture
def webhook() -> Webhook:
    return Webhook()


@pytest.fixture
def simulator(webhook: Webhook) -> Generator[TestClient]:
    app = server.create_app(transport=httpx.MockTransport(webhook), step_seconds=0)
    with TestClient(app, base_url="http://localhost") as test_client:
        yield test_client


def _wait(done: Callable[[], bool]) -> None:
    """Espera o que o simulador faz em segundo plano, com prazo."""
    deadline = time.monotonic() + 20
    while not done():
        assert time.monotonic() < deadline, "o simulador não terminou"
        time.sleep(0.02)


def _connect(simulator: TestClient, path: str = HOOK) -> None:
    response = simulator.put(
        "/simulator/webhook", json={"path": path, "verify_token": CREDS["verify_token"]}
    )
    assert response.status_code == 200, response.text


def _contact(simulator: TestClient, **fields: Any) -> dict[str, Any]:
    response = simulator.post("/simulator/contacts", json={"name": "Ana", **fields})
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


def _write(simulator: TestClient, contact: dict[str, Any], text: str) -> None:
    response = simulator.post(
        f"/simulator/contacts/{contact['bsuid']}/messages", json={"text": text}
    )
    assert response.status_code == 202, response.text


def _send(simulator: TestClient, **message: Any) -> httpx.Response:
    return simulator.post(
        f"/v25.0/{server.PHONE_NUMBER_ID}/messages",
        headers=AUTH,
        json={"messaging_product": "whatsapp", "type": "text", "text": {"body": "oi"}, **message},
    )


# --- endereço do provedor -----------------------------------------------------


@pytest.mark.parametrize("app_env", ["production", "staging", ""])
def test_endereco_do_whatsapp_nao_muda_fora_do_desenvolvimento(
    app_env: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", app_env)
    monkeypatch.setenv("WHATSAPP_API_URL", "http://whatsapp-simulator:9020")
    with pytest.raises(ValidationError, match="WHATSAPP_API_URL"):
        Settings()


@pytest.mark.parametrize(
    "url",
    [
        "whatsapp-simulator:9020",
        "ftp://whatsapp-simulator",
        "http://usuario:senha@whatsapp-simulator",
        "http://whatsapp-simulator/v25.0",
        "http://whatsapp-simulator?x=1",
    ],
)
def test_endereco_do_whatsapp_so_aceita_a_origem(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("WHATSAPP_API_URL", url)
    with pytest.raises(ValidationError, match="WHATSAPP_API_URL"):
        Settings()


def test_sem_a_variavel_o_canal_fala_com_a_meta() -> None:
    assert providers.graph_url() == "https://graph.facebook.com/v25.0"


def _use_simulator(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("WHATSAPP_API_URL", url)
    get_settings.cache_clear()


def test_so_o_host_do_simulador_sai_para_a_rede_interna(monkeypatch: pytest.MonkeyPatch) -> None:
    """A exceção vale para um host, e só no cliente do canal: a proteção segue nos outros."""
    _use_simulator(monkeypatch, "http://localhost:9/")
    assert providers.graph_url() == "http://localhost:9/v25.0"
    with providers._http() as http:
        with pytest.raises(httpx.ConnectError):
            http.get("http://localhost:9/v25.0/1")
        with pytest.raises(EgressDenied):
            http.get("http://127.0.0.1:9/v25.0/1")


# --- o que a API do canal vê ---------------------------------------------------


def test_leitura_do_numero_e_dos_modelos(
    simulator: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    number = simulator.get(f"/v25.0/{server.PHONE_NUMBER_ID}", headers=AUTH)
    assert "simulador" in number.json()["display_phone_number"]

    def forward(request: httpx.Request) -> httpx.Response:
        answer = simulator.request(
            request.method, str(request.url), headers=request.headers, content=request.content
        )
        return httpx.Response(answer.status_code, content=answer.content)

    _use_simulator(monkeypatch, "http://localhost")
    monkeypatch.setattr(
        providers, "_http", lambda: httpx.Client(transport=httpx.MockTransport(forward))
    )
    found, cut = templates.fetch(CREDS, server.BUSINESS_ACCOUNT_ID)
    assert not cut
    assert [template.unsupported for template in found] == [None]
    assert found[0].variables


def test_credencial_errada_e_recusada(simulator: TestClient) -> None:
    for headers in ({}, {"Authorization": "Bearer outro"}):
        response = simulator.get(f"/v25.0/{server.PHONE_NUMBER_ID}", headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == 190
    other = simulator.post("/v25.0/999/messages", headers=AUTH, json={"to": "55"})
    assert other.status_code == 400


def test_webhook_so_liga_com_o_token_de_verificacao(simulator: TestClient) -> None:
    refused = simulator.put("/simulator/webhook", json={"path": HOOK, "verify_token": "errado"})
    assert refused.status_code == 422
    assert simulator.get("/simulator/state").json()["webhook"] is None
    _connect(simulator)
    assert simulator.get("/simulator/state").json()["webhook"] == HOOK


def test_webhook_so_aponta_para_um_canal_da_api(simulator: TestClient) -> None:
    """O endereço da API é do ambiente: a página não manda evento a outro lugar."""
    for path in ("http://outro.exemplo/x", "/api/v1/channels", "/hooks/channels/../../api"):
        response = simulator.put(
            "/simulator/webhook", json={"path": path, "verify_token": CREDS["verify_token"]}
        )
        assert response.status_code == 422, path
    # o painel mostra o endereço inteiro, e colar assim também serve
    _connect(simulator, f"https://painel.exemplo{HOOK}")
    assert simulator.get("/simulator/state").json()["webhook"] == HOOK


# --- cliente que escreve --------------------------------------------------------


def test_cliente_escreve_com_e_sem_telefone(simulator: TestClient, webhook: Webhook) -> None:
    _connect(simulator)
    ana = _contact(simulator, phone="5511900000001")
    bia = _contact(simulator, name="Bia", phone="5511900000002", username="bia", hides_phone=True)
    _write(simulator, ana, "oi")
    _wait(lambda: len(webhook.bodies) == 1)
    _write(simulator, bia, "olá")
    _wait(lambda: len(webhook.bodies) == 2)

    with_phone, without_phone = (
        providers.whatsapp_messages(body, server.PHONE_NUMBER_ID)[0] for body in webhook.bodies
    )
    assert (with_phone.phone, with_phone.bsuid) == ("5511900000001", ana["bsuid"])
    assert with_phone.text == "oi"
    assert (without_phone.phone, without_phone.bsuid) == (None, bia["bsuid"])
    # o telefone escondido não pode aparecer em nenhum campo do evento
    assert "5511900000002" not in json.dumps(webhook.bodies[1])


def test_cliente_reage_a_resposta(simulator: TestClient, webhook: Webhook) -> None:
    _connect(simulator)
    ana = _contact(simulator, phone="5511900000001")
    _write(simulator, ana, "oi")
    message_id = _send(simulator, to="5511900000001").json()["messages"][0]["id"]
    response = simulator.post(
        f"/simulator/contacts/{ana['bsuid']}/reactions",
        json={"message_id": message_id, "emoji": "👍"},
    )
    assert response.status_code == 202
    _wait(lambda: any(providers.whatsapp_reactions(body) for body in webhook.bodies))
    [reaction] = [r for body in webhook.bodies for r in providers.whatsapp_reactions(body)]
    assert (reaction.message_id, reaction.rating) == (message_id, "good")


# --- resposta que chega ao cliente ----------------------------------------------


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        ("read", ["sent", "delivered", "read"]),
        ("delivered", ["sent", "delivered"]),
        ("failed", ["sent", "failed"]),
    ],
)
def test_estados_da_mensagem(
    outcome: str, expected: list[str], simulator: TestClient, webhook: Webhook
) -> None:
    _connect(simulator)
    ana = _contact(simulator, phone="5511900000001", outcome=outcome)
    _write(simulator, ana, "oi")
    message_id = _send(simulator, to="5511900000001").json()["messages"][0]["id"]
    _wait(lambda: len(webhook.statuses()) == len(expected))
    assert [status["status"] for status in webhook.statuses()] == expected
    assert {status["id"] for status in webhook.statuses()} == {message_id}
    failures = [providers.whatsapp_failures(body) for body in webhook.bodies]
    assert any(failures) == (outcome == "failed")
    [contact] = simulator.get("/simulator/state").json()["contacts"]
    assert contact["messages"][-1]["status"] == expected[-1]


def test_envio_pelo_id_da_meta_nao_mostra_o_telefone(
    simulator: TestClient, webhook: Webhook
) -> None:
    _connect(simulator)
    bia = _contact(simulator, phone="5511900000002", hides_phone=True)
    _write(simulator, bia, "olá")
    assert _send(simulator, recipient=bia["bsuid"]).status_code == 200
    _wait(lambda: len(webhook.statuses()) == 3)
    assert {status["recipient_user_id"] for status in webhook.statuses()} == {bia["bsuid"]}
    assert "5511900000002" not in json.dumps(webhook.bodies)


def test_envio_recusado_na_hora(simulator: TestClient, webhook: Webhook) -> None:
    _connect(simulator)
    ana = _contact(simulator, phone="5511900000001", outcome="refused")
    _write(simulator, ana, "oi")
    response = _send(simulator, to="5511900000001")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == 131026
    assert webhook.statuses() == []
    # sem estado nem mensagem, só o registro diz a quem estuda o que houve
    assert "recusada" in simulator.get("/simulator/state").json()["events"][-1]


def test_janela_fechada_so_deixa_passar_modelo(simulator: TestClient, webhook: Webhook) -> None:
    _connect(simulator)
    ana = _contact(simulator, phone="5511900000001")
    # nunca escreveu: a Meta aceita o pedido e depois avisa que não entregou
    assert _send(simulator, to="5511900000001").status_code == 200
    _wait(lambda: len(webhook.statuses()) == 1)
    assert webhook.statuses()[0]["errors"][0]["code"] == providers.WINDOW_CLOSED_CODE

    _write(simulator, ana, "oi")
    simulator.patch(f"/simulator/contacts/{ana['bsuid']}", json={"close_window": True})
    _send(simulator, to="5511900000001")
    _wait(lambda: len(webhook.statuses()) == 2)
    assert webhook.statuses()[1]["status"] == "failed"

    template = {"name": server.TEMPLATE["name"], "language": {"code": "pt_BR"}, "components": []}
    _send(simulator, to="5511900000001", type="template", template=template)
    _wait(lambda: len(webhook.statuses()) == 5)
    assert webhook.statuses()[-1]["status"] == "read"


def test_numero_desconhecido_nao_recebe(simulator: TestClient, webhook: Webhook) -> None:
    _connect(simulator)
    assert _send(simulator, to="5511999999999").status_code == 200
    _wait(lambda: len(webhook.statuses()) == 1)
    assert webhook.statuses()[0]["errors"][0]["code"] == 131026


def test_escrever_sem_webhook_diz_o_que_falta(simulator: TestClient) -> None:
    """Sem isto, quem estuda não sabe por que o agente não respondeu."""
    ana = _contact(simulator, phone="5511900000001")
    response = simulator.post(f"/simulator/contacts/{ana['bsuid']}/messages", json={"text": "oi"})
    assert response.status_code == 409
    assert "webhook" in response.json()["detail"]


def test_contato_repetido_ou_invalido(simulator: TestClient) -> None:
    _contact(simulator, phone="5511900000001")
    again = simulator.post("/simulator/contacts", json={"name": "Ana", "phone": "5511900000001"})
    assert again.status_code == 409
    bad = simulator.post("/simulator/contacts", json={"name": "Ana", "phone": "+55 11"})
    assert bad.status_code == 422
    missing = simulator.post("/simulator/contacts/BR.nada/messages", json={"text": "oi"})
    assert missing.status_code == 404


def test_outro_site_nao_comanda_o_simulador(simulator: TestClient) -> None:
    """Página aberta no mesmo navegador: nem por formulário nem por DNS trocado."""
    form = simulator.post(
        "/simulator/contacts",
        content='{"name": "x", "phone": "5511900000009"}',
        headers={"Content-Type": "text/plain"},
    )
    assert form.status_code == 422
    assert simulator.get("/", headers={"Host": "site.exemplo"}).status_code == 400


def test_pagina_abre_e_escreve_so_texto(simulator: TestClient) -> None:
    page = simulator.get("/")
    assert page.status_code == 200
    assert "Simulador do WhatsApp" in page.text
    # o texto do agente entra como texto: HTML vindo do modelo não pode executar
    assert "innerHTML" not in page.text


# --- fim a fim -------------------------------------------------------------------


@pytest.mark.parametrize("hides_phone", [False, True])
def test_conversa_completa_com_o_canal(
    hides_phone: bool, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cliente do simulador escreve, o agente responde e a resposta volta como lida."""

    async def to_automata(request: httpx.Request) -> httpx.Response:
        # em thread: o canal responde ao simulador antes de esta chamada voltar
        answer = await asyncio.to_thread(
            client.request,
            request.method,
            request.url.raw_path.decode(),
            content=request.content,
            headers=dict(request.headers),
        )
        return httpx.Response(answer.status_code, content=answer.content)

    app = server.create_app(transport=httpx.MockTransport(to_automata), step_seconds=0)
    with TestClient(app, base_url="http://localhost") as simulator:

        def to_simulator(request: httpx.Request) -> httpx.Response:
            answer = simulator.request(
                request.method, str(request.url), content=request.content, headers=request.headers
            )
            return httpx.Response(answer.status_code, content=answer.content)

        _use_simulator(monkeypatch, "http://localhost")
        monkeypatch.setattr(
            providers, "_http", lambda: httpx.Client(transport=httpx.MockTransport(to_simulator))
        )
        agent = _agent(client, f"simulado {hides_phone}")
        created = client.post(
            "/api/v1/channels",
            json={
                "kind": "whatsapp",
                "name": "simulado",
                "config_id": agent,
                "credentials": CREDS,
                "welcome_message": "",
                "business_account_id": server.BUSINESS_ACCOUNT_ID,
            },
        ).json()
        tested = client.post(f"/api/v1/channels/{created['id']}/test").json()
        assert tested["ok"], tested
        assert "simulador" in tested["detail"]

        _connect(simulator, created["webhook_path"])
        contact = _contact(simulator, phone="5511977770001", hides_phone=hides_phone)
        _write(simulator, contact, "cadê meu pedido?")

        def last_message() -> dict[str, Any]:
            [only] = simulator.get("/simulator/state").json()["contacts"]
            last: dict[str, Any] = only["messages"][-1]
            return last

        _wait(lambda: last_message().get("status") == "read")
        assert last_message()["text"] == REPLY


# --- compose ----------------------------------------------------------------------


def test_simulador_so_existe_no_compose_de_desenvolvimento() -> None:
    root = Path(__file__).resolve().parents[2]
    development = yaml.safe_load((root / "docker-compose.dev.yml").read_text(encoding="utf-8"))
    service = development["services"]["whatsapp-simulator"]
    assert service["profiles"] == ["simulator"]
    # sem login: só esta máquina alcança
    assert service["ports"] == ["127.0.0.1:9020:9020"]
    for name in ("docker-compose.yml", "docker-compose.demo.yml"):
        assert "simulator" not in (root / name).read_text(encoding="utf-8")


def test_assinatura_do_simulador_e_a_da_meta() -> None:
    body = b'{"a": 1}'
    expected = hmac.new(server.APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    assert server.signature(body) == f"sha256={expected}"


def test_audio_continua_so_da_meta(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_simulator(monkeypatch, "http://localhost:9020")
    with pytest.raises(audio.AudioError):
        audio._check_media_url("http://localhost:9020/audio")
