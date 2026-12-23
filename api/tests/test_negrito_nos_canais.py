"""Negrito do modelo (`**texto**`) no formato do WhatsApp e do Slack (`*texto*`)."""

import json
from typing import Any

import httpx
import pytest

from app.channels import providers

WHATSAPP = {"access_token": "t", "phone_number_id": "1"}
SLACK = {"bot_token": "t"}


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Corpos que chegariam ao provedor."""
    bodies: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "ts": "1", "messages": [{"id": "w1"}]})

    transport = httpx.MockTransport(answer)
    monkeypatch.setattr(providers, "_http", lambda: httpx.Client(transport=transport))
    return bodies


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Fonte: **Troca e devolução**, da base.", "Fonte: *Troca e devolução*, da base."),
        ("**Prazo:** 30 dias\n**Frete:** grátis", "*Prazo:* 30 dias\n*Frete:* grátis"),
        ("***Atenção***", "*Atenção*"),
        # o que não é negrito sai como veio
        ("já em *negrito* e 2 ** 3 ** 4", "já em *negrito* e 2 ** 3 ** 4"),
        ("**abre e\nnão fecha** na linha", "**abre e\nnão fecha** na linha"),
        ("****", "****"),
    ],
)
def test_negrito_sai_no_formato_do_canal(
    sent: list[dict[str, Any]], answer: str, expected: str
) -> None:
    providers.send("whatsapp", WHATSAPP, {"to": "5511999990000"}, answer)
    providers.send("slack", SLACK, {"channel": "D1"}, answer)
    assert [sent[0]["text"]["body"], sent[1]["text"]] == [expected, expected]


def test_corte_conta_o_texto_convertido(sent: list[dict[str, Any]]) -> None:
    """Cortar antes de converter deixaria um negrito aberto no limite do provedor."""
    answer = "a" * (providers.WHATSAPP_MAX_TEXT - 4) + " **fim**"
    providers.send("whatsapp", WHATSAPP, {"to": "5511999990000"}, answer)
    assert sent[0]["text"]["body"].endswith(" *fi")
    assert len(sent[0]["text"]["body"]) == providers.WHATSAPP_MAX_TEXT
