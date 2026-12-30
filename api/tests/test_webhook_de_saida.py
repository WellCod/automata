"""Webhook de saída da integração (ADR-0057): evento, entrega durável, assinatura e trilha."""

# as fixtures importadas do teste vizinho têm o nome dos parâmetros
# ruff: noqa: F811

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from tests.test_eval_webhook import Receiver
from tests.test_integrations import _bearer, _owner

# as fixtures vêm do teste vizinho: mesma API, com autenticação e modelo falso
from tests.test_workflow_para_fora import (  # noqa: F401
    REPLY,
    client,
    issue,
    publish_agent,
    publish_workflow,
    receiver,
    run_workflow,
)

RUN_EVENTS = ["run.finished", "run.paused"]


def _path(integration_id: str, suffix: str = "") -> str:
    return f"/api/v1/integrations/{integration_id}/webhook{suffix}"


def _webhook(client: TestClient, integration_id: str, url: str, events: list[str]) -> str:
    saved = client.put(_path(integration_id), json={"url": url, "events": events}, headers=_owner())
    assert saved.status_code == 200, saved.text
    return str(saved.json()["secret"])


def _wait(condition: Callable[[], bool]) -> None:
    for _ in range(100):
        if condition():
            return
        time.sleep(0.05)
    raise AssertionError("não aconteceu em 5 segundos")


def _events(receiver: Receiver) -> list[dict[str, Any]]:
    return [json.loads(request["body"]) for request in receiver.requests]


def _deliveries(integration_id: str) -> list[Any]:
    from app.db import get_engine
    from app.models.integration import IntegrationDelivery

    with Session(get_engine(), expire_on_commit=False) as session:
        return list(
            session.scalars(
                select(IntegrationDelivery)
                .where(IntegrationDelivery.integration_id == UUID(integration_id))
                .order_by(IntegrationDelivery.created_at)
            )
        )


@pytest.fixture(autouse=True)
def clean(client: TestClient, receiver: Receiver) -> None:
    """Zera o destino e a fila: entrega de um teste não pode sair no seguinte."""
    from app.db import get_engine
    from app.models.integration import IntegrationDelivery

    with Session(get_engine()) as session:
        session.execute(delete(IntegrationDelivery))
        session.commit()
    receiver.requests.clear()
    receiver.status = 200


def test_run_terminado_sai_assinado_e_sem_conteudo(
    client: TestClient,
    receiver: Receiver,
) -> None:
    from app.evals.webhook import sign

    workflow = publish_workflow(client, "fluxo com aviso")
    issued = issue(client, workflow_ids=[workflow])
    secret = _webhook(client, issued["id"], receiver.url, RUN_EVENTS)
    ran = run_workflow(
        client, workflow, issued["token"], factory_input=json.dumps({"end_user": "ana"})
    ).json()

    _wait(lambda: len(receiver.requests) == 1)
    [request] = receiver.requests
    body = json.loads(request["body"])
    headers = {name.lower(): value for name, value in request["headers"].items()}
    assert body["event"] == headers["x-automata-event"] == "run.finished"
    assert body["delivery_id"] == headers["x-automata-delivery"]
    assert headers["x-automata-signature"] == sign(secret, request["body"])
    assert body["config_id"] == workflow and body["config_kind"] == "workflow"
    assert (body["run_id"], body["session_id"]) == (ran["run_id"], ran["session_id"])
    assert body["status"] == "success"
    raw = request["body"].decode()
    # nem a pergunta, nem a resposta, nem quem é o usuário final; e a etapa não vira evento
    assert REPLY not in raw and "meu pedido saiu" not in raw and '"ana"' not in raw
    _wait(lambda: [row.status for row in _deliveries(issued["id"])] == ["delivered"])


def test_run_pausado_e_so_os_eventos_pedidos(
    client: TestClient,
    receiver: Receiver,
) -> None:
    workflow = publish_workflow(client, "fluxo revisado", {"when": "after", "on_reject": "cancel"})
    only_paused = issue(client, workflow_ids=[workflow])
    _webhook(client, only_paused["id"], receiver.url, ["run.paused"])
    only_finished = issue(client, workflow_ids=[workflow])
    _webhook(client, only_finished["id"], receiver.url, ["run.finished"])
    for issued in (only_paused, only_finished):
        assert run_workflow(client, workflow, issued["token"]).json()["status"] == "PAUSED"

    _wait(lambda: len(receiver.requests) == 1)
    [event] = _events(receiver)
    assert (event["event"], event["status"]) == ("run.paused", "paused")
    assert event["integration_id"] == only_paused["id"]
    assert _deliveries(only_finished["id"]) == []


def test_revisao_vencida_avisa_a_integracao(
    client: TestClient,
    receiver: Receiver,
) -> None:
    from app.agents.review_timeout import expire_reviews
    from app.db import get_engine

    review = {"when": "after", "on_reject": "cancel", "timeout_hours": 1}
    workflow = publish_workflow(client, "fluxo que vence", review)
    issued = issue(client, workflow_ids=[workflow])
    _webhook(client, issued["id"], receiver.url, ["run.finished"])
    run_id = run_workflow(client, workflow, issued["token"]).json()["run_id"]
    with Session(get_engine()) as session:
        assert run_id in expire_reviews(session, datetime.now(UTC) + timedelta(hours=2))
    _wait(lambda: len(receiver.requests) == 1)
    [event] = _events(receiver)
    assert (event["run_id"], event["status"]) == (run_id, "cancelled")


def test_decisao_em_andamento_nao_vence(client: TestClient) -> None:
    """O workflow que continua depois da decisão segue `paused` até gravar o desfecho."""
    from app.agents.review_timeout import expire_reviews
    from app.db import get_engine
    from app.models.run import AgentRun

    review = {"when": "after", "on_reject": "cancel", "timeout_hours": 1}
    workflow = publish_workflow(client, "fluxo decidido no limite", review)
    issued = issue(client, workflow_ids=[workflow])
    run_id = run_workflow(client, workflow, issued["token"]).json()["run_id"]
    limit = datetime.now(UTC) + timedelta(hours=1, minutes=1)
    with Session(get_engine()) as session:
        run = session.scalar(select(AgentRun).where(AgentRun.run_id == run_id))
        assert run is not None
        run.review_log = [
            {"decision": "approved", "at": (limit - timedelta(minutes=2)).isoformat()}
        ]
        session.commit()
        assert run_id not in expire_reviews(session, limit)
        # decidido há muito e sem desfecho: a continuação morreu, e o prazo volta a valer
        assert run_id in expire_reviews(session, limit + timedelta(hours=2))


def test_destino_fora_do_ar_tenta_de_novo_com_o_mesmo_id(
    client: TestClient,
    receiver: Receiver,
) -> None:
    from app import outbound

    receiver.status = 503
    agent = publish_agent(client, "agente com aviso")
    issued = issue(client, agent_ids=[agent])
    _webhook(client, issued["id"], receiver.url, ["run.finished"])
    answered = client.post(
        f"/agents/{agent}/runs",
        data={"message": "oi", "stream": "false"},
        headers=_bearer(issued["token"]),
    )
    # a resposta não depende do destino
    assert answered.status_code == 200
    _wait(lambda: [row.last_result for row in _deliveries(issued["id"])] == ["HTTP 503"])
    [waiting] = _deliveries(issued["id"])
    assert waiting.status == "pending"
    assert waiting.next_attempt_at > datetime.now(UTC) + timedelta(seconds=30)

    receiver.status = 200
    assert outbound.deliver_next(waiting.next_attempt_at + timedelta(seconds=1))
    first, second = _events(receiver)
    assert first == second
    [row] = _deliveries(issued["id"])
    assert (row.status, row.attempts) == ("delivered", 2)
    listed = client.get("/api/v1/integrations", headers=_owner()).json()
    mine = next(item for item in listed if item["id"] == issued["id"])
    assert mine["webhook"]["last_status"] == "HTTP 200"


def _pending(integration_id: str, now: datetime) -> UUID:
    """Entrega gravada à mão, como a de um processo que caiu antes de mandar."""
    from app.db import get_engine
    from app.models.integration import IntegrationDelivery

    delivery_id = uuid4()
    with Session(get_engine()) as session:
        session.add(
            IntegrationDelivery(
                id=delivery_id,
                integration_id=UUID(integration_id),
                event="run.finished",
                body=json.dumps({"delivery_id": str(delivery_id)}),
                status="pending",
                next_attempt_at=now,
            )
        )
        session.commit()
    return delivery_id


def test_entrega_reservada_nao_sai_duas_vezes_e_volta_depois_da_queda(
    client: TestClient,
    receiver: Receiver,
) -> None:
    from app import outbound

    issued = issue(client, agent_ids=[publish_agent(client, "agente da reserva")])
    _webhook(client, issued["id"], receiver.url, ["run.finished"])
    now = datetime.now(UTC)
    _pending(issued["id"], now)
    claimed = outbound._claim(now)
    assert claimed is not None
    outbound._busy.discard(claimed.integration_id)
    # outra réplica, no mesmo instante, não a vê
    assert outbound._claim(now) is None
    # a dona caiu: passado o prazo da reserva, qualquer uma retoma
    assert outbound.deliver_next(now + outbound.LEASE)
    assert len(receiver.requests) == 1


@pytest.mark.parametrize(("status", "retries"), [(404, False), (410, False), (429, True)])
def test_recusa_do_destino(
    client: TestClient,
    receiver: Receiver,
    status: int,
    retries: bool,
) -> None:
    from app import outbound

    receiver.status = status
    issued = issue(client, agent_ids=[publish_agent(client, f"agente do {status}")])
    _webhook(client, issued["id"], receiver.url, ["run.finished"])
    now = datetime.now(UTC)
    _pending(issued["id"], now)
    assert outbound.deliver_next(now)
    [row] = _deliveries(issued["id"])
    assert row.status == ("pending" if retries else "failed")


def test_desiste_depois_da_ultima_tentativa(
    client: TestClient,
    receiver: Receiver,
) -> None:
    from app import outbound

    receiver.status = 500
    issued = issue(client, agent_ids=[publish_agent(client, "agente sem destino")])
    _webhook(client, issued["id"], receiver.url, ["run.finished"])
    now = datetime.now(UTC)
    _pending(issued["id"], now)
    for wait in (timedelta(), *outbound.RETRY_WAITS):
        now += wait
        assert outbound.deliver_next(now)
    [row] = _deliveries(issued["id"])
    assert (row.status, row.attempts) == ("failed", len(outbound.RETRY_WAITS) + 1)
    assert not outbound.deliver_next(now + timedelta(days=1))


def test_webhook_so_do_owner_filtrado_e_na_trilha_sem_segredo(
    client: TestClient,
    receiver: Receiver,
) -> None:
    from app.auth import issue_token
    from app.db import get_engine
    from app.models.audit import AuditEvent
    from app.models.integration import Integration
    from app.models.user import UserRole
    from app.schemas.user import ROLE_SCOPES

    issued = issue(client, agent_ids=[publish_agent(client, "agente da trilha")])
    body = {"url": f"{receiver.url}?chave=interna", "events": ["run.finished"]}
    editor = _bearer(issue_token("editor", ROLE_SCOPES[UserRole.editor]))
    assert client.put(_path(issued["id"]), json=body, headers=editor).status_code == 403
    own_token = _bearer(issued["token"])
    assert client.put(_path(issued["id"]), json=body, headers=own_token).status_code == 403
    internal = {**body, "url": "http://169.254.169.254/latest"}
    assert client.put(_path(issued["id"]), json=internal, headers=_owner()).status_code == 422
    no_url = {"events": ["run.finished"]}
    assert client.put(_path(issued["id"]), json=no_url, headers=_owner()).status_code == 422

    secret = client.put(_path(issued["id"]), json=body, headers=_owner()).json()["secret"]
    only_events = client.put(
        _path(issued["id"]), json={"events": ["run.paused"]}, headers=_owner()
    ).json()
    assert only_events["secret"] is None and only_events["events"] == ["run.paused"]
    listed = client.get("/api/v1/integrations", headers=_owner()).text
    with Session(get_engine()) as session:
        trail = json.dumps(
            [
                [event.action, event.params, event.detail]
                for event in session.scalars(
                    select(AuditEvent).where(AuditEvent.action.contains("/webhook"))
                )
            ]
        )
        stored = session.get(Integration, UUID(issued["id"]))
        assert stored is not None
        assert secret not in str(stored.webhook_encrypted)
    assert "127.0.0.1" in trail and "run.paused" in trail
    for leaked in (secret, "chave=interna"):
        assert leaked not in trail and leaked not in listed


def test_evento_de_teste_e_remocao(
    client: TestClient,
    receiver: Receiver,
) -> None:
    from app import outbound

    issued = issue(client, agent_ids=[publish_agent(client, "agente do teste")])
    test_path = _path(issued["id"], "/test")
    assert client.post(test_path, headers=_owner()).status_code == 409
    _webhook(client, issued["id"], receiver.url, ["run.finished"])
    tested = client.post(test_path, headers=_owner()).json()
    assert tested == {"status": "HTTP 200", "delivered": True}
    assert _events(receiver)[0]["event"] == "webhook.test"

    _pending(issued["id"], datetime.now(UTC))
    assert client.delete(_path(issued["id"]), headers=_owner()).status_code == 204
    assert _deliveries(issued["id"]) == []
    assert not outbound.deliver_next()
    listed = client.get("/api/v1/integrations", headers=_owner()).json()
    assert next(item for item in listed if item["id"] == issued["id"])["webhook"] is None


def test_revogar_a_integracao_cala_o_webhook(
    client: TestClient,
    receiver: Receiver,
) -> None:
    issued = issue(client, agent_ids=[publish_agent(client, "agente revogado")])
    _webhook(client, issued["id"], receiver.url, ["run.finished"])
    _pending(issued["id"], datetime.now(UTC))
    revoked = client.delete(f"/api/v1/integrations/{issued['id']}", headers=_owner())
    assert revoked.json()["webhook"] is None
    assert _deliveries(issued["id"]) == []
    body = {"url": receiver.url, "events": ["run.finished"]}
    assert client.put(_path(issued["id"]), json=body, headers=_owner()).status_code == 409


def test_exclusao_do_titular_leva_a_entrega_dele(
    client: TestClient,
    receiver: Receiver,
) -> None:
    from app.data_subjects import erase

    workflow = publish_workflow(client, "fluxo do titular avisado")
    issued = issue(client, workflow_ids=[workflow])
    _webhook(client, issued["id"], receiver.url, ["run.finished"])
    sessions = {}
    for person in ("ana", "bruno"):
        ran = run_workflow(
            client, workflow, issued["token"], factory_input=json.dumps({"end_user": person})
        )
        sessions[person] = ran.json()["session_id"]
    _wait(lambda: {row.status for row in _deliveries(issued["id"])} == {"delivered"})
    assert erase(f"integration:{issued['id']}:ana")["integration_deliveries"] == 1
    assert [row.session_id for row in _deliveries(issued["id"])] == [sessions["bruno"]]


def test_rotacao_recifra_o_webhook(
    client: TestClient,
    receiver: Receiver,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cryptography.fernet import Fernet

    from app.db import get_engine
    from app.evals.webhook import unseal
    from app.models.integration import Integration
    from app.rotate_secrets import pending, rotate_all
    from app.settings import get_settings

    issued = issue(client, agent_ids=[publish_agent(client, "agente da rotação")])
    _webhook(client, issued["id"], receiver.url, ["run.finished"])
    old_key = get_settings().mcp_secrets_key
    monkeypatch.setenv("MCP_SECRETS_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("MCP_SECRETS_PREVIOUS_KEY", old_key)
    get_settings.cache_clear()
    with Session(get_engine()) as session:
        assert pending(session)["integration_webhook"] >= 1
        assert rotate_all(session)["integration_webhook"] >= 1
        stored = session.get(Integration, UUID(issued["id"]))
        assert stored is not None and stored.webhook_encrypted is not None
        assert unseal(stored.webhook_encrypted).url == receiver.url
        session.rollback()


# --- kit do integrador ---


def test_testar_agora_usa_credencial_que_nao_sai_nem_fica(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.db import get_engine
    from app.models.audit import AuditEvent
    from app.models.integration import IntegrationToken
    from app.models.run import AgentRun

    workflow = publish_workflow(client, "fluxo testado")
    issued = issue(client, workflow_ids=[workflow])
    response = client.post(
        f"/api/v1/integrations/{issued['id']}/test",
        json={"config_id": workflow, "message": "funciona?"},
        headers=_owner(),
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["status"], result["content"]) == ("success", REPLY)
    # todo JWT começa assim: nem a resposta nem o log trazem a credencial
    assert "eyJ" not in response.text and "eyJ" not in caplog.text
    with Session(get_engine()) as session:
        run = session.scalar(select(AgentRun).where(AgentRun.run_id == result["run_id"]))
        assert run is not None and run.user_id == f"integration:{issued['id']}"
        [credential] = session.scalars(
            select(IntegrationToken).where(IntegrationToken.test_config_id == UUID(workflow))
        ).all()
        assert credential.revoked_at is not None
        assert credential.expires_at < datetime.now(UTC) + timedelta(minutes=5, seconds=1)
        assert credential.scopes == [f"workflows:{workflow}:read", f"workflows:{workflow}:run"]
        event = session.scalar(
            select(AuditEvent).where(
                AuditEvent.action == "POST /api/v1/integrations/{integration_id}/test",
                AuditEvent.params["integration_id"].astext == issued["id"],
            )
        )
        assert event is not None and event.actor == "owner"
        assert event.detail["credential_id"] == str(credential.id)

    # não conta como credencial: a lista e a renovação seguem como antes
    listed = client.get("/api/v1/integrations", headers=_owner()).json()
    mine = next(item for item in listed if item["id"] == issued["id"])
    assert len(mine["credentials"]) == 1
    renewed = client.post(
        f"/api/v1/integrations/{issued['id']}/credentials", json={}, headers=_owner()
    )
    assert renewed.status_code == 201


def test_testar_agora_so_no_recurso_liberado(client: TestClient) -> None:
    agent = publish_agent(client, "agente liberado")
    other = publish_agent(client, "agente de fora")
    issued = issue(client, agent_ids=[agent])
    path = f"/api/v1/integrations/{issued['id']}/test"
    outside = {"config_id": other, "message": "oi"}
    assert client.post(path, json=outside, headers=_owner()).status_code == 400
    # o próprio token da integração não emite credencial
    own = _bearer(issued["token"])
    assert (
        client.post(path, json={"config_id": agent, "message": "oi"}, headers=own).status_code
        == 403
    )
    client.delete(f"/api/v1/integrations/{issued['id']}", headers=_owner())
    revoked = client.post(path, json={"config_id": agent, "message": "oi"}, headers=_owner())
    assert revoked.status_code == 409


def test_credencial_de_teste_nao_ganha_o_acesso_atual(client: TestClient) -> None:
    """O token normal segue os scopes da integração; o de teste só perde, nunca ganha."""
    from app.auth import issue_token
    from app.integrations import SCOPE_CEILING_CLAIM, integration_scopes

    first = publish_agent(client, "primeiro liberado")
    second = publish_agent(client, "segundo liberado")
    issued = issue(client, agent_ids=[first, second])
    # a emissão chega ao cache dos scopes na recarga
    client.app.state.revoked_tokens.refresh()  # type: ignore[attr-defined]
    subject = f"integration:{issued['id']}"
    limited = _bearer(
        issue_token(
            subject,
            integration_scopes([UUID(first)], []),
            expires_in=300,
            extra={SCOPE_CEILING_CLAIM: True},
        )
    )

    def run(agent: str) -> int:
        data = {"message": "oi", "stream": "false"}
        return client.post(f"/agents/{agent}/runs", data=data, headers=limited).status_code

    assert (run(first), run(second)) == (200, 403)
    client.put(
        f"/api/v1/integrations/{issued['id']}",
        json={"name": "loja", "agent_ids": [second]},
        headers=_owner(),
    ).raise_for_status()
    assert (run(first), run(second)) == (403, 403)


def test_endereco_da_api(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from app.routers import integration_kit
    from app.settings import get_settings

    path = "/api/v1/integrations/kit/address"
    assert client.get(path, headers=_owner()).json() == {
        "base_url": None,
        "status": "not_configured",
    }
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://api.exemplo.com/")
    get_settings.cache_clear()
    answers: list[Any] = [
        httpx.Response(200, json={"status": "degraded", "revision": ""}),
        # o painel responde 200 no mesmo domínio, mas não é a API
        httpx.Response(200, json={"status": "ok"}),
        httpx.Response(200, text="<html>"),
        httpx.ConnectError("sem rota"),
    ]
    asked: list[str] = []

    def fake_get(url: str, **_: Any) -> httpx.Response:
        asked.append(url)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        response: httpx.Response = answer
        return response

    monkeypatch.setattr(integration_kit.httpx, "get", fake_get)
    seen = [client.get(path, headers=_owner()).json() for _ in range(4)]
    assert [item["status"] for item in seen] == ["ok", *["unreachable"] * 3]
    assert {item["base_url"] for item in seen} == {"https://api.exemplo.com"}
    assert set(asked) == {"https://api.exemplo.com/health"}


@pytest.mark.parametrize("from_queue", [True, False])
def test_destino_a_conta_gotas_nao_prende_a_entrega(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, from_queue: bool
) -> None:
    """O prazo por operação nunca vence se chega um byte por vez: vale o da tentativa inteira."""
    from app import outbound
    from tests.test_envio_da_trilha import _raw_server

    def drip(connection: Any) -> None:
        for byte in b"HTTP/1.1 200 OK\r\nX-A: " + b"a" * 60:
            connection.sendall(bytes([byte]))
            time.sleep(0.1)

    assert timedelta(seconds=outbound.DEADLINE_S) < outbound.LEASE
    monkeypatch.setattr(outbound, "DEADLINE_S", 1.0)
    issued = issue(client, agent_ids=[publish_agent(client, f"conta-gotas {from_queue}")])
    _webhook(client, issued["id"], _raw_server(drip), ["run.finished"])
    started = time.monotonic()
    if from_queue:
        now = datetime.now(UTC)
        _pending(issued["id"], now)
        assert outbound.deliver_next(now)
        result = _deliveries(issued["id"])[0].last_result
    else:
        result = client.post(_path(issued["id"], "/test"), headers=_owner()).json()["status"]
    assert result == "erro: ReadTimeout"
    assert time.monotonic() - started < 4
