"""Reação no WhatsApp e no Slack como avaliação da resposta (ADR-0054)."""

import json
import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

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
    fake,
)

__all__ = ["client", "db_url", "fake"]
ANA = "5511999990000"


def _whatsapp_reaction(
    sender: str, target: str, emoji: str | None, at: int = 1_800_000_000
) -> bytes:
    """Formato da Cloud API: sem o campo `emoji` quando a pessoa retira a reação."""
    reaction = {"message_id": target, **({"emoji": emoji} if emoji else {})}
    message = {
        "from": sender,
        "id": f"wamid.{uuid.uuid4().hex}",
        "timestamp": str(at),
        "type": "reaction",
        "reaction": reaction,
    }
    return json.dumps({"entry": [{"changes": [{"value": {"messages": [message]}}]}]}).encode()


def _slack_reaction(
    kind: str, user: str, name: str, channel: str, ts: str, at: str = "1800000000.000100"
) -> dict[str, Any]:
    return {
        "type": "event_callback",
        "event_id": f"Ev{uuid.uuid4().hex}",
        "event": {
            "type": kind,
            "user": user,
            "reaction": name,
            "item": {"type": "message", "channel": channel, "ts": ts},
            "event_ts": at,
        },
    }


def _reply(channel: str) -> tuple[str, str]:
    """Id da última resposta do agente no provedor e o run dela."""
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    with Session(get_engine()) as session:
        message = session.scalars(
            select(ChannelMessage)
            .where(
                ChannelMessage.channel_id == uuid.UUID(channel), ChannelMessage.author == "agent"
            )
            .order_by(ChannelMessage.created_at.desc())
        ).first()
        assert message is not None and message.external_id and message.run_id
        return message.external_id.removeprefix("out:"), message.run_id


def _ratings(run: str) -> list[tuple[str | None, str | None, bool]]:
    from app.db import get_engine
    from app.models.feedback import RunFeedback

    with Session(get_engine()) as session:
        rows = session.scalars(
            select(RunFeedback).where(RunFeedback.run_id == run, RunFeedback.rating.is_not(None))
        ).all()
        return [(row.rated_by, row.rating, row.own) for row in rows]


def _messages(channel: str) -> int:
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    with Session(get_engine()) as session:
        return int(
            session.scalar(
                select(func.count(ChannelMessage.id)).where(
                    ChannelMessage.channel_id == uuid.UUID(channel)
                )
            )
            or 0
        )


def test_reacao_do_whatsapp_avalia_sem_virar_mensagem(
    client: TestClient, fake: FakeProviders
) -> None:
    agent = _agent(client, "reação whatsapp")
    channel = _channel(client, "whatsapp", agent, WA)
    _wa_post(client, channel, _wa_body(ANA, "Quando chega?"))
    reply, run = _reply(channel)
    sent, messages = len(fake.sent), _messages(channel)

    good = _whatsapp_reaction(ANA, reply, "👍🏽", at=1_800_000_000)
    # o provedor reenvia o mesmo evento
    for _ in range(2):
        assert _wa_post(client, channel, good).status_code == 200
    assert _ratings(run) == [(f"whatsapp:{ANA}", "good", True)]

    _wa_post(client, channel, _whatsapp_reaction(ANA, reply, "👎", at=1_800_000_010))
    assert _ratings(run) == [(f"whatsapp:{ANA}", "bad", True)]
    # evento atrasado não desfaz o mais novo
    _wa_post(client, channel, good)
    assert _ratings(run) == [(f"whatsapp:{ANA}", "bad", True)]

    # reação retirada desfaz, e o reenvio da antiga não a traz de volta
    _wa_post(client, channel, _whatsapp_reaction(ANA, reply, None, at=1_800_000_020))
    assert _ratings(run) == []
    _wa_post(client, channel, good)
    assert _ratings(run) == []

    # nenhuma reação virou mensagem, resposta ou run
    assert (len(fake.sent), _messages(channel), len(_runs(agent))) == (sent, messages, 1)


def test_emoji_sem_sentido_de_nota_substitui_a_reacao(
    client: TestClient, fake: FakeProviders
) -> None:
    channel = _channel(client, "whatsapp", _agent(client, "outro emoji"), WA)
    _wa_post(client, channel, _wa_body(ANA, "Oi"))
    reply, run = _reply(channel)
    _wa_post(client, channel, _whatsapp_reaction(ANA, reply, "👍", at=1_800_000_000))
    _wa_post(client, channel, _whatsapp_reaction(ANA, reply, "😂", at=1_800_000_005))
    assert _ratings(run) == []


def test_reacao_de_outro_numero_ou_em_outra_mensagem_e_ignorada(
    client: TestClient, fake: FakeProviders
) -> None:
    agent = _agent(client, "reação alheia")
    channel = _channel(client, "whatsapp", agent, WA)
    other_channel = _channel(client, "whatsapp", agent, WA)
    _wa_post(client, channel, _wa_body(ANA, "Oi"))
    reply, run = _reply(channel)
    _wa_post(client, channel, _whatsapp_reaction("5511888880000", reply, "👍"))
    _wa_post(client, channel, _whatsapp_reaction(ANA, "wamid.outra", "👍"))
    _wa_post(client, other_channel, _whatsapp_reaction(ANA, reply, "👍"))
    assert _ratings(run) == []


def test_reacao_do_slack_so_de_quem_perguntou(client: TestClient, fake: FakeProviders) -> None:
    agent = _agent(client, "reação slack")
    channel = _channel(client, "slack", agent, SLACK)
    mention = {
        "type": "event_callback",
        "event_id": "EvPergunta",
        "event": {
            "type": "app_mention",
            "user": "UANA",
            "channel": "C1",
            "ts": "1700000000.000900",
            "text": "<@UBOT> quando chega?",
        },
    }
    _slack_post(client, channel, mention)
    reply, run = _reply(channel)
    sent = len(fake.sent)

    def react(*args: Any, **kwargs: Any) -> None:
        assert _slack_post(client, channel, _slack_reaction(*args, **kwargs)).status_code == 200

    react("reaction_added", "UBIA", "thumbsup", "C1", reply)
    react("reaction_added", "UANA", "thumbsup", "C2", reply)
    react("reaction_added", "UANA", "eyes", "C1", reply)
    assert _ratings(run) == []

    react("reaction_added", "UANA", "+1::skin-tone-4", "C1", reply, at="1800000000.000100")
    assert _ratings(run) == [("slack:UANA", "good", True)]
    react("reaction_added", "UANA", "thumbsdown", "C1", reply, at="1800000001.000100")
    assert _ratings(run) == [("slack:UANA", "bad", True)]
    # no Slack as reações convivem: tirar a antiga não apaga a nota que vale
    react("reaction_removed", "UANA", "+1", "C1", reply, at="1800000002.000100")
    assert _ratings(run) == [("slack:UANA", "bad", True)]
    react("reaction_removed", "UANA", "thumbsdown", "C1", reply, at="1800000003.000100")
    assert _ratings(run) == []
    assert len(fake.sent) == sent and len(_runs(agent)) == 1


def test_reacao_nao_mexe_na_nota_dada_por_outro_caminho(
    client: TestClient, fake: FakeProviders
) -> None:
    channel = _channel(client, "whatsapp", _agent(client, "duas origens"), WA)
    _wa_post(client, channel, _wa_body(ANA, "Oi"))
    reply, run = _reply(channel)
    client.post(f"/api/v1/runs/{run}/feedback", json={"rating": "bad"}).raise_for_status()
    _wa_post(client, channel, _whatsapp_reaction(ANA, reply, "👍"))
    assert {(who, note) for who, note, _ in _ratings(run)} == {
        ("panel", "bad"),
        (f"whatsapp:{ANA}", "good"),
    }
