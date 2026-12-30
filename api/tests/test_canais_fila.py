"""Fila por conversa, pedidos na entrada e entregas recusadas nos canais (ADR-0051)."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from agno.models.response import ModelResponse
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.fake_models import FixedReplyModel
from tests.test_channels import (
    REPLY,
    SLACK,
    WA,
    FakeProviders,
    _agent,
    _channel,
    _slack_post,
    _wa_body,
    _wa_post,
    client,
    db_url,
    fake,
)

__all__ = ["client", "db_url", "fake"]


class NothingAllowed:
    """Limitador que recusa tudo."""

    def check(self, key: str, limit: int, window: int = 60) -> None:
        # a conta dos pedidos de saída e de atendente é outra
        if not key.startswith("channel-command:"):
            raise HTTPException(status_code=429)


def _inbound(sender: str, text: str | None) -> Any:
    from app.channels import providers

    return providers.Inbound(
        external_id=f"wamid.{uuid.uuid4().hex}",
        conversation_key=sender,
        sender=sender,
        text=text,
        reply_to={"to": sender},
    )


def _messages(channel: str) -> list[Any]:
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    with Session(get_engine()) as session:
        rows = session.scalars(
            select(ChannelMessage)
            .where(ChannelMessage.channel_id == uuid.UUID(channel))
            .order_by(ChannelMessage.created_at)
        ).all()
        session.expunge_all()
        return list(rows)


def _texts(fake: FakeProviders) -> list[str]:
    return [body["text"]["body"] for _, body in fake.sent if "to" in body]


def _set_welcome(client: TestClient, channel: str, text: str) -> None:
    current = next(c for c in client.get("/api/v1/channels").json() if c["id"] == channel)
    client.put(
        f"/api/v1/channels/{channel}", json={**current, "welcome_message": text, "credentials": {}}
    ).raise_for_status()


def test_mensagem_gravada_antes_do_200(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.channels import service

    async def process_that_never_ran(*_args: Any, **_kwargs: Any) -> None:
        """Como se o processo caísse logo depois do 200."""

    monkeypatch.setattr(service, "handle", process_that_never_ran)
    monkeypatch.setattr(service, "process", process_that_never_ran, raising=False)
    channel = _channel(client, "whatsapp", _agent(client, "gravar antes"), WA)
    assert _wa_post(client, channel, _wa_body("5511800000001", "oi")).status_code == 200
    assert [(m.text, m.status) for m in _messages(channel)] == [("oi", "received")]


def test_sair_vale_acima_do_limite(client: TestClient, fake: FakeProviders) -> None:
    from app.channels import service

    channel = _channel(client, "whatsapp", _agent(client, "sair no limite"), WA)
    asyncio.run(
        service.handle(uuid.UUID(channel), [_inbound("5511800000002", "sair")], NothingAllowed())
    )
    assert _texts(fake) == [service.EXIT_MESSAGE]
    assert _messages(channel) == []


def test_pedido_de_atendente_vale_acima_do_limite(client: TestClient) -> None:
    from app.channels import service

    channel = _channel(client, "whatsapp", _agent(client, "atendente no limite"), WA)
    asyncio.run(
        service.handle(
            uuid.UUID(channel),
            [_inbound("5511800000003", "quero falar com atendente")],
            NothingAllowed(),
        )
    )
    (conversation,) = client.get(f"/api/v1/conversations?channel_id={channel}").json()
    assert conversation["status"] == "human"


def test_mencao_no_slack_nao_atrapalha_a_palavra_de_saida(
    client: TestClient, fake: FakeProviders
) -> None:
    from app.channels import service

    channel = _channel(client, "slack", _agent(client, "menção"), SLACK)
    event = {
        "type": "event_callback",
        "event_id": "Ev-mencao",
        "event": {
            "type": "app_mention",
            "user": "U_MENCAO",
            "text": "<@U0BOT> sair",
            "channel": "C1",
            "ts": "1700000000.111100",
        },
    }
    assert _slack_post(client, channel, event).status_code == 200
    assert [body.get("text") for _, body in fake.sent] == [service.EXIT_MESSAGE]


def test_evento_de_outro_numero_do_whatsapp_e_ignorado(
    client: TestClient, fake: FakeProviders
) -> None:
    channel = _channel(client, "whatsapp", _agent(client, "outro número"), WA)
    payload = json.loads(_wa_body("5511800000004", "oi"))
    value = payload["entry"][0]["changes"][0]["value"]
    value["metadata"] = {"phone_number_id": "9999999999"}
    assert _wa_post(client, channel, json.dumps(payload).encode()).status_code == 200
    assert fake.sent == [] and _messages(channel) == []

    value["metadata"] = {"phone_number_id": WA["phone_number_id"]}
    _wa_post(client, channel, json.dumps(payload).encode())
    assert _texts(fake) == [REPLY]


def test_entrega_recusada_depois_do_envio_vira_falha(client: TestClient) -> None:
    channel = _channel(client, "whatsapp", _agent(client, "entrega"), WA)
    _wa_post(client, channel, _wa_body("5511800000005", "oi"))
    sent = next(m for m in _messages(channel) if m.direction == "out")
    status = {
        "id": sent.external_id.removeprefix("out:"),
        "status": "failed",
        "errors": [{"code": 131047, "title": "detalhe da Meta"}],
    }
    payload = {"entry": [{"changes": [{"value": {"statuses": [status]}}]}]}
    assert _wa_post(client, channel, json.dumps(payload).encode()).status_code == 200
    failed = next(m for m in _messages(channel) if m.id == sent.id)
    assert failed.status == "failed"
    assert "24 horas" in failed.error and "detalhe da Meta" not in failed.error


def test_aviso_sai_mesmo_quando_a_primeira_mensagem_e_midia(
    client: TestClient, fake: FakeProviders
) -> None:
    from app.channels import service

    channel = _channel(client, "whatsapp", _agent(client, "aviso com áudio"), WA)
    _set_welcome(client, channel, "Sou um assistente automático.")
    _wa_post(client, channel, _wa_body("5511800000006", None))
    _wa_post(client, channel, _wa_body("5511800000006", "oi"))
    assert _texts(fake) == ["Sou um assistente automático.", service.ONLY_TEXT, REPLY]


def test_aviso_recusado_pelo_provedor_volta_a_sair(client: TestClient, fake: FakeProviders) -> None:
    channel = _channel(client, "whatsapp", _agent(client, "aviso recusado"), WA)
    _set_welcome(client, channel, "Sou um assistente automático.")
    fake.fail_status = 500
    _wa_post(client, channel, _wa_body("5511800000007", "oi"))
    fake.fail_status = None
    fake.sent.clear()
    _wa_post(client, channel, _wa_body("5511800000007", "alô?"))
    assert _texts(fake) == ["Sou um assistente automático.", REPLY]


class RecordingModel(FixedReplyModel):
    """Guarda o que cada chamada recebeu e segura a primeira até o teste liberar."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(id="claude-haiku-4-5", reply=REPLY, tokens=1, **kwargs)
        self.turns: list[str] = []
        self.systems: list[str] = []
        self.running = 0
        self.peak = 0
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        messages = kwargs.get("messages") or args[0]
        self.turns.append(next(m.content for m in reversed(messages) if m.role == "user"))
        self.systems.append("\n".join(str(m.content) for m in messages if m.role == "system"))
        self.running += 1
        self.peak = max(self.peak, self.running)
        self.entered.set()
        try:
            await self.release.wait()
        finally:
            self.running -= 1
        return await super().ainvoke(*args, **kwargs)


def _use_model(monkeypatch: pytest.MonkeyPatch) -> RecordingModel:
    from app.agents import factory

    model = RecordingModel()
    monkeypatch.setattr(factory, "resolve_model", lambda *_args, **_kwargs: model)
    return model


@pytest.mark.asyncio
async def test_mensagens_seguidas_viram_um_turno_em_ordem(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service

    model = _use_model(monkeypatch)
    channel = _channel(client, "whatsapp", _agent(client, "rajada"), WA)
    channel_id, person = uuid.UUID(channel), "5511800000008"
    first = asyncio.create_task(service.handle(channel_id, [_inbound(person, "oi")]))
    await asyncio.wait_for(model.entered.wait(), 20)
    # chegam enquanto o agente pensa na primeira
    others = []
    for text in ("meu pedido", "é o 4421"):
        others.append(asyncio.create_task(service.handle(channel_id, [_inbound(person, text)])))
        await asyncio.sleep(1)
    turns_while_busy = list(model.turns)
    model.release.set()
    await asyncio.wait_for(asyncio.gather(first, *others), 30)
    assert turns_while_busy == ["oi"]
    assert model.turns == ["oi", "meu pedido\né o 4421"]
    assert model.peak == 1
    assert _texts(fake) == [REPLY, REPLY]
    assert {m.status for m in _messages(channel) if m.direction == "in"} == {"answered"}


@pytest.mark.asyncio
async def test_sair_durante_a_resposta_descarta_o_que_o_agente_disser(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service

    model = _use_model(monkeypatch)
    channel = _channel(client, "whatsapp", _agent(client, "sair no meio"), WA)
    channel_id, person = uuid.UUID(channel), "5511800000009"
    first = asyncio.create_task(service.handle(channel_id, [_inbound(person, "oi")]))
    await asyncio.wait_for(model.entered.wait(), 20)
    leaving = asyncio.create_task(service.handle(channel_id, [_inbound(person, "sair")]))
    await asyncio.sleep(1)
    model.release.set()
    await asyncio.wait_for(asyncio.gather(first, leaving), 60)
    assert _texts(fake) == [service.EXIT_MESSAGE]
    assert _messages(channel) == []


@pytest.mark.asyncio
async def test_teto_de_respostas_ao_mesmo_tempo(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service
    from app.settings import get_settings

    monkeypatch.setattr(get_settings(), "channel_max_concurrent", 1, raising=False)
    model = _use_model(monkeypatch)
    channel_id = uuid.UUID(_channel(client, "whatsapp", _agent(client, "teto"), WA))
    both = asyncio.gather(
        *(service.handle(channel_id, [_inbound(f"551180000001{n}", "oi")]) for n in range(2))
    )
    await asyncio.wait_for(model.entered.wait(), 20)
    # tempo de sobra para a segunda conversa entrar, se o teto não valesse
    await asyncio.sleep(3)
    model.release.set()
    await asyncio.wait_for(both, 30)
    assert len(model.turns) == 2 and model.peak == 1


@pytest.mark.asyncio
async def test_canal_cheio_nao_segura_os_outros(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Um canal sozinho não ocupa todas as vagas do processo (Fase 67)."""
    from app.channels import service
    from app.settings import get_settings

    monkeypatch.setattr(get_settings(), "channel_max_concurrent", 2, raising=False)
    model = _use_model(monkeypatch)
    busy = uuid.UUID(_channel(client, "whatsapp", _agent(client, "canal cheio"), WA))
    other = uuid.UUID(_channel(client, "whatsapp", _agent(client, "outro canal"), WA))
    crowd = [
        asyncio.create_task(service.handle(busy, [_inbound(f"551180000007{n}", "cheio")]))
        for n in range(3)
    ]
    try:
        await asyncio.wait_for(model.entered.wait(), 20)
        # tempo de sobra para o canal cheio tomar a segunda vaga, se pudesse
        await asyncio.sleep(3)
        crowd.append(asyncio.create_task(service.handle(other, [_inbound("5511800000080", "eu")])))
        await asyncio.sleep(3)
        waiting_for_release = sorted(model.turns)
    finally:
        model.release.set()
        await asyncio.wait_for(asyncio.gather(*crowd), 30)
    assert waiting_for_release == ["cheio", "eu"]


@pytest.mark.parametrize(("total", "per_channel"), [(1, 1), (2, 1), (4, 3), (8, 6), (64, 48)])
def test_vagas_de_cada_canal(total: int, per_channel: int) -> None:
    from app.channels.service import channel_share

    assert channel_share(total) == per_channel


@pytest.mark.asyncio
async def test_agente_recebe_o_que_o_atendente_disse(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service

    model = _use_model(monkeypatch)
    model.release.set()
    channel = _channel(client, "whatsapp", _agent(client, "volta do atendente"), WA)
    channel_id, person = uuid.UUID(channel), "5511800000012"
    await service.handle(channel_id, [_inbound(person, "oi")])
    assert "pessoa da equipe" not in model.systems[-1]
    (conversation,) = client.get(f"/api/v1/conversations?channel_id={channel}").json()
    url = f"/api/v1/conversations/{conversation['id']}"
    client.post(f"{url}/take").raise_for_status()
    client.post(
        f"{url}/reply", json={"text": "Troca aprovada, CPF 529.982.247-25."}
    ).raise_for_status()
    client.post(f"{url}/release").raise_for_status()
    await service.handle(channel_id, [_inbound(person, "e agora?")])
    assert "Troca aprovada" in model.systems[-1]
    assert "529.982.247-25" not in model.systems[-1]


def test_retomada_cumpre_o_pedido_de_saida(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    async def process_that_never_ran(*_args: Any, **_kwargs: Any) -> None:
        """Como se o processo caísse logo depois do 200."""

    channel = _channel(client, "whatsapp", _agent(client, "saída presa"), WA)
    with monkeypatch.context() as patch:
        patch.setattr(service, "process", process_that_never_ran, raising=False)
        _wa_post(client, channel, _wa_body("5511800000013", "sair"))
    with Session(get_engine()) as session:
        # mais de uma hora parada: a mensagem comum caduca, o pedido de saída não
        for message in session.scalars(
            select(ChannelMessage).where(ChannelMessage.channel_id == uuid.UUID(channel))
        ):
            message.created_at = datetime.now(UTC) - timedelta(hours=3)
        session.commit()
    asyncio.run(service.retry_stuck())
    assert _texts(fake) == [service.EXIT_MESSAGE]
    assert _messages(channel) == []


def test_canal_parado_aparece_em_operacao_e_avisa(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import alerts
    from app.db import get_engine

    channel = _channel(client, "whatsapp", _agent(client, "token vencido"), WA)
    sent: list[dict[str, Any]] = []
    reachable = False

    def broadcast(_session: Session, event: str, data: dict[str, Any], _text: str) -> int:
        sent.append({"event": event, **data})
        return int(reachable)

    monkeypatch.setattr(alerts, "destinations_for", lambda *_args: ["destino"])
    monkeypatch.setattr(alerts, "broadcast", broadcast)
    # o aviso é um por dia: perto da meia-noite, as horas somadas abaixo cairiam no dia seguinte
    now = datetime.now(UTC).replace(hour=12)

    def check(moment: datetime) -> int:
        """Quantos avisos deste canal saíram nesta rodada."""
        before = len([item for item in sent if item["channel_id"] == channel])
        with Session(get_engine()) as session:
            alerts.check_channels(session, moment)
        return len([item for item in sent if item["channel_id"] == channel]) - before

    def failing() -> list[dict[str, Any]]:
        listed = client.get("/api/v1/operations/failed-channels").json()
        return [item for item in listed if item["id"] == channel]

    def health() -> str:
        """Situação dos canais na página de saúde da instância."""
        body = client.get("/api/v1/instance/health").json()
        return next(part["status"] for part in body["parts"] if part["key"] == "channels")

    # janela de 24 horas fechada é regra da conversa, não defeito do canal
    fake.fail_status = 400
    _wa_post(client, channel, _wa_body("5511800000014", "olá"))
    assert failing() == [] and health() == "ok"
    fake.fail_status, fake.fail_code = 401, 190
    _wa_post(client, channel, _wa_body("5511800000014", "oi"))
    assert failing()[0]["failures"] == 1 and "WhatsApp" in failing()[0]["last_error"]
    # uma recusa isolada aparece na tela, mas ainda não avisa
    assert check(now) == 0 and health() == "attention"
    for text in ("alô", "tem alguém?"):
        _wa_post(client, channel, _wa_body("5511800000014", text))
    # nenhum destino recebeu: tenta de novo na hora seguinte, não a cada minuto
    assert [check(now), check(now)] == [1, 0]
    assert health() == "failing"
    reachable = True
    later = now + timedelta(hours=1)
    assert [check(later), check(later + timedelta(hours=1))] == [1, 0]

    # o canal voltou a enviar
    fake.fail_status = None
    _wa_post(client, channel, _wa_body("5511800000014", "voltou?"))
    assert failing() == []


def test_fila_do_atendente_comeca_por_quem_espera_mais(client: TestClient) -> None:
    channel = _channel(client, "whatsapp", _agent(client, "ordem da fila"), WA)
    for person in ("5511800000015", "5511800000016"):
        _wa_post(client, channel, _wa_body(person, "quero um atendente"))
    listed = client.get(f"/api/v1/conversations?channel_id={channel}&status=human&limit=1").json()
    assert listed[0]["user_id"] == "whatsapp:5511800000015"


def test_dois_atendentes_nao_respondem_a_mesma_conversa(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.routers import conversations

    attendant = "ana"
    monkeypatch.setattr(conversations, "_actor", lambda _request: attendant)
    channel = _channel(client, "whatsapp", _agent(client, "dois atendentes"), WA)
    _wa_post(client, channel, _wa_body("5511800000017", "quero um atendente"))
    (conversation,) = client.get(f"/api/v1/conversations?channel_id={channel}").json()
    url = f"/api/v1/conversations/{conversation['id']}"
    # quem responde primeiro fica com a conversa
    assert client.post(f"{url}/reply", json={"text": "Oi, sou a Ana"}).status_code == 200
    attendant = "bia"
    refused = client.post(f"{url}/reply", json={"text": "Oi, sou a Bia"})
    assert refused.status_code == 409 and "Outra pessoa" in refused.json()["detail"]
    client.post(f"{url}/take").raise_for_status()
    assert client.post(f"{url}/reply", json={"text": "Assumi"}).status_code == 200


def _wa_batch(sender: str, texts: list[str | None]) -> bytes:
    """Um webhook com várias mensagens da mesma pessoa, como a Meta manda sob carga."""
    payload = json.loads(_wa_body(sender, texts[0]))
    messages = payload["entry"][0]["changes"][0]["value"]["messages"]
    for text in texts[1:]:
        extra = json.loads(_wa_body(sender, text))
        messages += extra["entry"][0]["changes"][0]["value"]["messages"]
    return json.dumps(payload).encode()


def test_sair_no_mesmo_webhook_passa_na_frente(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service

    model = _use_model(monkeypatch)
    model.release.set()
    channel = _channel(client, "whatsapp", _agent(client, "sair no lote"), WA)
    body = _wa_batch("5511800000020", ["oi", None, "sair"])
    assert _wa_post(client, channel, body).status_code == 200
    assert model.turns == []
    assert _texts(fake) == [service.EXIT_MESSAGE]
    assert _messages(channel) == []


@pytest.mark.asyncio
async def test_queda_no_meio_do_turno_nao_responde_a_mensagem_juntada(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service

    class ProcessDied(BaseException):
        """O processo caiu com o modelo já chamado: nada mais deste turno roda."""

    async def die(*_args: Any, **_kwargs: Any) -> None:
        raise ProcessDied

    channel = _channel(client, "whatsapp", _agent(client, "queda no turno"), WA)
    channel_id, person = uuid.UUID(channel), "5511800000021"
    accepted = await asyncio.to_thread(
        service.accept, channel_id, [_inbound(person, "meu pedido"), _inbound(person, "é o 4421")]
    )
    with monkeypatch.context() as patch:
        patch.setattr(service, "_run_message", die)
        with pytest.raises(ProcessDied):
            await service.process(channel_id, accepted)
    await service.retry_stuck(datetime.now(UTC) + timedelta(minutes=5))
    # a resposta do turno pode ter saído antes da queda: responder só a segunda a repetiria.
    # Só as desta pessoa: a retomada também responde o que outros testes deixaram na fila
    assert [body for _, body in fake.sent if body.get("to") == person] == []
    assert [m.status for m in _messages(channel)] == ["failed", "failed"]


@pytest.mark.asyncio
async def test_quem_esperava_vaga_e_passou_para_atendente_nao_recebe_o_agente(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service
    from app.settings import get_settings

    monkeypatch.setattr(get_settings(), "channel_max_concurrent", 1, raising=False)
    model = _use_model(monkeypatch)
    channel = _channel(client, "whatsapp", _agent(client, "espera de vaga"), WA)
    channel_id = uuid.UUID(channel)
    first = asyncio.create_task(service.handle(channel_id, [_inbound("5511800000022", "oi")]))
    await asyncio.wait_for(model.entered.wait(), 20)
    second = asyncio.create_task(service.handle(channel_id, [_inbound("5511800000023", "ajuda")]))
    await asyncio.sleep(1)
    waiting = next(
        item
        for item in client.get(f"/api/v1/conversations?channel_id={channel}").json()
        if item["user_id"] == "whatsapp:5511800000023"
    )
    client.post(f"/api/v1/conversations/{waiting['id']}/take").raise_for_status()
    model.release.set()
    await asyncio.wait_for(asyncio.gather(first, second), 30)
    assert model.turns == ["oi"]
    assert [m.status for m in _messages(channel) if m.text == "ajuda"] == ["attendant"]


@pytest.mark.asyncio
async def test_falha_do_agente_depois_da_passagem_nao_fala_por_cima_do_atendente(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service

    channel = _channel(client, "whatsapp", _agent(client, "falha tardia"), WA)

    async def taken_then_failed(_target: Any, saved: Any, *_args: Any) -> None:
        client.post(f"/api/v1/conversations/{saved.conversation_id}/take").raise_for_status()
        raise TimeoutError

    monkeypatch.setattr(service, "_run_message", taken_then_failed)
    await service.handle(uuid.UUID(channel), [_inbound("5511800000024", "oi")])
    assert _texts(fake) == []
    assert [m.status for m in _messages(channel)] == ["failed"]


@pytest.mark.asyncio
async def test_turno_ja_respondido_por_outro_nao_abandona_a_mensagem_seguinte(
    client: TestClient, fake: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service

    channel_id = uuid.UUID(_channel(client, "whatsapp", _agent(client, "turno velho"), WA))
    person = "5511800000025"
    (first,) = await asyncio.to_thread(service.accept, channel_id, [_inbound(person, "oi")])
    conversation_id = first.saved.conversation_id
    # turno montado antes da espera por vaga; outro worker respondeu à mensagem nesse meio tempo
    stale = await asyncio.to_thread(service._next_turn, conversation_id)
    await asyncio.to_thread(service._mark, first.saved.message_id, service.ANSWERED)
    await asyncio.to_thread(service.accept, channel_id, [_inbound(person, "e o prazo?")])
    read_queue, stale_turns = service._next_turn, [stale]
    monkeypatch.setattr(
        service,
        "_next_turn",
        lambda conversation: stale_turns.pop() if stale_turns else read_queue(conversation),
    )
    loaded = await asyncio.to_thread(service._load, channel_id)
    assert loaded is not None
    await asyncio.wait_for(service.drain(*loaded, conversation_id), 30)
    assert _texts(fake) == [REPLY]
