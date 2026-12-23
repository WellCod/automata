"""Dia de conversa de canal e passagem para atendente, base dos resultados (ADR-0054)."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.test_channels import WA, FakeProviders, _agent, _channel, _wa_body, _wa_post
from tests.test_channels import client as client
from tests.test_channels import db_url as db_url
from tests.test_channels import fake as fake


def test_dia_de_conversa_registra_a_passagem_para_atendente(
    client: TestClient, fake: FakeProviders
) -> None:
    from app.db import get_engine
    from app.models.channel_activity import ChannelActivity

    agent = _agent(client, "atividade do canal")
    channel = _channel(client, "whatsapp", agent, WA)

    def days() -> list[bool]:
        with Session(get_engine()) as session:
            rows = session.scalars(
                select(ChannelActivity).where(ChannelActivity.channel_id == uuid.UUID(channel))
            )
            return sorted(row.handed_off for row in rows)

    _wa_post(client, channel, _wa_body("5511911110000", "Quando chega?"))
    _wa_post(client, channel, _wa_body("5511911110000", "E o frete?"))
    assert days() == [False]
    _wa_post(client, channel, _wa_body("5511922220000", "Oi"))
    _wa_post(client, channel, _wa_body("5511922220000", "quero um atendente"))
    assert days() == [False, True]
    # a mensagem seguinte, já com o atendente ou devolvida ao agente, não apaga a passagem
    _wa_post(client, channel, _wa_body("5511922220000", "obrigada"))
    assert days() == [False, True]
