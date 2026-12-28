"""Modelos de mensagem do WhatsApp e janela de 24 horas (ADR-0061), com a Meta falsa."""

import json
import re
import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tests.test_canais_fila import _messages, _texts
from tests.test_channels import (
    SLACK,
    WA,
    FakeProviders,
    _agent,
    _channel,
    _runs,
    _slack_post,
    _wa_body,
    _wa_post,
    client,
    db_url,
)

__all__ = ["client", "db_url"]

ACCOUNT = "102290129340398"


def _template(name: str = "retomada", **changes: Any) -> dict[str, Any]:
    return {
        "name": name,
        "language": "pt_BR",
        "status": "APPROVED",
        "category": "UTILITY",
        "parameter_format": "POSITIONAL",
        "components": [
            {
                "type": "HEADER",
                "format": "TEXT",
                "text": "Pedido {{1}}",
                "example": {"header_text": ["42"]},
            },
            {
                "type": "BODY",
                "text": "Oi, {{1}}. Seu pedido sai {{2}}.",
                "example": {"body_text": [["Ana", "amanhã"]]},
            },
            {"type": "FOOTER", "text": "Loja Exemplo"},
            {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": "Quero falar"}]},
        ],
        **changes,
    }


VALUES = {"header:1": "42", "body:1": "Ana", "body:2": "amanhã"}


class FakeMeta(FakeProviders):
    """Meta com a lista de modelos em páginas."""

    def __init__(self) -> None:
        super().__init__()
        self.pages: list[list[dict[str, Any]]] = [[_template()]]
        self.reads: list[httpx.Request] = []
        self.read_status = 200
        self.fail_with: Exception | None = None
        self.on_read: Any = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            if self.fail_with:
                raise self.fail_with
            return super().handler(request)
        self.reads.append(request)
        if self.on_read:
            self.on_read()
        if self.read_status != 200:
            return httpx.Response(self.read_status, json={"error": {"message": "privado"}})
        if not request.url.path.endswith("/message_templates"):
            return httpx.Response(200, json={"display_phone_number": "+55 11 5555-0000"})
        index = int(request.url.params.get("after", 0))
        paging: dict[str, Any] = {"cursors": {"after": str(index + 1)}}
        if index + 1 < len(self.pages):
            paging["next"] = "https://exemplo.com/roubo-de-token"
        return httpx.Response(200, json={"data": self.pages[index], "paging": paging})

    @property
    def templates_sent(self) -> list[dict[str, Any]]:
        return [body for _, body in self.sent if body.get("type") == "template"]


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeMeta:
    from app.channels import providers

    fake = FakeMeta()
    monkeypatch.setattr(
        providers, "_http", lambda: httpx.Client(transport=httpx.MockTransport(fake.handler))
    )
    return fake


def _conversation(
    client: TestClient, name: str, sender: str, *, account: str | None = ACCOUNT, take: bool = True
) -> tuple[str, str]:
    """Canal e conversa já assumida por quem atende."""
    channel = _channel(client, "whatsapp", _agent(client, name), WA)
    current = next(c for c in client.get("/api/v1/channels").json() if c["id"] == channel)
    client.put(
        f"/api/v1/channels/{channel}",
        json={**current, "credentials": {}, "business_account_id": account},
    ).raise_for_status()
    _wa_post(client, channel, _wa_body(sender, "oi"))
    (conversation,) = client.get(f"/api/v1/conversations?channel_id={channel}").json()
    if take:
        client.post(f"/api/v1/conversations/{conversation['id']}/take").raise_for_status()
    return channel, conversation["id"]


def _age(channel: str, hours: float) -> None:
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    with Session(get_engine()) as session:
        session.execute(
            update(ChannelMessage)
            .where(ChannelMessage.channel_id == uuid.UUID(channel))
            .values(created_at=datetime.now(UTC) - timedelta(hours=hours))
        )
        session.commit()


def _send(client: TestClient, conversation: str, **changes: Any) -> Any:
    body = {
        "request_id": str(uuid.uuid4()),
        "name": "retomada",
        "language": "pt_BR",
        "values": VALUES,
        **changes,
    }
    return client.post(f"/api/v1/conversations/{conversation}/template", json=body)


def _detail(client: TestClient, conversation: str) -> Any:
    return client.get(f"/api/v1/conversations/{conversation}").json()


def test_lista_so_os_aprovados_com_paginacao(client: TestClient, fake: FakeMeta) -> None:
    _, conversation = _conversation(client, "lista", "5511600000001")
    fake.pages = [
        [_template("a"), _template("b", status="PENDING"), _template("c", status="PAUSED")],
        [_template("d", language="en_US"), _template("e", status="REJECTED")],
    ]
    fake.reads.clear()
    listed = client.get(f"/api/v1/conversations/{conversation}/templates").json()
    assert [item["name"] for item in listed["templates"]] == ["a", "d"]
    assert listed["truncated"] is False
    # o token só vai à Graph API: o endereço de `next` não é usado
    assert {request.url.host for request in fake.reads} == {"graph.facebook.com"}
    assert fake.reads[0].url.path.endswith(f"/{ACCOUNT}/message_templates")
    assert [variable["key"] for variable in listed["templates"][0]["variables"]] == list(VALUES)
    assert [variable["example"] for variable in listed["templates"][0]["variables"]] == [
        "42",
        "Ana",
        "amanhã",
    ]


def test_leitura_para_no_teto_de_paginas(client: TestClient, fake: FakeMeta) -> None:
    from app.channels import templates

    _, conversation = _conversation(client, "teto de páginas", "5511600000002")
    fake.pages = [[_template(f"m{index}")] for index in range(templates.MAX_PAGES + 5)]
    fake.reads.clear()
    listed = client.get(f"/api/v1/conversations/{conversation}/templates").json()
    assert len(fake.reads) == len(listed["templates"]) == templates.MAX_PAGES
    assert listed["truncated"] is True


def test_pagina_grande_demais_e_recusa_da_meta_tem_motivo(
    client: TestClient, fake: FakeMeta, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import templates

    _, conversation = _conversation(client, "motivo", "5511600000003")
    path = f"/api/v1/conversations/{conversation}/templates"
    fake.read_status = 403
    refused = client.get(path)
    assert refused.status_code == 502 and "whatsapp_business_management" in refused.json()["detail"]
    assert "privado" not in refused.text
    fake.read_status = 200
    monkeypatch.setattr(templates, "MAX_PAGE_BYTES", 10)
    assert "grande demais" in client.get(path).json()["detail"]


def test_sem_o_id_da_conta_diz_onde_preencher(client: TestClient, fake: FakeMeta) -> None:
    channel, conversation = _conversation(client, "sem conta", "5511600000004", account=None)
    fake.reads.clear()
    refused = client.get(f"/api/v1/conversations/{conversation}/templates")
    assert refused.status_code == 409 and "Canais" in refused.json()["detail"]
    assert _detail(client, conversation)["templates_available"] is False
    assert fake.reads == []
    current = next(c for c in client.get("/api/v1/channels").json() if c["id"] == channel)
    for wrong in ("../me", "12a", "1"):
        body = {**current, "credentials": {}, "business_account_id": wrong}
        assert client.put(f"/api/v1/channels/{channel}", json=body).status_code == 422
    slack = {
        "kind": "slack",
        "name": "x",
        "config_id": current["config_id"],
        "credentials": SLACK,
        "business_account_id": ACCOUNT,
    }
    assert client.post("/api/v1/channels", json=slack).status_code == 422


def test_teste_do_canal_confere_a_leitura_dos_modelos(client: TestClient, fake: FakeMeta) -> None:
    channel, _ = _conversation(client, "teste do canal", "5511600000005")
    ok = client.post(f"/api/v1/channels/{channel}/test").json()
    assert ok["ok"] and "Modelos de mensagem liberados" in ok["detail"]

    def number_only() -> None:
        fake.read_status = 403 if len(fake.reads) % 2 == 0 else 200

    fake.reads.clear()
    fake.on_read = number_only
    refused = client.post(f"/api/v1/channels/{channel}/test").json()
    assert not refused["ok"] and "ID da conta" in refused["detail"]


@pytest.mark.parametrize(
    ("components", "reason"),
    [
        ([{"type": "HEADER", "format": "IMAGE"}, {"type": "BODY", "text": "oi"}], "mídia"),
        (
            [
                {"type": "BODY", "text": "oi"},
                {
                    "type": "BUTTONS",
                    "buttons": [{"type": "URL", "text": "Ver", "url": "https://exemplo.com/{{1}}"}],
                },
            ],
            "botão",
        ),
        (
            [
                {"type": "BODY", "text": "oi"},
                {"type": "BUTTONS", "buttons": [{"type": "COPY_CODE", "text": "Copiar"}]},
            ],
            "botão",
        ),
        ([{"type": "BODY", "text": "oi"}, {"type": "CAROUSEL"}], "carousel"),
        ([{"type": "BODY", "text": "oi {{1}} {{3}}"}], "variáveis"),
        ([{"type": "FOOTER", "text": "oi"}], "sem texto"),
    ],
)
def test_formato_nao_suportado_aparece_e_nao_sai(
    components: list[dict[str, Any]], reason: str, client: TestClient, fake: FakeMeta
) -> None:
    _, conversation = _conversation(client, "não suportado", "5511600000006")
    fake.pages = [[_template(components=components)]]
    (item,) = client.get(f"/api/v1/conversations/{conversation}/templates").json()["templates"]
    assert reason in item["unsupported"]
    refused = _send(client, conversation, values={})
    assert refused.status_code == 422 and fake.templates_sent == []


def test_envio_fora_da_janela_fica_na_conversa_e_na_trilha(
    client: TestClient, fake: FakeMeta
) -> None:
    from app.db import get_engine
    from app.models.audit import AuditEvent

    channel, conversation = _conversation(client, "envio", "5511600000007")
    _age(channel, 25)
    sent = _send(client, conversation)
    assert sent.status_code == 200, sent.text
    assert fake.templates_sent == [
        {
            "messaging_product": "whatsapp",
            "to": "5511600000007",
            "type": "template",
            "template": {
                "name": "retomada",
                "language": {"code": "pt_BR"},
                "components": [
                    {"type": "header", "parameters": [{"type": "text", "text": "42"}]},
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": "Ana"},
                            {"type": "text", "text": "amanhã"},
                        ],
                    },
                ],
            },
        }
    ]
    last = sent.json()["messages"][-1]
    assert last["text"] == "Pedido 42\n\nOi, Ana. Seu pedido sai amanhã.\n\nLoja Exemplo"
    assert (last["template"], last["status"]) == ("retomada", "sent")
    assert last["author"].startswith("attendant:")
    # o modelo não abre a janela: só a pessoa abre
    assert sent.json()["free_text_allowed"] is False

    with Session(get_engine()) as session:
        event = session.scalars(
            select(AuditEvent)
            .where(AuditEvent.action == "POST /api/v1/conversations/{conversation_id}/template")
            .order_by(AuditEvent.created_at.desc())
        ).first()
    assert event is not None
    assert event.detail == {"template": "retomada", "language": "pt_BR", "variables": 3}
    assert "Ana" not in json.dumps([event.detail, event.params])


def test_variavel_nomeada_vai_com_o_nome(client: TestClient, fake: FakeMeta) -> None:
    _, conversation = _conversation(client, "nomeada", "5511600000008")
    body = {
        "type": "BODY",
        "text": "Oi, {{nome}}, {{nome}}!",
        "example": {"body_text_named_params": [{"param_name": "nome", "example": "Ana"}]},
    }
    fake.pages = [[_template(parameter_format="NAMED", components=[body])]]
    # um valor com cara de variável sai como texto
    sent = _send(client, conversation, values={"body:nome": "{{nome}}"})
    assert sent.status_code == 200, sent.text
    assert sent.json()["messages"][-1]["text"] == "Oi, {{nome}}, {{nome}}!"
    assert fake.templates_sent[0]["template"]["components"] == [
        {
            "type": "body",
            "parameters": [{"type": "text", "parameter_name": "nome", "text": "{{nome}}"}],
        }
    ]


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"header:1": "42", "body:1": "Ana"},
        {**VALUES, "body:3": "a mais"},
        {**VALUES, "body:1": "   "},
        {**VALUES, "body:1": "duas\nlinhas"},
        {**VALUES, "body:1": "um\ttab"},
        {**VALUES, "body:1": "cinco     espaços"},
        {**VALUES, "header:1": "x" * 60},
        {**VALUES, "body:1": "x" * 1020},
        {**VALUES, "body:1": "x" * 1025},
    ],
)
def test_variaveis_conferidas_na_api(
    values: dict[str, str], client: TestClient, fake: FakeMeta
) -> None:
    _, conversation = _conversation(client, "variáveis", "5511600000009")
    assert _send(client, conversation, values=values).status_code == 422
    assert fake.templates_sent == []


def test_modelo_que_deixou_de_ser_aprovado_nao_sai(client: TestClient, fake: FakeMeta) -> None:
    _, conversation = _conversation(client, "reprovado", "5511600000010")
    fake.pages = [[_template(status="PAUSED"), _template("retomada_2")]]
    assert _send(client, conversation).status_code == 409
    assert _send(client, conversation, name="retomada_2", language="en").status_code == 409
    assert fake.templates_sent == []


def test_texto_livre_recusado_fora_da_janela(client: TestClient, fake: FakeMeta) -> None:
    channel, conversation = _conversation(client, "janela", "5511600000011")
    path = f"/api/v1/conversations/{conversation}/reply"
    detail = _detail(client, conversation)
    assert detail["free_text_allowed"] and detail["window_closes_at"]
    _age(channel, 23.9)
    assert client.post(path, json={"text": "dentro"}).status_code == 200
    _age(channel, 24.1)
    fake.sent.clear()
    refused = client.post(path, json={"text": "fora"})
    assert refused.status_code == 409 and "24 horas" in refused.json()["detail"]
    assert fake.sent == []
    assert _detail(client, conversation)["free_text_allowed"] is False
    # a mensagem nova da pessoa abre de novo
    _wa_post(client, channel, _wa_body("5511600000011", "voltei"))
    assert client.post(path, json={"text": "dentro"}).status_code == 200


def test_janela_conta_da_hora_do_whatsapp(client: TestClient, fake: FakeMeta) -> None:
    channel, conversation = _conversation(client, "webhook atrasado", "5511600000012")
    payload = json.loads(_wa_body("5511600000012", "mandei ontem"))
    message = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    message["timestamp"] = str(int((datetime.now(UTC) - timedelta(hours=25)).timestamp()))
    _wa_post(client, channel, json.dumps(payload).encode())
    assert _detail(client, conversation)["free_text_allowed"] is False


def test_recusa_da_meta_por_janela_fecha_a_nossa(client: TestClient, fake: FakeMeta) -> None:
    channel, conversation = _conversation(client, "meta discorda", "5511600000013")
    path = f"/api/v1/conversations/{conversation}/reply"
    fake.fail_status = 400
    refused = client.post(path, json={"text": "oi"})
    assert refused.status_code == 409 and "modelo de mensagem" in refused.json()["detail"]
    assert _detail(client, conversation)["free_text_allowed"] is False
    fake.fail_status = None
    _wa_post(client, channel, _wa_body("5511600000013", "oi"))
    assert client.post(path, json={"text": "oi"}).status_code == 200

    # a recusa também pode chegar depois do aceite, pelo webhook de status
    wamid = _messages(channel)[-1].external_id.removeprefix("out:")
    status = {"id": wamid, "status": "failed", "errors": [{"code": 131047}]}
    body = json.dumps({"entry": [{"changes": [{"value": {"statuses": [status]}}]}]}).encode()
    _wa_post(client, channel, body)
    assert _detail(client, conversation)["free_text_allowed"] is False


def test_slack_nao_tem_janela_nem_modelo(client: TestClient, fake: FakeMeta) -> None:
    channel = _channel(client, "slack", _agent(client, "slack sem janela"), SLACK)
    event = {
        "type": "message",
        "channel_type": "im",
        "user": "U1",
        "channel": "D1",
        "ts": "1700000000.1",
        "text": "oi",
    }
    _slack_post(client, channel, {"type": "event_callback", "event_id": "E1", "event": event})
    (conversation,) = client.get(f"/api/v1/conversations?channel_id={channel}").json()
    path = f"/api/v1/conversations/{conversation['id']}"
    client.post(f"{path}/take").raise_for_status()
    _age(channel, 100)
    detail = client.get(path).json()
    assert detail["free_text_allowed"] and detail["window_closes_at"] is None
    assert client.post(f"{path}/reply", json={"text": "oi"}).status_code == 200
    assert client.get(f"{path}/templates").status_code == 409
    assert _send(client, conversation["id"]).status_code == 409


def test_dois_cliques_mandam_uma_vez(client: TestClient, fake: FakeMeta) -> None:
    channel, conversation = _conversation(client, "dois cliques", "5511600000014")
    request_id = str(uuid.uuid4())
    both_read = threading.Barrier(2, timeout=30)
    fake.on_read = both_read.wait
    statuses: list[int] = []

    def click() -> None:
        statuses.append(_send(client, conversation, request_id=request_id).status_code)

    clicks = [threading.Thread(target=click) for _ in range(2)]
    for thread in clicks:
        thread.start()
    for thread in clicks:
        thread.join()
    assert statuses == [200, 200] and len(fake.templates_sent) == 1
    fake.on_read = None
    # a resposta perdida e repetida também não; o mesmo id com outro texto é recusado
    assert _send(client, conversation, request_id=request_id).status_code == 200
    changed = {**VALUES, "body:1": "Bia"}
    assert _send(client, conversation, request_id=request_id, values=changed).status_code == 409
    assert len(fake.templates_sent) == 1
    assert len([m for m in _messages(channel) if (m.meta or {}).get("template")]) == 1


def test_recusa_pode_ser_repetida_e_falta_de_resposta_nao(
    client: TestClient, fake: FakeMeta
) -> None:
    channel, conversation = _conversation(client, "repetir", "5511600000015")
    request_id = str(uuid.uuid4())
    fake.fail_status, fake.fail_code = 400, 132015
    refused = _send(client, conversation, request_id=request_id)
    assert refused.status_code == 502 and "pausado" in refused.json()["detail"]
    # modelo pausado não é defeito do canal
    failing = client.get("/api/v1/operations/failed-channels").json()
    assert channel not in [item["id"] for item in failing]
    fake.fail_status = None
    assert _send(client, conversation, request_id=request_id).status_code == 200

    request_id = str(uuid.uuid4())
    fake.sent.clear()
    fake.fail_with = httpx.ReadTimeout("sem resposta")
    assert _send(client, conversation, request_id=request_id).status_code == 502
    fake.fail_with = None
    again = _send(client, conversation, request_id=request_id)
    assert again.status_code == 409 and "pode ter chegado" in again.json()["detail"]
    assert fake.templates_sent == []


def test_so_quem_esta_com_a_conversa_envia(client: TestClient, fake: FakeMeta) -> None:
    from app.db import get_engine
    from app.models.channel import ChannelConversation

    _, conversation = _conversation(client, "dono", "5511600000016", take=False)
    assert _send(client, conversation).status_code == 409
    client.post(f"/api/v1/conversations/{conversation}/take").raise_for_status()

    def someone_else_takes() -> None:
        """Outra pessoa assume enquanto a Meta responde com os modelos."""
        with Session(get_engine()) as session:
            row = session.get(ChannelConversation, uuid.UUID(conversation))
            assert row is not None
            row.assigned_to = "outra-pessoa"
            session.commit()

    fake.on_read = someone_else_takes
    assert _send(client, conversation).status_code == 409
    assert fake.templates_sent == []


def test_quem_pediu_para_sair_nao_recebe(
    client: TestClient, fake: FakeMeta, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service
    from app.data_subjects import new_erase_request
    from app.db import get_engine

    channel, conversation = _conversation(client, "saída", "5511600000017")
    _wa_post(client, channel, _wa_body("5511600000017", "sair"))
    assert _send(client, conversation).status_code == 404

    # a exclusão falhou e a conversa ficou: assumir de novo não libera o envio
    channel, conversation = _conversation(client, "saída que falhou", "5511600000018")
    monkeypatch.setattr(service, "_close_and_erase", lambda *_args: None)
    monkeypatch.setattr(service, "_erase_request", lambda *_args: (uuid.uuid4(), []))
    _wa_post(client, channel, _wa_body("5511600000018", "sair"))
    client.post(f"/api/v1/conversations/{conversation}/take").raise_for_status()
    refused = _send(client, conversation)
    assert refused.status_code == 409 and "pediu para sair" in refused.json()["detail"]

    _, conversation = _conversation(client, "saída em andamento", "5511600000019")
    with Session(get_engine()) as session:
        new_erase_request(session, "whatsapp:5511600000019", "teste", "panel")
    assert _send(client, conversation).status_code == 409
    assert fake.templates_sent == []


def test_toque_na_resposta_rapida_chega_como_texto(client: TestClient, fake: FakeMeta) -> None:
    agent = _agent(client, "resposta rápida")
    channel = _channel(client, "whatsapp", agent, WA)
    message = {
        "from": "5511600000020",
        "id": "wamid.botao",
        "type": "button",
        "button": {"text": "Quero falar", "payload": "Quero falar"},
    }
    body = {"entry": [{"changes": [{"value": {"messages": [message]}}]}]}
    _wa_post(client, channel, json.dumps(body).encode())
    assert _messages(channel)[0].text == "Quero falar" and len(_runs(agent)) == 1
    assert len(_texts(fake)) == 1


def test_so_a_rota_de_quem_atende_manda_modelo() -> None:
    """O agente nunca inicia conversa: nada fora da rota alcança o envio de modelo."""
    from pathlib import Path

    callers = {
        path.name
        for path in Path("app").rglob("*.py")
        if re.search(r"whatsapp_send_template\(", path.read_text(encoding="utf-8"))
    }
    assert callers == {"providers.py", "conversations.py"}


def test_leitor_nao_atende() -> None:
    from app.authz import Scope
    from app.schemas.user import ROLE_SCOPES

    handles = {
        str(role) for role, scopes in ROLE_SCOPES.items() if Scope.CONVERSATIONS_HANDLE in scopes
    }
    assert "editor" in handles and "viewer" not in handles


def test_modelo_sai_para_quem_nao_mostra_o_telefone(client: TestClient, fake: FakeMeta) -> None:
    from tests.test_whatsapp_sem_telefone import _body, _new_bsuid

    channel, _ = _conversation(client, "modelo sem telefone", "5511600000099")
    bsuid = _new_bsuid()
    _wa_post(client, channel, _body(bsuid=bsuid))
    conversation = next(
        item["id"]
        for item in client.get(f"/api/v1/conversations?channel_id={channel}").json()
        if item["user_id"] == f"whatsapp:{bsuid}"
    )
    client.post(f"/api/v1/conversations/{conversation}/take").raise_for_status()

    _send(client, conversation).raise_for_status()

    (sent,) = fake.templates_sent
    assert sent["recipient"] == bsuid
    assert "to" not in sent
