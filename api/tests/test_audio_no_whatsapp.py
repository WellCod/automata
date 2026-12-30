"""Áudio do WhatsApp transcrito (ADR-0061), com Meta e OpenAI falsas."""

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import httpx2
import pytest
from fastapi.testclient import TestClient
from openai import OpenAI
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tests.test_canais_fila import NothingAllowed, _messages, _texts
from tests.test_channels import (
    REPLY,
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

MEDIA_URL = "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1"
SPOKEN = "Quando chega meu pedido?"
# TOC 0x78: um quadro CELT de 20 ms
FRAME_20_MS = b"\x78" + b"voz-secreta"


def _page(
    packets: list[bytes], granule: int, flags: int = 0, serial: bytes = b"\x01\0\0\0"
) -> bytes:
    sizes = b""
    for packet in packets:
        sizes += b"\xff" * (len(packet) // 255) + bytes([len(packet) % 255])
    header = b"OggS\0" + bytes([flags]) + granule.to_bytes(8, "little", signed=True) + serial
    return header + b"\0" * 8 + bytes([len(sizes)]) + sizes + b"".join(packets)


def _ogg(seconds: float, declared: float | None = None) -> bytes:
    """Ogg Opus com quadros de 20 ms; `declared` é a duração que o arquivo diz ter."""
    head = b"OpusHead\x01\x01" + (312).to_bytes(2, "little") + b"\x80\xbb\0\0\0\0\0"
    pages = _page([head], 0, flags=2) + _page([b"OpusTags" + b"\0" * 8], 0)
    frames = round(seconds * 50)
    end = int((seconds if declared is None else declared) * 48_000) + 312
    for start in range(0, frames, 50):
        pages += _page([FRAME_20_MS] * min(50, frames - start), end)
    return pages


class FakeCloud(FakeProviders):
    """Meta com mídia e OpenAI com transcrição, guardando o que recebeu."""

    def __init__(self) -> None:
        super().__init__()
        self.audio = _ogg(30)
        self.media_url = MEDIA_URL
        self.media: dict[str, Any] = {}
        self.media_headers: dict[str, str] = {}
        self.media_status = 200
        self.downloads: list[httpx.Request] = []
        self.spoken = SPOKEN
        self.usage: dict[str, Any] | None = {"type": "duration", "seconds": 30}
        self.transcription_status = 200
        self.transcriptions: list[bytes] = []
        self.on_transcribe: Any = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return super().handler(request)
        self.downloads.append(request)
        if request.url.host == "graph.facebook.com":
            info = {"url": self.media_url, "mime_type": "audio/ogg; codecs=opus", **self.media}
            return httpx.Response(200, json=info)
        # como stream: o corpo pronto do httpx já vem consumido e não dá para ler aos pedaços
        return httpx.Response(
            self.media_status, stream=httpx.ByteStream(self.audio), headers=self.media_headers
        )

    def openai(self, request: httpx2.Request) -> httpx2.Response:
        self.transcriptions.append(request.read())
        if self.on_transcribe:
            self.on_transcribe()
        if self.transcription_status != 200:
            return httpx2.Response(self.transcription_status, json={"error": {"message": "x"}})
        body: dict[str, Any] = {"text": self.spoken}
        return httpx2.Response(200, json=body | ({"usage": self.usage} if self.usage else {}))


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeCloud:
    return install_fake_cloud(monkeypatch)


def install_fake_cloud(monkeypatch: pytest.MonkeyPatch) -> FakeCloud:
    """Meta e OpenAI falsas no lugar das de verdade, com a chave configurada."""
    from app.channels import audio, providers

    fake = FakeCloud()
    monkeypatch.setenv("OPENAI_API_KEY", "chave-falsa")
    monkeypatch.setattr(
        providers, "_http", lambda: httpx.Client(transport=httpx.MockTransport(fake.handler))
    )
    monkeypatch.setattr(
        audio,
        "_client",
        lambda: OpenAI(
            max_retries=0,
            base_url="https://api.openai.com/v1",
            http_client=httpx2.Client(transport=httpx2.MockTransport(fake.openai)),
        ),
    )
    return fake


def _audio_body(
    sender: str, msg_id: str | None = None, mime: str = "audio/ogg; codecs=opus"
) -> bytes:
    message = {
        "from": sender,
        "id": msg_id or f"wamid.{uuid.uuid4().hex}",
        "type": "audio",
        "audio": {"id": "123456", "mime_type": mime, "voice": True, "url": MEDIA_URL},
    }
    return json.dumps({"entry": [{"changes": [{"value": {"messages": [message]}}]}]}).encode()


def _configure(client: TestClient, channel: str, **changes: Any) -> httpx.Response:
    current = next(c for c in client.get("/api/v1/channels").json() if c["id"] == channel)
    return client.put(f"/api/v1/channels/{channel}", json={**current, "credentials": {}, **changes})


def _listening(client: TestClient, name: str, **changes: Any) -> tuple[str, str]:
    """Agente e canal com a transcrição ligada."""
    agent = _agent(client, name)
    channel = _channel(client, "whatsapp", agent, WA)
    _configure(client, channel, transcription_model="gpt-transcribe", **changes).raise_for_status()
    return agent, channel


def _usage(agent: str) -> list[Any]:
    from app.db import get_engine
    from app.models.usage import UsageEvent

    with Session(get_engine()) as session:
        rows = session.scalars(
            select(UsageEvent).where(
                UsageEvent.agent_config_id == uuid.UUID(agent),
                UsageEvent.model_id == "gpt-transcribe",
            )
        ).all()
        session.expunge_all()
        return list(rows)


def _change_message(channel: str, **values: Any) -> None:
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    with Session(get_engine()) as session:
        session.execute(
            update(ChannelMessage)
            .where(
                ChannelMessage.channel_id == uuid.UUID(channel), ChannelMessage.direction == "in"
            )
            .values(**values)
        )
        session.commit()


def test_desligado_por_padrao_responde_como_antes(client: TestClient, fake: FakeCloud) -> None:
    from app.channels.service import ONLY_TEXT

    agent = _agent(client, "áudio desligado")
    channel = _channel(client, "whatsapp", agent, WA)
    assert _wa_post(client, channel, _audio_body("5511700000001")).status_code == 200
    assert _texts(fake) == [ONLY_TEXT]
    assert fake.downloads == [] and fake.transcriptions == [] and _runs(agent) == []
    message = _messages(channel)[0]
    assert (message.status, message.error) == ("ignored", "não é texto")
    assert "audio" not in message.meta


def test_modelo_so_e_oferecido_com_a_chave(
    client: TestClient, fake: FakeCloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = client.get("/api/v1/channels/transcription-models").json()
    assert listed == [{"id": "gpt-transcribe", "usd_per_minute": 0.0045}]
    agent, channel = _listening(client, "oferta")
    assert _configure(client, channel, transcription_model="whisper-1").status_code == 422
    slack = _channel(client, "slack", agent, SLACK)
    assert _configure(client, slack, transcription_model="gpt-transcribe").status_code == 422

    monkeypatch.delenv("OPENAI_API_KEY")
    assert client.get("/api/v1/channels/transcription-models").json() == []
    other = _channel(client, "whatsapp", agent, WA)
    assert _configure(client, other, transcription_model="gpt-transcribe").status_code == 422
    # sem a chave, o canal já ligado ainda pode ser salvo e volta a pedir texto
    assert _configure(client, channel, name="renomeado").status_code == 200
    _wa_post(client, channel, _audio_body("5511700000002"))
    assert _texts(fake)[-1].startswith("Por enquanto") and fake.downloads == []
    # cliente antigo que não manda o campo não desliga
    body = client.get("/api/v1/channels").json()
    saved = next(c for c in body if c["id"] == channel)
    saved.pop("transcription_model")
    client.put(f"/api/v1/channels/{channel}", json={**saved, "credentials": {}}).raise_for_status()
    body = client.get("/api/v1/channels").json()
    assert next(c for c in body if c["id"] == channel)["transcription_model"] == "gpt-transcribe"


def test_modo_demo_nao_manda_audio_para_fora(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.channels import audio

    monkeypatch.setenv("OPENAI_API_KEY", "chave-falsa")
    monkeypatch.setattr(audio, "demo_replay", lambda: True)
    assert audio.available_models() == []


def test_audio_vira_mensagem_comum_com_custo_do_agente_e_da_pessoa(
    client: TestClient, fake: FakeCloud, caplog: pytest.LogCaptureFixture
) -> None:
    from app.spend_scope import person_key

    agent, channel = _listening(client, "áudio ligado")
    body = _audio_body("5511700000003", "wamid.audio-1")
    with caplog.at_level(logging.DEBUG):
        assert _wa_post(client, channel, body).status_code == 200
    assert _texts(fake) == [REPLY]
    assert _runs(agent)[0][1] == "whatsapp:5511700000003"
    message = _messages(channel)[0]
    assert (message.text, message.status) == (SPOKEN, "answered")
    # nem o id da mídia fica: ele daria acesso ao áudio na Meta
    assert message.meta["from_audio"] and "audio" not in message.meta
    # o áudio vai à OpenAI e a mais lugar nenhum
    assert b"voz-secreta" in fake.transcriptions[0] and b"gpt-transcribe" in fake.transcriptions[0]
    assert "voz-secreta" not in caplog.text and SPOKEN not in caplog.text

    (event,) = _usage(agent)
    assert float(event.cost) == pytest.approx(0.0045 / 2)
    assert event.user_id == "whatsapp:5511700000003"
    assert event.person_key == person_key("channel", channel, "whatsapp:5511700000003")
    assert list(event.billing_costs) == ["openai"]
    # cobrado por minuto: não aparece como modelo sem preço por token
    table = client.get("/api/v1/models/price-table").json()
    assert "gpt-transcribe" not in {row["model_id"] for row in table}

    # a Meta repete o webhook: nem baixa nem cobra de novo
    _wa_post(client, channel, body)
    assert len(fake.transcriptions) == 1 and len(_usage(agent)) == 1

    conversation = client.get(f"/api/v1/conversations?channel_id={channel}").json()[0]["id"]
    detail = client.get(f"/api/v1/conversations/{conversation}").json()
    assert [m["from_audio"] for m in detail["messages"]] == [True, False]


def test_sem_duracao_da_openai_vale_a_medida(client: TestClient, fake: FakeCloud) -> None:
    agent, channel = _listening(client, "sem usage")
    fake.usage, fake.audio = None, _ogg(60)
    _wa_post(client, channel, _audio_body("5511700000004"))
    assert float(_usage(agent)[0].cost) == pytest.approx(0.0045)


def test_webhook_responde_sem_baixar_nem_transcrever(
    client: TestClient, fake: FakeCloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service

    async def never_ran(*_args: Any, **_kwargs: Any) -> None:
        """O processamento em segundo plano, que aqui não acontece."""

    _, channel = _listening(client, "webhook rápido")
    monkeypatch.setattr(service, "process", never_ran)
    assert _wa_post(client, channel, _audio_body("5511700000005")).status_code == 200
    assert fake.downloads == [] and fake.transcriptions == []
    assert _messages(channel)[0].status == "received"


@pytest.mark.parametrize(
    "url",
    [
        "https://lookaside.fbsbx.com.exemplo.com/a",
        "https://exemplo.com/lookaside.fbsbx.com",
        "https://falsolookaside.fbsbx.com/a",
        "http://lookaside.fbsbx.com/a",
        "https://lookaside.fbsbx.com:8443/a",
        "https://lookaside.fbsbx.com@exemplo.com/a",
        "https://x:y@lookaside.fbsbx.com/a",
        "",
    ],
)
def test_token_so_vai_para_o_host_da_meta(url: str, fake: FakeCloud) -> None:
    from app.channels import audio

    fake.media_url = url
    with pytest.raises(audio.AudioError, match="fora da Meta"):
        audio.download(WA, "123")
    assert [request.url.host for request in fake.downloads] == ["graph.facebook.com"]


def test_redirecionamento_nao_e_seguido(fake: FakeCloud) -> None:
    from app.channels import audio

    fake.media_status, fake.media_headers = 302, {"Location": "https://exemplo.com/roubo"}
    with pytest.raises(audio.AudioError, match="302"):
        audio.download(WA, "123")
    assert [request.url.host for request in fake.downloads] == [
        "graph.facebook.com",
        "lookaside.fbsbx.com",
    ]
    assert fake.downloads[1].headers["authorization"] == "Bearer token-wa"


def test_teto_de_bytes_no_stream_e_no_tamanho_declarado(fake: FakeCloud) -> None:
    from app.channels import audio

    sent_chunks = 0

    class Endless(httpx.SyncByteStream):
        def __iter__(self) -> Any:
            nonlocal sent_chunks
            while True:
                sent_chunks += 1
                yield b"x" * 65_536

    original = fake.handler

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "lookaside.fbsbx.com":
            return httpx.Response(200, stream=Endless())
        return original(request)

    from app.channels import providers

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            providers, "_http", lambda: httpx.Client(transport=httpx.MockTransport(handler))
        )
        with pytest.raises(audio.AudioError, match="grande demais"):
            audio.download(WA, "123")
    assert sent_chunks == audio.MAX_BYTES // 65_536 + 1

    fake.media = {"file_size": str(audio.MAX_BYTES + 1)}
    fake.downloads.clear()
    with pytest.raises(audio.AudioError, match="grande demais"):
        audio.download(WA, "123")
    assert len(fake.downloads) == 1


def test_entrega_comprimida_e_tipo_trocado_sao_recusados(fake: FakeCloud) -> None:
    from app.channels import audio

    fake.media_headers = {"Content-Encoding": "gzip"}
    with pytest.raises(audio.AudioError):
        audio.download(WA, "123")
    fake.media_headers, fake.media = {}, {"mime_type": "video/mp4"}
    with pytest.raises(audio.AudioError, match="tipo"):
        audio.download(WA, "123")
    with pytest.raises(audio.AudioError, match="id válido"):
        audio.download(WA, "../me")


def test_duracao_e_medida_pelos_pacotes() -> None:
    from app.channels import audio

    assert audio.opus_seconds(_ogg(12)) == pytest.approx(12, abs=0.05)
    # o arquivo que diz ter 1 segundo não engana
    assert audio.opus_seconds(_ogg(90, declared=1)) == pytest.approx(90, abs=0.05)
    # pausa sem pacotes (DTX): vale a posição declarada
    assert audio.opus_seconds(_ogg(5, declared=20)) == pytest.approx(20, abs=0.05)
    with pytest.raises(audio.AudioError, match="longo"):
        audio.check_duration(_ogg(audio.MAX_SECONDS + 1))
    valid = _ogg(2)
    second_stream = _page([b"OpusHead" + b"\0" * 11], 0, flags=2, serial=b"\x02\0\0\0")
    for broken in (b"", b"ID3 mp3", valid[:-3], valid + b"lixo", valid + second_stream):
        with pytest.raises(audio.AudioError):
            audio.opus_seconds(broken)


@pytest.mark.parametrize("failure", ["mime", "transcrição", "silêncio", "longo", "meta"])
def test_falha_pede_texto_sem_prender_a_mensagem(
    failure: str, client: TestClient, fake: FakeCloud
) -> None:
    from app.channels.service import ONLY_TEXT

    agent, channel = _listening(client, f"falha {failure}")
    mime = "audio/mpeg" if failure == "mime" else "audio/ogg; codecs=opus"
    if failure == "transcrição":
        fake.transcription_status = 500
    elif failure == "silêncio":
        fake.spoken = "  "
    elif failure == "longo":
        fake.audio = _ogg(301)
    elif failure == "meta":
        fake.media_status = 404
    _wa_post(client, channel, _audio_body("5511700000006", mime=mime))
    assert _texts(fake) == [ONLY_TEXT]
    assert _messages(channel)[0].status == "ignored" and _runs(agent) == []
    # falha não é repetida: a chamada pode ter sido cobrada
    assert len(fake.transcriptions) == (1 if failure in ("transcrição", "silêncio") else 0)
    # e a pessoa segue atendida
    _wa_post(client, channel, _wa_body("5511700000006", "então escrevo"))
    assert _texts(fake)[-1] == REPLY


def test_cliente_da_openai_nao_tenta_de_novo(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.channels import audio

    monkeypatch.setenv("OPENAI_API_KEY", "chave-falsa")
    assert audio._client().max_retries == 0


@pytest.mark.parametrize("scope", ["agente", "pessoa", "instância"])
def test_orcamento_estourado_nao_transcreve(
    scope: str, client: TestClient, fake: FakeCloud
) -> None:
    from app import budget, instance_budget
    from app.db import get_engine
    from app.models.config import AgentConfig
    from app.models.instance import InstanceBudget
    from app.person_budget import PERSON_BUDGET_MESSAGE

    agent, channel = _listening(client, f"teto {scope}")
    sender = "5511700000007"
    if scope == "pessoa":
        _configure(client, channel, person_monthly_usd=0.01).raise_for_status()
        fake.usage = {"type": "duration", "seconds": 300}
        _wa_post(client, channel, _audio_body(sender))
        assert _usage(agent)
    with Session(get_engine()) as session:
        if scope == "agente":
            config = session.get(AgentConfig, uuid.UUID(agent))
            assert config is not None
            config.budget_monthly_usd, config.budget_hard_stop = 0, True  # type: ignore[assignment]
        elif scope == "instância":
            session.add(
                InstanceBudget(
                    id=instance_budget.BUDGET_ID,
                    monthly_usd=0.000001,
                    hard_stop=True,
                    updated_by="teste",
                )
            )
        session.commit()
    budget.forget(uuid.UUID(agent))
    instance_budget.forget()
    if scope == "instância":
        _seed_spend(agent)
    try:
        # o custo do próprio áudio enche o teto da pessoa
        while scope == "pessoa" and _texts(fake)[-1] == REPLY:
            _wa_post(client, channel, _audio_body(sender))
        before = len(fake.transcriptions)
        _wa_post(client, channel, _audio_body(sender))
        assert len(fake.transcriptions) == before
        message = next(m for m in reversed(_messages(channel)) if m.direction == "in")
        assert (message.status, message.error) == (
            "ignored",
            "áudio não transcrito: orçamento esgotado",
        )
        if scope == "pessoa":
            assert _texts(fake)[-1] == PERSON_BUDGET_MESSAGE
    finally:
        with Session(get_engine()) as session:
            row = session.get(InstanceBudget, instance_budget.BUDGET_ID)
            if row is not None:
                session.delete(row)
                session.commit()
        instance_budget.forget()


def _seed_spend(agent: str) -> None:
    from app.db import get_engine
    from app.repositories.usage import UsageRepository

    with Session(get_engine()) as session:
        UsageRepository(session).record_event(
            agent_config_id=uuid.UUID(agent),
            user_id="x",
            model_id="claude-haiku-4-5",
            input_tokens=1,
            output_tokens=1,
            total_tokens=2,
            cost=1,
        )
        session.commit()


def test_acima_do_limite_nao_transcreve(client: TestClient, fake: FakeCloud) -> None:
    from app.channels import providers, service

    _, channel = _listening(client, "limite de áudio")
    inbound = providers.whatsapp_messages(json.loads(_audio_body("5511700000008")))
    asyncio.run(service.handle(uuid.UUID(channel), inbound, NothingAllowed()))
    message = _messages(channel)[0]
    assert fake.downloads == [] and message.status == "ignored" and "audio" not in message.meta


def test_texto_atras_de_audio_acima_do_limite_e_respondido(
    client: TestClient, fake: FakeCloud
) -> None:
    from app.channels import providers, service

    _, channel = _listening(client, "limite com fila")

    class TextArrivesMeanwhile(NothingAllowed):
        def check(self, key: str, limit: int, window: int = 60) -> None:
            _wa_post(client, channel, _wa_body("5511700000020", "e por escrito?"))
            assert _texts(fake) == []
            super().check(key, limit, window)

    inbound = providers.whatsapp_messages(json.loads(_audio_body("5511700000020")))
    asyncio.run(service.handle(uuid.UUID(channel), inbound, TextArrivesMeanwhile()))
    assert _texts(fake) == [REPLY]


def test_sair_falado_apaga_e_atendente_falado_passa(client: TestClient, fake: FakeCloud) -> None:
    from app.channels.service import EXIT_MESSAGE

    agent, channel = _listening(client, "pedido falado")
    fake.spoken = "Sair."
    _wa_post(client, channel, _audio_body("5511700000009"))
    assert _texts(fake) == [EXIT_MESSAGE] and _messages(channel) == []
    assert _usage(agent)[0].user_id != "whatsapp:5511700000009"

    fake.spoken = "Quero falar com um atendente"
    _wa_post(client, channel, _audio_body("5511700000010"))
    (conversation,) = client.get(f"/api/v1/conversations?channel_id={channel}").json()
    assert conversation["status"] == "human" and _runs(agent) == []
    # com a pessoa atendendo, o áudio chega a ela em texto e o agente não responde
    fake.spoken = "Meu número é 42"
    _wa_post(client, channel, _audio_body("5511700000010"))
    message = _messages(channel)[-1]
    assert (message.text, message.status) == ("Meu número é 42", "attendant")
    assert _runs(agent) == []


def test_aviso_ganha_a_frase_e_quem_ja_foi_avisado_tambem_sabe(
    client: TestClient, fake: FakeCloud
) -> None:
    from app.channels.service import AUDIO_NOTICE

    agent = _agent(client, "aviso de áudio")
    channel = _channel(client, "whatsapp", agent, WA)
    _configure(client, channel, welcome_message="Sou um robô.").raise_for_status()
    _wa_post(client, channel, _wa_body("5511700000012", "oi"))
    assert _texts(fake) == ["Sou um robô.", REPLY]

    _configure(client, channel, transcription_model="gpt-transcribe").raise_for_status()
    fake.sent.clear()
    # a frase chega antes de a voz sair da instância, e uma vez só
    fake.on_transcribe = lambda: order.append(list(_texts(fake)))
    order: list[list[str]] = []
    _wa_post(client, channel, _audio_body("5511700000012"))
    _wa_post(client, channel, _audio_body("5511700000012"))
    assert order[0] == [AUDIO_NOTICE]
    assert _texts(fake) == [AUDIO_NOTICE, REPLY, REPLY]

    fake.sent.clear()
    _wa_post(client, channel, _wa_body("5511700000013", "oi"))
    assert _texts(fake) == [f"Sou um robô.\n\n{AUDIO_NOTICE}", REPLY]


def test_sem_o_aviso_a_voz_nao_sai(client: TestClient, fake: FakeCloud) -> None:
    from app.channels.service import AUDIO_NOTICE

    _, channel = _listening(client, "aviso recusado", welcome_message="Sou um robô.")
    fake.fail_status = 400
    _wa_post(client, channel, _audio_body("5511700000014"))
    assert fake.transcriptions == [] and _messages(channel)[0].status == "ignored"
    fake.fail_status = None
    fake.sent.clear()
    _wa_post(client, channel, _audio_body("5511700000014"))
    assert AUDIO_NOTICE in _texts(fake)[0] and len(fake.transcriptions) == 1


def test_texto_depois_do_audio_espera_a_transcricao(client: TestClient, fake: FakeCloud) -> None:
    from app.channels import service

    agent, channel = _listening(client, "ordem")
    fake.on_transcribe = lambda: _wa_post(
        client, channel, _wa_body("5511700000015", "e me diz o prazo")
    )
    _wa_post(client, channel, _audio_body("5511700000015"))
    # um turno só, na ordem em que a pessoa falou
    assert len(_runs(agent)) == 1 and _texts(fake) == [REPLY]
    received = [m for m in _messages(channel) if m.direction == "in"]
    assert [(m.text, m.status) for m in received] == [
        (SPOKEN, service.ANSWERED),
        ("e me diz o prazo", service.ANSWERED),
    ]


def test_queda_antes_e_depois_de_chamar_a_openai(
    client: TestClient, fake: FakeCloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import service

    agent, channel = _listening(client, "queda")

    async def never_ran(*_args: Any, **_kwargs: Any) -> None:
        """Como se o processo caísse logo depois do 200."""

    with monkeypatch.context() as patch:
        patch.setattr(service, "process", never_ran)
        _wa_post(client, channel, _audio_body("5511700000016"))
    old = datetime.now(UTC) - timedelta(minutes=5)
    _change_message(channel, created_at=old)
    asyncio.run(service.retry_stuck())
    assert len(fake.transcriptions) == 1 and _texts(fake) == [REPLY]

    # caiu com a chamada em andamento: não paga a segunda, e a pessoa recebe resposta
    _, channel = _listening(client, "queda paga")
    with monkeypatch.context() as patch:
        patch.setattr(service, "process", never_ran)
        _wa_post(client, channel, _audio_body("5511700000017"))
    meta = _messages(channel)[0].meta
    _change_message(
        channel,
        created_at=old,
        status=service.TRANSCRIBING,
        meta={**meta, "transcription_started": True, "processing_since": old.timestamp()},
    )
    fake.sent.clear()
    asyncio.run(service.retry_stuck())
    assert len(fake.transcriptions) == 1 and _texts(fake) == [service.ONLY_TEXT]
    assert _messages(channel)[0].status == "ignored"
    asyncio.run(service.retry_stuck())
    assert _texts(fake) == [service.ONLY_TEXT]


def test_exclusao_pedida_durante_o_download_impede_a_transcricao(
    client: TestClient, fake: FakeCloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.channels import audio
    from app.data_subjects import new_erase_request
    from app.db import get_engine

    agent, channel = _listening(client, "exclusão")
    original = audio.download

    def download_while_erasing(*args: Any) -> bytes:
        with Session(get_engine()) as session:
            new_erase_request(session, "whatsapp:5511700000018", "teste", "panel")
        return original(*args)

    monkeypatch.setattr(audio, "download", download_while_erasing)
    _wa_post(client, channel, _audio_body("5511700000018"))
    assert fake.transcriptions == [] and _texts(fake) == [] and _usage(agent) == []
    assert _messages(channel)[0].status == "cancelled"


def test_slack_nao_transcreve(client: TestClient, fake: FakeCloud) -> None:
    channel = _channel(client, "slack", _agent(client, "slack sem áudio"), SLACK)
    event = {"type": "message", "channel_type": "im", "user": "U1", "channel": "D1", "ts": "1.1"}
    _slack_post(client, channel, {"type": "event_callback", "event_id": "E1", "event": event})
    assert fake.downloads == [] and fake.transcriptions == []


def test_titular_leva_o_texto_do_audio(client: TestClient, fake: FakeCloud) -> None:
    from app.data_subjects import build_export, erase, inventory

    _, channel = _listening(client, "titular do áudio")
    _wa_post(client, channel, _audio_body("5511700000019"))
    subject = "whatsapp:5511700000019"
    exported = build_export(subject)["channel_conversations"]
    assert exported[0]["messages"][0]["text"] == SPOKEN
    erase(subject)
    assert inventory(subject)["channel_messages"] == 0 and _messages(channel) == []


def test_canal_desligado_durante_a_espera_nao_transcreve(
    client: TestClient, fake: FakeCloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    from collections.abc import AsyncIterator
    from contextlib import asynccontextmanager

    from app.channels import service
    from tests.test_channels import _turn_off

    agent, channel = _listening(client, "áudio com canal desligado")

    @asynccontextmanager
    async def turned_off_while_waiting(_channel_id: uuid.UUID) -> AsyncIterator[None]:
        await asyncio.to_thread(_turn_off, channel)
        yield

    monkeypatch.setattr(service, "slot", turned_off_while_waiting)
    _wa_post(client, channel, _audio_body("5511700000063"))
    assert fake.downloads == [] and fake.transcriptions == [] and _texts(fake) == []
    assert _usage(agent) == []
    [message] = _messages(channel)
    assert message.status == "cancelled" and "audio" not in (message.meta or {})
