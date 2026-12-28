"""WhatsApp sem o telefone no webhook (ADR-0070): quem tem nome de usuário chega só com o id
que a Meta dá à pessoa em cada empresa (BSUID)."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from tests.test_channels import (
    REPLY,
    WA,
    FakeProviders,
    _agent,
    _channel,
    _runs,
    _wa_post,
    client,
    db_url,
    fake,
)

__all__ = ["client", "db_url", "fake"]


def _body(
    text: str | None = "Oi",
    *,
    phone: str | None = None,
    bsuid: str | None = None,
    **extra: Any,
) -> bytes:
    """Mensagem como a Meta manda: `from` só quando o telefone pode ser mostrado."""
    message: dict[str, Any] = {"id": f"wamid.{uuid.uuid4().hex}", "type": "text", **extra}
    if text is not None:
        message["text"] = {"body": text}
    if phone:
        message["from"] = phone
    if bsuid:
        message["from_user_id"] = bsuid
    return json.dumps({"entry": [{"changes": [{"value": {"messages": [message]}}]}]}).encode()


def _new_bsuid() -> str:
    return f"BR.{uuid.uuid4().int}"


def _whatsapp(client: TestClient, name: str) -> tuple[str, str]:
    agent = _agent(client, name)
    return agent, _channel(client, "whatsapp", agent, WA)


def _conversations(client: TestClient, channel: str) -> list[dict[str, Any]]:
    listed = client.get("/api/v1/conversations", params={"channel_id": channel})
    listed.raise_for_status()
    return list(listed.json())


def _count(model: Any, *where: Any) -> int:
    from app.db import get_engine

    with Session(get_engine()) as session:
        return int(session.scalar(select(func.count()).select_from(model).where(*where)) or 0)


def test_mensagem_sem_telefone_e_respondida_pelo_id(
    client: TestClient, fake: FakeProviders
) -> None:
    agent, channel = _whatsapp(client, "sem telefone")
    bsuid = _new_bsuid()

    assert _wa_post(client, channel, _body(bsuid=bsuid)).status_code == 200

    _, sent = fake.sent[-1]
    assert sent["recipient"] == bsuid
    assert "to" not in sent
    assert sent["text"]["body"] == REPLY
    assert [user for _, user in _runs(agent)] == [f"whatsapp:{bsuid}"]


def test_com_telefone_a_resposta_segue_pelo_numero(client: TestClient, fake: FakeProviders) -> None:
    agent, channel = _whatsapp(client, "com telefone")
    phone = "5511600000001"

    _wa_post(client, channel, _body(phone=phone, bsuid=_new_bsuid()))

    _, sent = fake.sent[-1]
    assert sent["to"] == phone
    assert "recipient" not in sent
    assert [user for _, user in _runs(agent)] == [f"whatsapp:{phone}"]


def test_conversa_continua_quando_o_telefone_some(client: TestClient, fake: FakeProviders) -> None:
    agent, channel = _whatsapp(client, "telefone some")
    phone, bsuid = "5511600000002", _new_bsuid()

    _wa_post(client, channel, _body(phone=phone, bsuid=bsuid))
    _wa_post(client, channel, _body("E o frete?", bsuid=bsuid))

    assert len(_conversations(client, channel)) == 1
    runs = _runs(agent)
    assert len(runs) == 2
    # mesma sessão e mesmo dono da memória
    assert len(set(runs)) == 1
    assert fake.sent[-1][1]["recipient"] == bsuid


def test_conversa_continua_quando_o_telefone_aparece(
    client: TestClient, fake: FakeProviders
) -> None:
    agent, channel = _whatsapp(client, "telefone aparece")
    phone, bsuid = "5511600000003", _new_bsuid()

    _wa_post(client, channel, _body(bsuid=bsuid))
    _wa_post(client, channel, _body("Meu número", phone=phone, bsuid=bsuid))

    assert len(_conversations(client, channel)) == 1
    assert {user for _, user in _runs(agent)} == {f"whatsapp:{bsuid}"}
    assert fake.sent[-1][1]["to"] == phone


def test_pessoas_sem_telefone_nao_se_misturam(client: TestClient) -> None:
    agent, channel = _whatsapp(client, "duas pessoas")

    _wa_post(client, channel, _body(bsuid=_new_bsuid()))
    _wa_post(client, channel, _body(bsuid=_new_bsuid()))

    assert len(_conversations(client, channel)) == 2
    assert len({session for session, _ in _runs(agent)}) == 2


@pytest.mark.parametrize("sender", ["nada", "BR.1 or 1=1", "5511600000004"])
def test_remetente_que_nao_da_para_ler_fica_no_log(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, sender: str
) -> None:
    from app.channels import providers

    logged: list[tuple[Any, ...]] = []
    # o Alembic roda neste processo e desliga os loggers do app: o caplog não veria
    monkeypatch.setattr(providers.logger, "warning", lambda *args: logged.append(args))
    _, channel = _whatsapp(client, f"ilegível {sender}")

    assert _wa_post(client, channel, _body(bsuid=sender)).status_code == 200

    assert _conversations(client, channel) == []
    assert len(logged) == 1
    assert "sem remetente" in logged[0][0]
    assert sender not in str(logged)


def test_aviso_de_troca_de_numero_nao_e_mensagem(client: TestClient, fake: FakeProviders) -> None:
    agent, channel = _whatsapp(client, "troca de número")
    changed = _body(
        None,
        phone="5511600000005",
        bsuid=_new_bsuid(),
        type="system",
        system={"type": "user_changed_number", "body": "mudou de número"},
    )

    assert _wa_post(client, channel, changed).status_code == 200

    # antes a pessoa recebia o pedido para escrever em texto
    assert fake.sent == []
    assert _runs(agent) == []


def test_reacao_sem_telefone_avalia_a_resposta(client: TestClient, fake: FakeProviders) -> None:
    from app.models.channel import ChannelMessage
    from app.models.feedback import RunFeedback

    _, channel = _whatsapp(client, "reação sem telefone")
    phone, bsuid = "5511600000006", _new_bsuid()
    _wa_post(client, channel, _body(phone=phone, bsuid=bsuid))
    from app.db import get_engine

    with Session(get_engine()) as session:
        answer = session.scalars(
            select(ChannelMessage).where(
                ChannelMessage.channel_id == uuid.UUID(channel), ChannelMessage.author == "agent"
            )
        ).one()
        external_id, run_id = str(answer.external_id).removeprefix("out:"), answer.run_id

    reaction = {"message_id": external_id, "emoji": "👍"}
    _wa_post(client, channel, _body(None, bsuid=bsuid, type="reaction", reaction=reaction))

    with Session(get_engine()) as session:
        rating = session.scalars(select(RunFeedback).where(RunFeedback.run_id == run_id)).one()
        assert (rating.rated_by, rating.rating) == (f"whatsapp:{phone}", "good")


def test_atendente_responde_a_quem_nao_mostra_o_telefone(
    client: TestClient, fake: FakeProviders
) -> None:
    _, channel = _whatsapp(client, "atendente sem telefone")
    bsuid = _new_bsuid()
    _wa_post(client, channel, _body("quero um atendente", bsuid=bsuid))
    conversation = _conversations(client, channel)[0]["id"]
    client.post(f"/api/v1/conversations/{conversation}/take").raise_for_status()

    client.post(
        f"/api/v1/conversations/{conversation}/reply", json={"text": "Sou a Ana."}
    ).raise_for_status()

    assert fake.sent[-1][1]["recipient"] == bsuid


def test_sair_sem_telefone_apaga_as_duas_identidades(client: TestClient) -> None:
    from app.models.channel import ChannelConversation, WhatsAppIdentity
    from app.models.run import AgentRun

    _, channel = _whatsapp(client, "sair sem telefone")
    phone, bsuid = "5511600000007", _new_bsuid()
    _wa_post(client, channel, _body(phone=phone, bsuid=bsuid))

    _wa_post(client, channel, _body("SAIR", bsuid=bsuid))

    both = (f"whatsapp:{phone}", f"whatsapp:{bsuid}")
    assert _count(ChannelConversation, ChannelConversation.user_id.in_(both)) == 0
    assert _count(AgentRun, AgentRun.user_id.in_(both)) == 0
    assert _count(WhatsAppIdentity, WhatsAppIdentity.bsuid == bsuid) == 0


def test_titular_pedido_pelo_telefone_alcanca_a_conversa_sem_ele(client: TestClient) -> None:
    from app.models.channel import ChannelConversation

    _, channel = _whatsapp(client, "titular pelo telefone")
    phone, bsuid = "5511600000008", _new_bsuid()
    # começou sem telefone: a conversa é do id, e o telefone só apareceu depois
    _wa_post(client, channel, _body(bsuid=bsuid))
    _wa_post(client, channel, _body(phone=phone, bsuid=bsuid))
    subject = f"whatsapp:{phone}"

    found = client.post("/api/v1/data-subjects/inventory", json={"user_ids": [subject]}).json()
    assert {item["user_id"] for item in found["subjects"]} == {subject, f"whatsapp:{bsuid}"}
    assert found["counts"]["channel_messages"] > 0

    erased = client.post(
        "/api/v1/data-subject-requests",
        json={"kind": "erase", "user_ids": [subject], "confirm": [subject]},
    )
    assert erased.status_code == 202, erased.text
    assert len(erased.json()["subjects"]) == 2
    assert _count(ChannelConversation, ChannelConversation.user_id == f"whatsapp:{bsuid}") == 0


def test_exportacao_traz_a_ligacao_entre_as_identidades(client: TestClient) -> None:
    from app.data_subjects import build_export

    _, channel = _whatsapp(client, "exportação")
    phone, bsuid = "5511600000009", _new_bsuid()
    _wa_post(client, channel, _body(phone=phone, bsuid=bsuid))

    exported = build_export(f"whatsapp:{phone}")["whatsapp_identities"]

    assert [(row["phone"], row["bsuid"]) for row in exported] == [(phone, bsuid)]


def test_titular_aceita_o_id_do_whatsapp() -> None:
    from app.data_subject_ids import InvalidSubjectIds, clean_subject_ids

    assert clean_subject_ids(["whatsapp:US.13491208655302741918"])
    assert clean_subject_ids(["whatsapp:US.ENT.11815799212886844830"])
    for wrong in ("whatsapp:US.", "whatsapp:US.1 2", "whatsapp:maria"):
        with pytest.raises(InvalidSubjectIds):
            clean_subject_ids([wrong])


def test_id_do_whatsapp_some_do_log() -> None:
    from app.privacy import redact_text

    assert "13491208655302741918" not in redact_text(
        "falha em whatsapp:US.13491208655302741918", personal=True
    )


def test_retencao_apaga_a_identidade_sem_conversa(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.channel import ChannelConversation, ChannelMessage, WhatsAppIdentity
    from app.retention import purge

    _, channel = _whatsapp(client, "retenção")
    old, recent = _new_bsuid(), _new_bsuid()
    _wa_post(client, channel, _body(bsuid=old))
    _wa_post(client, channel, _body(bsuid=recent))
    long_ago = datetime.now(UTC) - timedelta(days=400)
    with Session(get_engine()) as session:
        conversation_id = session.scalar(
            select(ChannelConversation.id).where(ChannelConversation.external_id == old)
        )
        session.execute(
            update(ChannelMessage)
            .where(ChannelMessage.conversation_id == conversation_id)
            .values(created_at=long_ago)
        )
        session.execute(
            update(ChannelConversation)
            .where(ChannelConversation.id == conversation_id)
            .values(last_message_at=long_ago)
        )
        session.execute(
            update(WhatsAppIdentity)
            .where(WhatsAppIdentity.bsuid == old)
            .values(last_seen_at=long_ago)
        )
        session.commit()

    purge(datetime.now(UTC), 90)

    assert _count(WhatsAppIdentity, WhatsAppIdentity.bsuid == old) == 0
    assert _count(WhatsAppIdentity, WhatsAppIdentity.bsuid == recent) == 1
