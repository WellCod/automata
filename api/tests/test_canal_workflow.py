"""Workflow num canal (ADR-0057): resposta direta e a que depende de revisão humana."""

# as fixtures importadas do teste vizinho têm o nome dos parâmetros
# ruff: noqa: F811

import asyncio
import json
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.test_channels import (  # noqa: F401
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


def _workflow(
    client: TestClient,
    name: str,
    review: dict[str, Any] | None = None,
    agent: str | None = None,
) -> str:
    agent = agent or _agent(client, f"agente de {name}")
    body = {"name": name, "description": f"Use para {name}"}
    created = client.post("/api/v1/configs", json={**body, "kind": "workflow"}).json()
    step = {"type": "step", "name": "Resposta", "agent_id": agent, "review": review}
    client.put(
        f"/api/v1/configs/{created['id']}/draft",
        json={**body, "payload": {"workflow": {"steps": [step]}}},
    ).raise_for_status()
    client.post(f"/api/v1/configs/{created['id']}/publish").raise_for_status()
    return str(created["id"])


def _messages(channel: str) -> list[Any]:
    from app.db import get_engine
    from app.models.channel import ChannelMessage

    with Session(get_engine(), expire_on_commit=False) as session:
        return list(
            session.scalars(
                select(ChannelMessage)
                .where(ChannelMessage.channel_id == UUID(channel))
                .order_by(ChannelMessage.created_at)
            )
        )


def _inbound(channel: str) -> list[Any]:
    return [message for message in _messages(channel) if message.direction == "in"]


def _texts(fake: FakeProviders) -> list[str]:
    return [str((body.get("text") or {}).get("body", "")) for _, body in fake.sent]


def _deliver(now: datetime | None = None) -> int:
    """Rodada do poller, como em qualquer réplica."""
    from app.channels import reviews

    return asyncio.run(reviews.deliver_all(now))


def _decide(
    client: TestClient,
    workflow: str,
    message: Any,
    stream: bool = False,
    **decision: Any,
) -> None:
    path = f"/workflows/{workflow}/runs/{message.id}"
    session_id = str(message.conversation_id)
    run = client.get(path, params={"session_id": session_id}).json()
    requirements = run["step_requirements"]
    requirements[-1].update(decision)
    response = client.post(
        f"{path}/continue",
        data={
            "step_requirements": json.dumps(requirements),
            "session_id": session_id,
            "stream": str(stream).lower(),
        },
    )
    assert response.status_code == 200, response.text


@pytest.fixture
def elsewhere(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    """A decisão chega a outra réplica: esta só tem o poller para descobrir."""
    from app.channels import reviews

    monkeypatch.setattr(reviews, "deliver_soon", lambda run_id: None)
    yield


REVIEW = {"when": "after", "on_reject": "cancel", "timeout_hours": 1}


def _ask(client: TestClient, workflow: str) -> tuple[str, Any]:
    """Mensagem de WhatsApp que deixa o workflow parado na revisão."""
    from app.channels.service import IN_REVIEW

    channel = _channel(client, "whatsapp", workflow, WA)
    _wa_post(client, channel, _wa_body(f"55{uuid4().int % 10**11:011d}", "Posso trocar?"))
    [message] = _inbound(channel)
    assert message.status == IN_REVIEW
    return channel, message


def test_workflow_responde_pelo_canal(
    client: TestClient,
    fake: FakeProviders,
) -> None:
    from app.db import get_engine
    from app.models.run import AgentRun

    workflow = _workflow(client, "atendimento no canal")
    channel = _channel(client, "whatsapp", workflow, WA)
    _wa_post(client, channel, _wa_body("5511900000001", "Meu pedido saiu?"))
    assert _texts(fake) == [REPLY]
    [message] = _inbound(channel)
    assert message.status == "answered"
    with Session(get_engine()) as session:
        runs = session.scalars(
            select(AgentRun).where(AgentRun.session_id == str(message.conversation_id))
        ).all()
        # o do workflow e o da etapa, os dois da pessoa que escreveu
        assert len(runs) == 2
        assert {run.user_id for run in runs} == {"whatsapp:5511900000001"}


def test_erro_numa_etapa_vira_o_aviso_de_falha(
    client: TestClient,
    fake: FakeProviders,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.agents.factory as factory
    from app.channels.service import FAILED
    from tests.test_workflows import FailingModel

    workflow = _workflow(client, "fluxo que falha")
    channel = _channel(client, "whatsapp", workflow, WA)
    monkeypatch.setattr(
        factory, "resolve_model", lambda *a, **k: FailingModel(id="claude-haiku-4-5")
    )
    _wa_post(client, channel, _wa_body("5511900000002", "Oi"))
    assert _texts(fake) == [FAILED]
    assert _inbound(channel)[0].status == "failed"


def test_pausa_avisa_e_a_aprovacao_responde_uma_vez(
    client: TestClient,
    fake: FakeProviders,
) -> None:
    from app.channels.service import REVIEW_MESSAGE

    workflow = _workflow(client, "fluxo conferido", REVIEW)
    channel, message = _ask(client, workflow)
    assert _texts(fake) == [REVIEW_MESSAGE]
    # sem decisão, nenhuma rodada responde
    assert _deliver() == 0

    _decide(client, workflow, message, confirmed=True)
    _wait_status(channel, "answered")
    assert _deliver() == 0
    assert _texts(fake) == [REVIEW_MESSAGE, REPLY]


def _wait_status(channel: str, status: str) -> None:
    import time

    for _ in range(100):
        if _inbound(channel)[0].status == status:
            return
        time.sleep(0.05)
    raise AssertionError(f"mensagem não chegou a {status}: {_inbound(channel)[0].status}")


def test_aprovacao_em_stream_tambem_entrega(
    client: TestClient,
    fake: FakeProviders,
) -> None:
    workflow = _workflow(client, "fluxo em stream", REVIEW)
    channel, message = _ask(client, workflow)
    _decide(client, workflow, message, stream=True, confirmed=True)
    _wait_status(channel, "answered")
    assert _texts(fake)[-1] == REPLY


def test_texto_corrigido_pelo_revisor_e_o_que_sai(
    client: TestClient,
    fake: FakeProviders,
) -> None:
    workflow = _workflow(client, "fluxo corrigido", REVIEW)
    channel, message = _ask(client, workflow)
    _decide(client, workflow, message, confirmed=True, edited_output="Sai na sexta.")
    _wait_status(channel, "answered")
    assert _texts(fake)[-1] == "Sai na sexta."
    assert REPLY not in _texts(fake)


@pytest.mark.usefixtures("elsewhere")
def test_decisao_em_outra_replica_sai_uma_vez(
    client: TestClient,
    fake: FakeProviders,
) -> None:
    from app.channels import reviews

    workflow = _workflow(client, "fluxo de outra réplica", REVIEW)
    _, message = _ask(client, workflow)
    _decide(client, workflow, message, confirmed=True)
    assert REPLY not in _texts(fake)

    async def together() -> list[bool]:
        return list(await asyncio.gather(*(reviews.deliver_decided(message.id) for _ in range(4))))

    assert sum(asyncio.run(together())) == 1
    assert _texts(fake).count(REPLY) == 1


def test_recusa_diz_que_nao_seguiu(client: TestClient, fake: FakeProviders) -> None:
    from app.channels.reviews import REJECTED_TEXT

    workflow = _workflow(client, "fluxo recusado", REVIEW)
    channel, message = _ask(client, workflow)
    _decide(client, workflow, message, confirmed=False)
    _wait_status(channel, "answered")
    assert _texts(fake)[-1] == REJECTED_TEXT
    assert REPLY not in _texts(fake)


def test_prazo_vencido_avisa(client: TestClient, fake: FakeProviders) -> None:
    from app.agents.review_timeout import expire_reviews
    from app.channels.reviews import EXPIRED_TEXT
    from app.db import get_engine

    workflow = _workflow(client, "fluxo vencido", REVIEW)
    _ask(client, workflow)
    with Session(get_engine()) as session:
        expire_reviews(session, datetime.now(UTC) + timedelta(hours=2))
    assert _deliver() == 1
    assert _texts(fake)[-1] == EXPIRED_TEXT


@pytest.mark.parametrize("status", ["cancelled", "error"])
def test_cancelado_ou_com_erro_depois_da_pausa(
    client: TestClient,
    fake: FakeProviders,
    status: str,
) -> None:
    from app.channels.reviews import CANCELLED_TEXT
    from app.channels.service import FAILED
    from app.db import get_engine
    from app.models.run import AgentRun

    workflow = _workflow(client, f"fluxo que termina em {status}", REVIEW)
    _, message = _ask(client, workflow)
    with Session(get_engine()) as session:
        run = session.scalar(select(AgentRun).where(AgentRun.run_id == str(message.id)))
        assert run is not None
        run.status = status
        session.commit()
    assert _deliver() == 1
    assert _texts(fake)[-1] == (CANCELLED_TEXT if status == "cancelled" else FAILED)


def test_pausa_que_se_perdeu_nao_deixa_a_pessoa_esperando(
    client: TestClient,
    fake: FakeProviders,
) -> None:
    from sqlalchemy import delete

    from app.channels.service import FAILED
    from app.db import get_engine
    from app.models.run import AgentRun

    workflow = _workflow(client, "fluxo perdido", REVIEW)
    _, message = _ask(client, workflow)
    with Session(get_engine()) as session:
        session.execute(delete(AgentRun).where(AgentRun.run_id == str(message.id)))
        session.commit()
    assert _deliver() == 0
    assert _deliver(datetime.now(UTC) + timedelta(hours=2)) == 1
    assert _texts(fake)[-1] == FAILED


@pytest.mark.usefixtures("elsewhere")
def test_com_atendente_a_resposta_fica_so_registrada(
    client: TestClient,
    fake: FakeProviders,
) -> None:
    from app.channels.service import LATE_REPLY

    workflow = _workflow(client, "fluxo com atendente", REVIEW)
    channel, message = _ask(client, workflow)
    client.post(f"/api/v1/conversations/{message.conversation_id}/take").raise_for_status()
    _decide(client, workflow, message, confirmed=True)
    sent_before = len(fake.sent)
    assert _deliver() == 1
    assert len(fake.sent) == sent_before
    late = _messages(channel)[-1]
    assert (late.text, late.status, late.error) == (REPLY, "ignored", LATE_REPLY)


@pytest.mark.usefixtures("elsewhere")
def test_titular_em_exclusao_nao_recebe(
    client: TestClient,
    fake: FakeProviders,
) -> None:
    from app.data_subjects import new_erase_request, run_erase
    from app.db import get_engine

    workflow = _workflow(client, "fluxo apagado", REVIEW)
    channel, message = _ask(client, workflow)
    _decide(client, workflow, message, confirmed=True)
    user_id = message.meta["sender"]
    with Session(get_engine()) as session:
        request_id = new_erase_request(session, user_id, "owner", "panel")
    assert _deliver() == 0
    run_erase(request_id, user_id)
    assert _messages(channel) == []
    assert REPLY not in _texts(fake)


def test_duas_pessoas_na_mesma_thread_do_slack(
    client: TestClient,
    fake: FakeProviders,
) -> None:
    """Cada uma roda com a própria identidade, na mesma conversa, e recebe a própria resposta."""
    workflow = _workflow(client, "fluxo na thread", REVIEW)
    channel = _channel(client, "slack", workflow, SLACK)
    thread = "1700000001.000100"
    for person in ("UANA", "UBRUNO"):
        event = {
            "type": "app_mention",
            "user": person,
            "text": "<@B> posso trocar?",
            "channel": "C1",
            "ts": f"1700000001.{uuid4().int % 10**6:06d}",
            "thread_ts": thread,
        }
        payload = {"type": "event_callback", "event_id": f"Ev{uuid4().hex}", "event": event}
        assert _slack_post(client, channel, payload).status_code == 200
    first, second = _inbound(channel)
    assert {first.meta["sender"], second.meta["sender"]} == {"slack:UANA", "slack:UBRUNO"}
    for message in (first, second):
        _decide(client, workflow, message, confirmed=True)
    for _ in range(100):
        if {message.status for message in _inbound(channel)} == {"answered"}:
            break
        _deliver()
    replies = [message for message in _messages(channel) if message.text == REPLY]
    assert sorted(reply.run_id for reply in replies) == sorted([str(first.id), str(second.id)])


def test_cadastro_do_canal_com_workflow(client: TestClient) -> None:
    from app.db import get_engine
    from app.models.config import AgentConfig, AgentConfigVersion

    agent = _agent(client, "agente sensível")
    workflow = _workflow(client, "fluxo sensível", REVIEW, agent)
    body = {"kind": "whatsapp", "name": "canal", "config_id": workflow, "credentials": WA}
    created = client.post("/api/v1/channels", json=body)
    assert created.status_code == 201, created.text
    assert "revisão humana" in created.json()["warnings"][0]
    # direto no banco: a publicação do agente já recusaria, e o canal confere de novo
    with Session(get_engine()) as session:
        config = session.get(AgentConfig, UUID(agent))
        assert config is not None
        version = session.get(AgentConfigVersion, config.current_version_id)
        assert version is not None
        binding = {"server_id": str(uuid4()), "tools": ["x"], "require_confirmation": ["x"]}
        version.payload = {**version.payload, "mcp_servers": [binding]}
        session.commit()
    refused = client.post("/api/v1/channels", json=body)
    assert refused.status_code == 422 and "confirmação" in refused.json()["detail"]


def test_passagem_para_atendente_avisa_a_integracao(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Uma vez por passagem, para quem usa o mesmo fluxo; trocar de atendente não repete."""
    from app import outbound
    from app.db import get_engine
    from app.models.integration import Integration, IntegrationDelivery

    monkeypatch.setattr(outbound, "wake", lambda jobs=1: None)
    workflow = _workflow(client, "fluxo com integração")
    with Session(get_engine()) as session:
        users = {
            name: Integration(
                id=uuid4(),
                name=name,
                workflow_ids=ids,
                webhook_encrypted="cifrado",
                webhook_events=events,
                created_by="owner",
            )
            for name, ids, events in (
                ("assina", [workflow], [outbound.HANDED_OFF]),
                ("não assina", [workflow], [outbound.RUN_FINISHED]),
                ("outro fluxo", [str(uuid4())], [outbound.HANDED_OFF]),
            )
        }
        session.add_all(users.values())
        session.flush()
        subscriber = users["assina"].id
        session.commit()
    channel = _channel(client, "whatsapp", workflow, WA)
    _wa_post(client, channel, _wa_body("5511900000009", "quero um atendente"))
    conversation = str(_inbound(channel)[0].conversation_id)
    client.post(f"/api/v1/conversations/{conversation}/take").raise_for_status()

    def rows() -> list[Any]:
        with Session(get_engine(), expire_on_commit=False) as session:
            return list(session.scalars(select(IntegrationDelivery)))

    [delivery] = rows()
    assert delivery.integration_id == subscriber
    body = json.loads(delivery.body)
    assert body["event"] == "conversation.handed_off"
    assert body["conversation_id"] == conversation
    assert "5511900000009" not in delivery.body

    client.post(f"/api/v1/conversations/{conversation}/release").raise_for_status()
    client.post(f"/api/v1/conversations/{conversation}/take").raise_for_status()
    assert len(rows()) == 2


# --- orçamento (ADR-0065) ---


def _spend(workflow: str, cost: float) -> None:
    """Consumo de etapa já gravado no mês, em nome do fluxo."""
    from app.db import get_engine
    from app.repositories.usage import UsageRepository

    with Session(get_engine()) as session:
        UsageRepository(session).record_event(
            agent_config_id=UUID(workflow),
            user_id="consumo-ficticio",
            model_id="claude-haiku-4-5",
            input_tokens=1,
            output_tokens=1,
            total_tokens=2,
            cost=cost,
        )
        session.commit()


def _limit(client: TestClient, workflow: str) -> None:
    client.put(
        f"/api/v1/configs/{workflow}/budget", json={"monthly_usd": 1, "hard_stop": True}
    ).raise_for_status()


def test_fluxo_sem_orcamento_diz_o_motivo(client: TestClient, fake: FakeProviders) -> None:
    from app.channels.service import FAILED
    from app.workflow_budget import WORKFLOW_BUDGET_MESSAGE

    workflow = _workflow(client, "canal sem saldo")
    channel = _channel(client, "whatsapp", workflow, WA)
    _spend(workflow, 2)
    _limit(client, workflow)
    _wa_post(client, channel, _wa_body("5511900000901", "oi"))
    assert WORKFLOW_BUDGET_MESSAGE in _texts(fake)
    assert FAILED not in _texts(fake) and _inbound(channel)[-1].status == "answered"


def test_orcamento_estourado_depois_da_revisao(
    client: TestClient, fake: FakeProviders, elsewhere: None
) -> None:
    from app.workflow_budget import WORKFLOW_BUDGET_MESSAGE

    workflow = _workflow(client, "canal estoura na revisão", {"when": "before"})
    channel = _channel(client, "whatsapp", workflow, WA)
    _wa_post(client, channel, _wa_body("5511900000902", "oi"))
    message = _inbound(channel)[-1]
    assert message.status == "review"
    _spend(workflow, 2)
    _limit(client, workflow)
    _decide(client, workflow, message, confirmed=True)
    assert _deliver() == 1
    assert _texts(fake)[-1] == WORKFLOW_BUDGET_MESSAGE


def test_gasto_depois_da_decisao_e_de_quem_escreveu(
    client: TestClient, fake: FakeProviders
) -> None:
    from app.db import get_engine
    from app.models.usage import UsageEvent
    from app.spend_scope import person_key

    workflow = _workflow(client, "canal com teto", {"when": "before"})
    channel = _channel(client, "whatsapp", workflow, WA)
    sender = "5511900000903"
    _wa_post(client, channel, _wa_body(sender, "oi"))
    # quem retoma o run é o revisor, mas o gasto da etapa é do cliente
    _decide(client, workflow, _inbound(channel)[-1], confirmed=True)
    key = person_key("channel", channel, f"whatsapp:{sender}")
    with Session(get_engine()) as session:
        events = session.scalars(select(UsageEvent).where(UsageEvent.person_key == key)).all()
    assert [str(event.workflow_config_id) for event in events] == [workflow]
