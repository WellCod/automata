"""Regressões das políticas compartilhadas, com dependências de rede simuladas."""

from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest
from agno.models.response import ToolExecution
from agno.run.requirement import RunRequirement
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.agents import tracking
from app.agents.tracking import RunTracking
from app.continue_guard import restore_approvals
from app.guardrails import classifier
from app.guardrails.input import BlockLog
from app.guardrails.tool_results import RULE_TOOL_UNCHECKED, tool_screen
from app.knowledge import s3_transport
from app.knowledge.sources import (
    CONNECTOR_FAILURE,
    CONNECTOR_FILE_FAILURE,
    S3Source,
    check_connector_endpoint,
)
from app.mcp.egress import EgressDenied
from app.models.knowledge_connector import KnowledgeConnector
from app.routers.knowledge_connectors import _response
from app.schemas.config import GuardrailSettings, ToolResultScreening
from app.schemas.knowledge_connector import S3Settings


def _decision() -> RunRequirement:
    return RunRequirement(
        ToolExecution(
            tool_call_id="call-demo",
            tool_name="consultar_pedido",
            tool_args={"pedido": 100},
            requires_confirmation=True,
            confirmed=True,
        )
    )


def test_sem_pendencia_gravada_a_decisao_e_recusada() -> None:
    with pytest.raises(HTTPException) as error:
        restore_approvals(None, [_decision()], [])
    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_continuacao_direta_usa_a_chamada_gravada(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Model:
        async def acontinue_run(self, **kwargs: Any) -> list[RunRequirement]:
            return cast(list[RunRequirement], kwargs["requirements"])

    class Runtime(RunTracking, Model):
        automata_config_id = uuid4()
        tools: list[Any] = []
        _mcp_tools_initialized_on_run: list[Any] = []

        async def aget_run_output(self, **kwargs: Any) -> Any:
            return SimpleNamespace(requirements=[])

        def _track(self, result: Any, kwargs: dict[str, Any], members: Any = None) -> Any:
            return result

    stored = ToolExecution(
        tool_call_id="call-demo",
        tool_name="consultar_pedido",
        tool_args={"pedido": 100},
        requires_confirmation=True,
        toolkit="catalogo",
    )
    monkeypatch.setattr(
        tracking,
        "claim_approvals",
        lambda run_id, config, decisions, saved: restore_approvals(
            [stored.to_dict()], decisions, saved
        ),
    )
    (requirement,) = await Runtime().acontinue_run(run_id="run-demo", requirements=[_decision()])
    assert requirement.tool_execution is not None
    assert requirement.tool_execution.toolkit == "catalogo"
    assert requirement.tool_execution.tool_args == {"pedido": 100}
    assert requirement.tool_execution.confirmed is True


def test_catalogo_mcp_preserva_argumentos_sem_enviar_anotacoes_ao_modelo() -> None:
    from app.mcp.contracts import model_tool_schema

    schema = {
        "title": "Título do fornecedor",
        "description": "Documentação fictícia",
        "properties": {
            "description": {"type": "string", "examples": ["exemplo fictício"]},
            "filtros": {
                "type": "array",
                "items": {"type": "string", "description": "Rótulo externo", "enum": ["aberto"]},
            },
        },
        "required": ["description"],
    }
    assert model_tool_schema(schema) == {
        "properties": {
            "description": {"type": "string"},
            "filtros": {"type": "array", "items": {"type": "string", "enum": ["aberto"]}},
        },
        "required": ["description"],
    }
    assert schema["title"] == "Título do fornecedor"


def test_publicacao_do_conector_protege_registros_historicos() -> None:
    fixture = "credencial-ficticia-interna"
    connector = KnowledgeConnector(
        id=uuid4(),
        base_id=uuid4(),
        kind="github",
        name="Conector de teste",
        settings={
            "repo": "demo/manuais",
            "api_url": f"https://demo:{fixture}@example.test/api?token={fixture}",
            "legacy_secret": fixture,
        },
        last_message=fixture,
        last_status="failed",
        last_summary={"failed": 1, "errors": [fixture]},
        created_by="tester",
        created_at=datetime.now(UTC),
    )
    session = cast(Session, SimpleNamespace(scalar=lambda query: 0))
    response = _response(session, connector)
    assert response.settings == {"repo": "demo/manuais", "api_url": "https://example.test/api"}
    assert response.last_message == CONNECTOR_FAILURE
    assert response.last_summary == {"failed": 1, "errors": [CONNECTOR_FILE_FAILURE]}
    assert fixture not in response.model_dump_json()
    assert connector.last_message == fixture


def test_endereco_limpo_dos_conectores(monkeypatch: pytest.MonkeyPatch) -> None:
    checked: list[str] = []
    monkeypatch.setattr("app.knowledge.sources.check_url", checked.append)
    check_connector_endpoint("https://example.test/api")
    assert checked == ["https://example.test/api"]
    with pytest.raises(EgressDenied):
        check_connector_endpoint("https://example.test/api?token=fixture")
    assert checked == ["https://example.test/api"]


def test_s3_conecta_no_ip_verificado_e_mantem_o_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: list[tuple[str, int]] = []
    monkeypatch.setattr(s3_transport, "resolve_public", lambda host, port: "192.0.2.12")
    monkeypatch.setattr(
        s3_transport,
        "create_connection",
        lambda endpoint, *args, **kwargs: observed.append(endpoint),
    )
    connection = s3_transport._PinnedHTTPSConnection("example.test", 443)
    connection._new_conn()
    assert observed == [("192.0.2.12", 443)]
    assert connection.host == "example.test"


def test_s3_personalizado_configura_um_destino_unico() -> None:
    callbacks: list[Any] = []
    transport = SimpleNamespace(_manager=SimpleNamespace())
    client = SimpleNamespace(
        meta=SimpleNamespace(
            events=SimpleNamespace(register_first=lambda name, handler: callbacks.append(handler))
        ),
        _endpoint=SimpleNamespace(http_session=transport),
    )
    s3_transport.pin_s3_endpoint(client, "https://example.test/api")
    (check_destination,) = callbacks
    check_destination(SimpleNamespace(url="https://example.test/api/documentos"))
    with pytest.raises(EgressDenied):
        check_destination(SimpleNamespace(url="https://other.example.test/documentos"))
    assert transport._manager.pool_classes_by_scheme["https"] is s3_transport._PinnedHTTPSPool


def test_s3_personalizado_lista_e_baixa_no_servidor_configurado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    class Fixture(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            calls.append(self.path)
            if self.path.startswith("/docs-bucket?"):
                payload = (
                    b"<ListBucketResult><IsTruncated>false</IsTruncated><Contents>"
                    b"<Key>guia.md</Key><ETag>revision</ETag><Size>7</Size>"
                    b"</Contents></ListBucketResult>"
                )
            else:
                payload = b"exemplo"
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args: Any) -> None:
            pass

    monkeypatch.setattr("app.mcp.egress._allowed_hosts", lambda: {"127.0.0.1"})
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            source = S3Source(
                S3Settings(
                    bucket="docs-bucket",
                    region="us-east-1",
                    endpoint_url=f"http://127.0.0.1:{server.server_port}",
                ),
                {"access_key_id": "fixture", "secret_access_key": "fixture"},
            )
            (file,) = source.list_files()
            assert file.path == "guia.md"
            assert source.download(file) == b"exemplo"
        finally:
            server.shutdown()
            worker.join(timeout=3)
    assert calls[0].startswith("/docs-bucket?")
    assert calls[1:] == ["/docs-bucket/guia.md"]


@pytest.mark.asyncio
async def test_resultado_externo_fica_retido_se_o_classificador_falhar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(classifier, "classifier_enabled", lambda: True)

    def unavailable(self: Any) -> Any:
        raise classifier.ClassifierUnavailable("indisponível no teste")

    monkeypatch.setattr("app.guardrails.tool_results.ToolScreen._model", unavailable)
    log = BlockLog()
    screen = tool_screen(
        GuardrailSettings(tool_results=ToolResultScreening()),
        log,
        None,
        external_model="claude-haiku-4-5",
    )
    assert screen is not None and screen.rule is not None
    assert screen.rule.on_failure == "block"
    text = "Documento de exemplo."
    output = await screen._screen_result("consulta", text, None)
    assert text not in output
    assert log.screened[-1]["rule"] == RULE_TOOL_UNCHECKED
