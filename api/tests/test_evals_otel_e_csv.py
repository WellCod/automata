"""Evals da Fase 48 (ADR-0043) pelo caminho de verdade.

- Um run do agente, com o modelo falso, chega por OTLP/HTTP a um coletor local, em
  protobuf, com `service.name` e os ids do run, e sem a mensagem do usuário nem a
  resposta. Com o conteúdo liberado, a mensagem chega.
- Um workflow com checagem de etapas e de texto numa etapa vai para CSV e volta igual
  noutro workflow com as mesmas etapas.
- Uma planilha de 12 linhas com três erros diz exatamente quais, e nada é gravado.
"""

import hashlib
import os
import socket
import threading
import time
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
    ExportTraceServiceResponse,
)
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import (
    NonRecordingSpan,
    SpanContext,
    StatusCode,
    TraceFlags,
    TraceState,
    set_span_in_context,
)
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import Settings, get_settings
from tests.fake_models import FixedReplyModel

SECRET_MESSAGE = "meu pedido 88812 chegou quebrado"
REPLY = "Sinto muito, vou abrir a troca."
TEST_KEY = "credential-otlp-regression-only"
TEST_CPF = "123.456.789-09"
TEST_PHONE = "whatsapp:5500000000000"
TEST_MAIL = "pessoa@exemplo.test"

CollectedSpan = tuple[dict[str, Any], dict[str, Any], str]


class Collector:
    """Coletor OTLP/HTTP mínimo: guarda o protobuf de cada POST em /v1/traces."""

    def __init__(
        self,
        *,
        redirect_to: str | None = None,
        listening: bool = True,
        lose_first_ack: bool = False,
        honor_idempotency_key: bool = False,
        reject_one: bool = False,
    ) -> None:
        self.requests: list[ExportTraceServiceRequest] = []
        self._received = threading.Condition()
        self.status = 200
        self.paths: list[str] = []
        self.attempts: list[tuple[str | None, bytes]] = []
        accepted_keys: set[str] = set()
        collector = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                collector.paths.append(self.path)
                if collector.status != 200:
                    self.send_response(collector.status)
                    self.end_headers()
                    return
                if self.path == "/v1/traces":
                    key = self.headers.get("Idempotency-Key")
                    if lose_first_ack:
                        collector.attempts.append((key, body))
                    if not honor_idempotency_key or not key or key not in accepted_keys:
                        msg = ExportTraceServiceRequest()
                        msg.ParseFromString(body)
                        with collector._received:
                            collector.requests.append(msg)
                            collector._received.notify_all()
                        if key and honor_idempotency_key:
                            accepted_keys.add(key)
                    if lose_first_ack and len(collector.attempts) == 1:
                        # A ingestão já aconteceu. Encerra o socket sem enviar status HTTP.
                        self.close_connection = True
                        return
                self.send_response(307 if redirect_to else 200)
                if redirect_to:
                    self.send_header("Location", redirect_to)
                self.send_header("Content-Type", "application/x-protobuf")
                self.end_headers()
                if reject_one:
                    response = ExportTraceServiceResponse()
                    response.partial_success.rejected_spans = 1
                    self.wfile.write(response.SerializeToString())

            def log_message(self, *args: Any) -> None:
                return

        self.server = HTTPServer(("127.0.0.1", 0), Handler, bind_and_activate=False)
        self.server.server_bind()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        if listening:
            self.start()

    def start(self) -> None:
        self.server.server_activate()
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}"

    def spans(self) -> list[CollectedSpan]:
        with self._received:
            requests = tuple(self.requests)
        out = []
        for req in requests:
            for rs in req.resource_spans:
                resource = {a.key: _value(a.value) for a in rs.resource.attributes}
                for ss in rs.scope_spans:
                    for span in ss.spans:
                        attrs = {a.key: _value(a.value) for a in span.attributes}
                        out.append((resource, attrs, span.name))
        return out

    def wait_for_spans(
        self, matches: Callable[[list[CollectedSpan]], bool], *, timeout: float = 10
    ) -> bool:
        with self._received:
            return self._received.wait_for(lambda: matches(self.spans()), timeout=timeout)

    def close(self) -> None:
        if self.thread.is_alive():
            self.server.shutdown()
            self.thread.join()
        self.server.server_close()

    def trace_ids(self) -> set[str]:
        return {
            span.trace_id.hex()
            for req in self.requests
            for resource in req.resource_spans
            for scope in resource.scope_spans
            for span in scope.spans
        }


def _value(v: Any) -> Any:
    kind = v.WhichOneof("value")
    return getattr(v, kind) if kind else None


@pytest.fixture(scope="module")
def db_url() -> Generator[str]:
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        url = pg.get_connection_url().replace("psycopg2", "psycopg")
        os.environ["DATABASE_URL"] = url
        os.environ.setdefault("JWT_PRIVATE_KEY", "x")
        os.environ.setdefault("JWT_PUBLIC_KEY", "x")
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        yield url
        os.environ.pop("DATABASE_URL", None)
        get_settings.cache_clear()


@pytest.fixture
def client(db_url: str, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    # Nenhuma configuração externa da máquina é usada antes de montar o coletor de teste.
    monkeypatch.setenv("OTEL_EXPORT_ENABLED", "false")
    get_settings.cache_clear()
    import app.agents.factory as factory
    from app.main import create_app

    model = FixedReplyModel(id="claude-haiku-4-5", reply=REPLY, tokens=50)
    monkeypatch.setattr(factory, "resolve_model", lambda *a, **k: model)
    monkeypatch.setenv("TRACING_ENABLED", "true")
    get_settings.cache_clear()
    app = create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def _publish(client: TestClient, kind: str, name: str, payload: dict[str, Any]) -> str:
    config_id = str(
        client.post(
            "/api/v1/configs", json={"name": name, "description": f"Use para {name}", "kind": kind}
        ).json()["id"]
    )
    client.put(
        f"/api/v1/configs/{config_id}/draft",
        json={"name": name, "description": f"Use para {name}", "payload": payload},
    ).raise_for_status()
    client.post(f"/api/v1/configs/{config_id}/publish").raise_for_status()
    return config_id


def _configure_collectors(
    monkeypatch: pytest.MonkeyPatch, primary_url: str, fallback: Collector
) -> None:
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", fallback.url)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", f"{primary_url}/v1/traces")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_COMPRESSION", "none")
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_HEADERS", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_HEADERS", raising=False)


def _provider() -> TracerProvider:
    provider = trace.get_tracer_provider()
    assert isinstance(provider, TracerProvider)
    return provider


def _export_run(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, content: bool, agent: str
) -> list[CollectedSpan]:
    from app import telemetry

    collector = Collector()
    fallback = Collector()
    try:
        _configure_collectors(monkeypatch, collector.url, fallback)
        monkeypatch.setenv("OTEL_EXPORT_ENABLED", "true")
        monkeypatch.setenv("OTEL_EXPORT_CONTENT", str(content).lower())
        monkeypatch.setenv("OTEL_SERVICE_NAME", "automata-eval")
        monkeypatch.setenv("SYNTHETIC_REGRESSION_API_KEY", TEST_KEY)
        monkeypatch.setattr(telemetry, "_attached", False)
        get_settings.cache_clear()
        assert telemetry.attach_otlp(get_settings()) is True
        personal = f"{TEST_CPF} {TEST_PHONE} {TEST_MAIL} {TEST_KEY}"
        resp = client.post(
            f"/agents/{agent}/runs",
            data={"message": f"{SECRET_MESSAGE}. {personal}", "stream": "false"},
        )
        assert resp.status_code == 200, resp.text
        run_id = resp.json()["run_id"]
        diagnostic_name = "diagnostico OTLP"
        provider = _provider()
        incoming = SpanContext(
            1, 1, True, TraceFlags(TraceFlags.SAMPLED), TraceState([("test-vendor", TEST_KEY)])
        )
        with provider.get_tracer("otlp-regression").start_as_current_span(
            diagnostic_name,
            context=set_span_in_context(NonRecordingSpan(incoming)),
            attributes={"output.value": f"resposta simulada {personal}", "user.id": TEST_PHONE},
        ) as span:
            assert span.get_span_context().trace_state.get("test-vendor") == TEST_KEY
            span.record_exception(ValueError(personal))
            span.set_status(StatusCode.ERROR, personal)
        # O provider global também pode conter processadores encerrados por testes anteriores.
        provider.force_flush()

        def received_expected_spans(spans: list[CollectedSpan]) -> bool:
            return any(
                attrs.get("agno.agent.id") == agent and attrs.get("agno.run.id") == run_id
                for _, attrs, _ in spans
            ) and any(name == diagnostic_name for _, _, name in spans)

        assert collector.wait_for_spans(received_expected_spans), (
            f"O coletor OTLP não recebeu o span do agente da execução {run_id} e o diagnóstico"
        )
        assert set(collector.paths) == {"/v1/traces"}
        assert not fallback.paths
        wire = b"".join(msg.SerializeToString() for msg in collector.requests)
        for sensitive in (TEST_CPF, TEST_PHONE.removeprefix("whatsapp:"), TEST_MAIL, TEST_KEY):
            assert sensitive.encode() not in wire
        return collector.spans()
    finally:
        telemetry.shutdown_otlp()
        collector.close()
        fallback.close()
        get_settings.cache_clear()


def test_run_chega_ao_coletor_sem_a_conversa(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent = _publish(client, "agent", "atendimento otlp", {"model_id": "claude-haiku-4-5"})
    spans = _export_run(client, monkeypatch, content=False, agent=agent)
    assert spans, "nenhum span chegou ao coletor"
    resources = {r.get("service.name") for r, _, _ in spans}
    assert resources == {"automata-eval"}
    flat = repr([a for _, a, _ in spans])
    assert SECRET_MESSAGE not in flat
    assert REPLY not in flat
    # o modelo falso não é instrumentado; o span do agente leva os ids e nada da conversa
    (agent_span,) = [a for _, a, _ in spans if a.get("agno.agent.id") == agent]
    assert agent_span["agno.run.id"]
    assert agent_span["session.id"]
    assert "input.value" not in agent_span and "output.value" not in agent_span


def test_otlp_aguarda_span_do_agente_em_outro_lote(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import telemetry

    agent = _publish(client, "agent", "atendimento otlp atrasado", {"model_id": "claude-haiku-4-5"})
    provider = _provider()
    original_flush = provider.force_flush
    original_on_end = BatchSpanProcessor.on_end
    deferred: list[tuple[BatchSpanProcessor, ReadableSpan]] = []

    def defer_agent_span(processor: BatchSpanProcessor, span: ReadableSpan) -> None:
        attrs = span.attributes or {}
        if processor is telemetry._processor and attrs.get("agno.agent.id") == agent:
            deferred.append((processor, span))
            return
        original_on_end(processor, span)

    def flush_then_enqueue_agent(timeout_millis: int = 30_000) -> bool:
        monkeypatch.setattr(provider, "force_flush", original_flush)
        flushed = original_flush(timeout_millis)
        # O diagnóstico já foi exportado. O SDK vai exportar o agente no lote seguinte.
        ((processor, span),) = deferred
        original_on_end(processor, span)
        return flushed

    monkeypatch.setenv("OTEL_BSP_SCHEDULE_DELAY", "1000")
    monkeypatch.setattr(BatchSpanProcessor, "on_end", defer_agent_span)
    monkeypatch.setattr(provider, "force_flush", flush_then_enqueue_agent)

    spans = _export_run(client, monkeypatch, content=False, agent=agent)
    assert any(attrs.get("agno.agent.id") == agent for _, attrs, _ in spans)


def test_conteudo_liberado_chega_ao_coletor(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent = _publish(client, "agent", "atendimento otlp conteudo", {"model_id": "claude-haiku-4-5"})
    spans = _export_run(client, monkeypatch, content=True, agent=agent)
    assert SECRET_MESSAGE in repr([a for _, a, _ in spans])


def test_otlp_por_padrao_nao_envia_mesmo_com_coletor_configurado(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import telemetry

    collector = Collector()
    fallback = Collector()
    try:
        _configure_collectors(monkeypatch, collector.url, fallback)
        monkeypatch.delenv("OTEL_EXPORT_ENABLED", raising=False)
        settings = Settings(
            _env_file=None,
            database_url=os.environ["DATABASE_URL"],
            jwt_private_key="x",
            jwt_public_key="x",
        )
        assert not settings.otel_export_enabled
        assert not telemetry.attach_otlp(settings)
        agent = _publish(client, "agent", "otel padrao", {"model_id": "claude-haiku-4-5"})
        response = client.post(
            f"/agents/{agent}/runs", data={"message": SECRET_MESSAGE, "stream": "false"}
        )
        response.raise_for_status()
        assert response.json()["status"] == "COMPLETED"
        _provider().force_flush()
        assert not collector.paths and not fallback.paths
    finally:
        collector.close()
        fallback.close()


def test_coletor_otlp_nao_redireciona_exportacao(
    db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import telemetry

    fallback = Collector()
    collector = Collector(redirect_to=f"{fallback.url}/v1/traces")
    provider = TracerProvider()
    monkeypatch.setattr(telemetry.trace, "get_tracer_provider", lambda: provider)
    monkeypatch.setattr(telemetry, "_attached", False)
    try:
        _configure_collectors(monkeypatch, collector.url, fallback)
        settings = Settings(
            _env_file=None,
            database_url="postgresql+psycopg://x/y",
            jwt_private_key="x",
            jwt_public_key="x",
        ).model_copy(update={"tracing_enabled": True, "otel_export_enabled": True})
        assert telemetry.attach_otlp(settings)
        with provider.get_tracer("otlp-redirect").start_as_current_span("teste redirecionamento"):
            pass
        assert provider.force_flush()
        assert collector.paths and set(collector.paths) == {"/v1/traces"}
        assert not fallback.paths
    finally:
        telemetry.shutdown_otlp()
        provider.shutdown()
        collector.close()
        fallback.close()


def test_coletor_otlp_indisponivel_nao_interrompe_agente_nem_desvia_traces(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from opentelemetry.exporter.http.transport._requests import RequestsHTTPTransport

    from app import telemetry

    agent = _publish(client, "agent", "otel indisponivel", {"model_id": "claude-haiku-4-5"})
    fallback = Collector()
    started = threading.Event()
    release = threading.Event()
    attempted_urls: list[str] = []
    connection_errors: list[bool] = []
    original_request = RequestsHTTPTransport.request

    try:
        # Reserva a porta sem chamar listen(), para provocar uma recusa TCP real.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as unavailable:
            unavailable.bind(("127.0.0.1", 0))
            primary_url = f"http://127.0.0.1:{unavailable.getsockname()[1]}"
            primary_endpoint = f"{primary_url}/v1/traces"
            _configure_collectors(monkeypatch, primary_url, fallback)
            monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_TIMEOUT", "2")
            monkeypatch.setenv("OTEL_EXPORT_ENABLED", "true")
            get_settings.cache_clear()

            def observe_request(
                transport: RequestsHTTPTransport, method: str, url: str, **kwargs: Any
            ) -> Any:
                attempted_urls.append(url)
                if url not in {primary_endpoint, f"{fallback.url}/v1/traces"}:
                    raise AssertionError("exportação tentou sair dos coletores locais de teste")
                started.set()
                if not release.wait(timeout=15):
                    raise AssertionError("exportação ficou bloqueada durante o run")
                result = original_request(transport, method, url, **kwargs)
                connection_errors.append(transport.is_connection_error(result.error))
                return result

            monkeypatch.setattr(RequestsHTTPTransport, "request", observe_request)
            assert telemetry.attach_otlp(get_settings())
            provider = _provider()
            with provider.get_tracer("otlp-outage").start_as_current_span(
                "teste indisponibilidade"
            ):
                pass
            with ThreadPoolExecutor(max_workers=1) as executor:
                flush = executor.submit(provider.force_flush)
                try:
                    assert started.wait(timeout=10)
                    response = client.post(
                        f"/agents/{agent}/runs", data={"message": SECRET_MESSAGE, "stream": "false"}
                    )
                    response.raise_for_status()
                    run = response.json()
                    assert (run["status"], run["content"]) == ("COMPLETED", REPLY)
                    local_trace = client.get(f"/api/v1/runs/{run['run_id']}/trace")
                    assert local_trace.status_code == 200
                    assert local_trace.json()["total_spans"] > 0
                    assert not flush.done()
                finally:
                    release.set()
                flush.result(timeout=15)
            provider.force_flush()
            telemetry.shutdown_otlp()
            assert connection_errors and all(connection_errors)
            assert set(attempted_urls) == {primary_endpoint}
            assert not fallback.paths
    finally:
        release.set()
        telemetry.shutdown_otlp()
        fallback.close()
        get_settings.cache_clear()


def test_otlp_exibe_rejeicao_parcial_sem_reenviar(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import telemetry

    collector = Collector(reject_one=True)
    try:
        monkeypatch.setenv("OTEL_EXPORT_ENABLED", "true")
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", f"{collector.url}/v1/traces")
        get_settings.cache_clear()
        assert telemetry.attach_otlp(get_settings())
        agent = _publish(client, "agent", "otel parcial", {"model_id": "claude-haiku-4-5"})
        reply = client.post(f"/agents/{agent}/runs", data={"message": "teste", "stream": "false"})
        reply.raise_for_status()
        _provider().force_flush()

        health = client.get("/api/v1/operations/otlp-queue").raise_for_status().json()
        received = len(collector.spans())
        batches = len(collector.requests)
        assert batches >= 1
        assert health["status"] == "idle"
        assert health["pending_batches"] == 0
        assert health["partial_batches"] == health["rejected_spans"] == batches
        assert health["accepted_spans"] == received - batches
        assert health["discarded_batches"] == 0
        if received > batches:
            assert health["last_delivery_at"]
        assert collector.url not in str(health)
        telemetry.shutdown_otlp()
        assert telemetry.attach_otlp(get_settings())
        _provider().force_flush()
        assert len(collector.requests) == batches
    finally:
        telemetry.shutdown_otlp()
        collector.close()
        get_settings.cache_clear()


@pytest.mark.parametrize(
    "same_account", [False, True], ids=["outra-conta", "mesma-conta-credencial-nova"]
)
def test_otlp_reenvia_lotes_persistidos_apos_reiniciar_exportador(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, same_account: bool
) -> None:
    from opentelemetry.exporter.http.transport._requests import RequestsHTTPTransport
    from sqlalchemy import func, insert, select, update

    from app import telemetry
    from app.db import get_engine
    from app.models.otlp_batch import OtlpBatch

    agent = _publish(
        client, "agent", f"otel retomada {same_account}", {"model_id": "claude-haiku-4-5"}
    )
    primary = Collector(listening=False)
    fallback = Collector()
    endpoint = f"{primary.url}/v1/traces"
    attempted_urls: list[str] = []
    connection_refusals = 0
    failed_batches: set[str] = set()
    delivered_batches: list[str] = []
    delivered_identities: dict[str, tuple[str, str]] = {}
    unchanged_headers: dict[str, str] = {}
    first_account = "conta-a"
    second_account = first_account if same_account else "conta-b"
    first_credential = "credential-ficticia-original"
    second_credential = "credential-ficticia-substituta"
    credentials = {f"Bearer {first_credential}": "anterior", f"Bearer {second_credential}": "nova"}
    first_headers = f"x-otlp-test-account={first_account},authorization=Bearer%20{first_credential}"
    second_headers = (
        f"x-otlp-test-account={second_account},authorization=Bearer%20{second_credential}"
    )
    original_request = RequestsHTTPTransport.request

    def observe_request(
        transport: RequestsHTTPTransport, method: str, url: str, **kwargs: Any
    ) -> Any:
        nonlocal connection_refusals
        attempted_urls.append(url)
        if url not in {endpoint, f"{fallback.url}/v1/traces"}:
            raise AssertionError("exportação tentou sair dos coletores locais de teste")
        headers = kwargs["headers"]
        if same_account:
            # Ignora apenas o valor que trocamos e a chave derivada de cada lote.
            observed = {
                name: value
                for name, value in headers.items()
                if name not in {"authorization", "idempotency-key"}
            }
            if unchanged_headers and observed != unchanged_headers:
                pytest.fail("outros cabeçalhos mudaram na rotação")
            unchanged_headers.update(observed)
        credential = credentials.get(headers.get("authorization"))
        if credential is None:
            pytest.fail("coletor recebeu credencial diferente das duas configuradas no teste")
        result = original_request(transport, method, url, **kwargs)
        batch_id = headers["idempotency-key"]
        if url == endpoint and transport.is_connection_error(result.error):
            connection_refusals += 1
            failed_batches.add(batch_id)
        elif url == endpoint and result.status_code == 200:
            delivered_batches.append(batch_id)
            delivered_identities[batch_id] = (headers["x-otlp-test-account"], credential)
        return result

    def run_trace_id(message: str) -> str:
        response = client.post(
            f"/agents/{agent}/runs", data={"message": message, "stream": "false"}
        )
        response.raise_for_status()
        run = response.json()
        assert (run["status"], run["content"]) == ("COMPLETED", REPLY)
        local_trace = client.get(f"/api/v1/runs/{run['run_id']}/trace")
        local_trace.raise_for_status()
        assert local_trace.json()["total_spans"] > 0
        return str(local_trace.json()["trace_id"])

    try:
        _configure_collectors(monkeypatch, primary.url, fallback)
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", first_headers)
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_TIMEOUT", "2")
        monkeypatch.setenv("OTEL_EXPORT_ENABLED", "true")
        monkeypatch.setenv("OTEL_EXPORT_CONTENT", "true")
        monkeypatch.setenv("SYNTHETIC_REGRESSION_API_KEY", TEST_KEY)
        get_settings.cache_clear()
        monkeypatch.setattr(RequestsHTTPTransport, "request", observe_request)
        assert telemetry.attach_otlp(get_settings())
        provider = _provider()

        first = run_trace_id(f"durante a queda, dados de teste {TEST_KEY} {TEST_CPF}")
        provider.force_flush()
        second = run_trace_id("outro run durante a queda")
        provider.force_flush()
        assert connection_refusals > 0
        assert not primary.paths
        telemetry.shutdown_otlp()

        with get_engine().connect() as conn:
            rows = conn.execute(
                select(OtlpBatch.batch_id, OtlpBatch.destination, OtlpBatch.payload).where(
                    OtlpBatch.batch_id.in_(failed_batches)
                )
            ).all()
            original_pending = {
                batch_id: (destination, payload) for batch_id, destination, payload in rows
            }
            queued = b"".join(payload for _, payload in original_pending.values() if payload)
        assert original_pending and all(
            len(destination) == 64 for destination, _ in original_pending.values()
        )
        assert all(
            first_credential not in destination for destination, _ in original_pending.values()
        )
        assert first_credential.encode() not in queued
        assert bytes.fromhex(first) in queued and bytes.fromhex(second) in queued
        assert TEST_KEY.encode() not in queued and TEST_CPF.encode() not in queued

        health = client.get("/api/v1/operations/otlp-queue").raise_for_status().json()
        assert health["status"] == "pending"
        assert health["pending_batches"] == len(failed_batches)
        previously_isolated = health["isolated_batches"]
        baseline_isolated_at = health["oldest_isolated_at"]
        oldest_pending_at = health["oldest_pending_at"]
        assert oldest_pending_at
        expected_isolated_at = (
            min(baseline_isolated_at, oldest_pending_at)
            if baseline_isolated_at
            else oldest_pending_at
        )
        assert health["last_delivery_at"] is None

        if same_account:
            # Mantém endpoint, conta e variável de configuração.
            monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", second_headers)
        else:
            # Trocar o endpoint também mantém os lotes antigos isolados.
            _configure_collectors(monkeypatch, fallback.url, primary)
            assert telemetry.attach_otlp(get_settings())
            time.sleep(1.1)
            telemetry.shutdown_otlp()
            assert not fallback.paths

            _configure_collectors(monkeypatch, primary.url, fallback)
            monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", first_headers)
            monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_HEADERS", second_headers)
        # Torna os lotes antigos elegíveis para que o atraso de retentativa
        # não esconda uma seleção incorreta.
        with get_engine().begin() as conn:
            conn.execute(
                update(OtlpBatch)
                .where(OtlpBatch.batch_id.in_(failed_batches))
                .values(available_at=func.now())
            )
            original_batch, original_payload, original_trace_ids = conn.execute(
                select(OtlpBatch.batch_id, OtlpBatch.payload, OtlpBatch.trace_ids)
                .where(OtlpBatch.batch_id.in_(failed_batches))
                .limit(1)
            ).one()
            legacy_destination = hashlib.sha256(f"True\n{endpoint}".encode()).hexdigest()
            conn.execute(
                insert(OtlpBatch).values(
                    destination=legacy_destination,
                    batch_id=original_batch,
                    payload=original_payload,
                    trace_ids=original_trace_ids,
                )
            )
        primary.start()
        assert telemetry.attach_otlp(get_settings())
        health = client.get("/api/v1/operations/otlp-queue").raise_for_status().json()
        assert health["status"] == "idle"
        assert health["pending_batches"] == 0
        # Os lotes da credencial anterior e a cópia legada aparecem isolados.
        assert health["isolated_batches"] == previously_isolated + len(failed_batches) + 1
        assert health["oldest_pending_at"] is None
        assert health["oldest_isolated_at"] == expected_isolated_at
        assert health["last_delivery_at"] is None
        assert not {"destination", "endpoint", "headers", "credentials"} & health.keys()
        other = run_trace_id("run com a nova credencial no mesmo endpoint")
        provider.force_flush()
        telemetry.shutdown_otlp()
        assert primary.trace_ids() == {other}
        assert set(delivered_identities.values()) == {(second_account, "nova")}
        health = client.get("/api/v1/operations/otlp-queue").raise_for_status().json()
        assert health["pending_batches"] == 0
        assert health["isolated_batches"] == previously_isolated + len(failed_batches) + 1
        assert health["last_delivery_at"]
        with get_engine().connect() as conn:
            pending = conn.execute(
                select(OtlpBatch.batch_id, OtlpBatch.destination, OtlpBatch.payload).where(
                    OtlpBatch.batch_id.in_(failed_batches),
                    OtlpBatch.destination != legacy_destination,
                    OtlpBatch.payload.is_not(None),
                )
            ).all()
        assert {
            batch_id: (destination, payload) for batch_id, destination, payload in pending
        } == original_pending

        if same_account:
            monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", first_headers)
        else:
            # Mesmos cabeçalhos efetivos, agora na variável de traces e em outra ordem.
            monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", second_headers)
            monkeypatch.setenv(
                "OTEL_EXPORTER_OTLP_TRACES_HEADERS",
                f"authorization=Bearer%20{first_credential},x-otlp-test-account={first_account}",
            )
        assert telemetry.attach_otlp(get_settings())
        deadline = time.monotonic() + 10
        while not {first, second} <= primary.trace_ids() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert {first, second} <= primary.trace_ids()

        new = run_trace_id("depois que o coletor voltou")
        provider.force_flush()
        telemetry.shutdown_otlp()
        assert len({first, second, new}) == 3
        assert {first, second, new} <= primary.trace_ids()
        assert telemetry.attach_otlp(get_settings())
        provider.force_flush()
        telemetry.shutdown_otlp()
        spans = [
            (span.trace_id, span.span_id)
            for req in primary.requests
            for resource in req.resource_spans
            for scope in resource.scope_spans
            for span in scope.spans
        ]
        assert len(spans) == len(set(spans))
        assert failed_batches and failed_batches <= set(delivered_batches)
        assert {delivered_identities[batch_id] for batch_id in failed_batches} == {
            (first_account, "anterior")
        }
        health = client.get("/api/v1/operations/otlp-queue").raise_for_status().json()
        assert health["pending_batches"] == 0
        # Um lote já enviado pela nova credencial não entra nas pendências isoladas.
        assert health["isolated_batches"] == previously_isolated + 1
        with get_engine().connect() as conn:
            legacy_payload, legacy_enqueued_at = conn.execute(
                select(OtlpBatch.payload, OtlpBatch.enqueued_at).where(
                    OtlpBatch.destination == legacy_destination,
                    OtlpBatch.batch_id == original_batch,
                )
            ).one()
        assert legacy_payload == original_payload
        assert datetime.fromisoformat(health["oldest_isolated_at"]) == (
            min(datetime.fromisoformat(baseline_isolated_at), legacy_enqueued_at)
            if baseline_isolated_at
            else legacy_enqueued_at
        )
        assert len(delivered_batches) == len(set(delivered_batches))
        assert set(attempted_urls) == {endpoint}
        assert not fallback.paths
    finally:
        telemetry.shutdown_otlp()
        primary.close()
        fallback.close()
        get_settings.cache_clear()


@pytest.mark.parametrize("honor_key", [True, False], ids=["deduplica", "ignora-a-chave"])
def test_otlp_confirmacao_perdida_reusa_chave_e_coletor_controla_duplicacao(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, honor_key: bool
) -> None:
    from sqlalchemy import select

    from app import telemetry
    from app.db import get_engine
    from app.models.otlp_batch import OtlpBatch

    agent = _publish(
        client, "agent", f"otel confirmacao {honor_key}", {"model_id": "claude-haiku-4-5"}
    )
    primary = Collector(lose_first_ack=True, honor_idempotency_key=honor_key)
    fallback = Collector()
    try:
        _configure_collectors(monkeypatch, primary.url, fallback)
        monkeypatch.setenv("OTEL_EXPORT_ENABLED", "true")
        get_settings.cache_clear()
        assert telemetry.attach_otlp(get_settings())
        response = client.post(
            f"/agents/{agent}/runs", data={"message": SECRET_MESSAGE, "stream": "false"}
        )
        response.raise_for_status()
        run = response.json()
        assert (run["status"], run["content"]) == ("COMPLETED", REPLY)
        _provider().force_flush()
        telemetry.shutdown_otlp()

        assert len(primary.requests) == len(primary.attempts) == 1
        key, body = primary.attempts[0]
        assert key
        trace = client.get(f"/api/v1/runs/{run['run_id']}/trace")
        trace.raise_for_status()
        assert primary.trace_ids() == {trace.json()["trace_id"]}
        with get_engine().connect() as conn:
            assert conn.execute(
                select(OtlpBatch.payload).where(OtlpBatch.batch_id == key)
            ).one() == (body,)

        assert telemetry.attach_otlp(get_settings())
        deadline = time.monotonic() + 10
        acknowledged = False
        while time.monotonic() < deadline:
            with get_engine().connect() as conn:
                acknowledged = conn.execute(
                    select(OtlpBatch.payload).where(OtlpBatch.batch_id == key)
                ).one() == (None,)
            if acknowledged:
                break
            time.sleep(0.05)
        telemetry.shutdown_otlp()

        assert acknowledged
        assert primary.attempts == [(key, body), (key, body)]
        assert len(primary.requests) == (1 if honor_key else 2)
        assert not fallback.paths
    finally:
        telemetry.shutdown_otlp()
        primary.close()
        fallback.close()
        get_settings.cache_clear()


def _workflow(client: TestClient, name: str) -> str:
    triagem = _publish(client, "agent", f"{name} triagem", {"model_id": "claude-haiku-4-5"})
    revisao = _publish(client, "agent", f"{name} revisão", {"model_id": "claude-haiku-4-5"})
    steps = [
        {"type": "step", "name": "triagem", "agent_id": triagem},
        {"type": "step", "name": "revisao", "agent_id": revisao},
    ]
    return _publish(client, "workflow", name, {"workflow": {"steps": steps, "history_runs": 2}})


def test_otlp_recusa_preserva_lote_e_dispara_um_aviso_por_hora(
    db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, timedelta

    from opentelemetry.sdk.trace import ReadableSpan
    from sqlalchemy import func, select, update
    from sqlalchemy.orm import Session

    from app import alerts
    from app.db import get_engine
    from app.models.otlp_batch import OtlpBatch, OtlpDeliveryStats
    from app.otlp_queue import PersistentOtlpExporter

    engine = get_engine()
    collector = Collector()
    endpoint = f"{collector.url}/v1/traces"
    sent: list[tuple[str, dict[str, Any], str]] = []

    def force_ready() -> None:
        with engine.begin() as conn:
            conn.execute(
                update(OtlpBatch)
                .where(OtlpBatch.trace_ids.contains([f"{124:032x}"]))
                .values(available_at=func.now())
            )

    def state() -> OtlpBatch:
        with Session(engine) as session:
            batch = session.scalar(
                select(OtlpBatch).where(OtlpBatch.trace_ids.contains([f"{124:032x}"]))
            )
            assert batch is not None
            return batch

    with monkeypatch.context() as patch:
        patch.setenv("OTEL_EXPORT_ENABLED", "true")
        patch.setenv("TRACING_ENABLED", "true")
        patch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", endpoint)
        patch.setenv("OTEL_EXPORTER_OTLP_TRACES_COMPRESSION", "none")
        patch.setattr(alerts, "destinations_for", lambda *_: [object()])
        patch.setattr(
            alerts, "broadcast", lambda _, event, data, message: sent.append((event, data, message))
        )
        get_settings.cache_clear()
        exporter = PersistentOtlpExporter(
            engine, endpoint, include_content=False, destination_key=get_settings().jwt_private_key
        )
        exporter._closed.set()
        try:
            span = ReadableSpan(
                name="fictício",
                context=SpanContext(124, 123, False, TraceFlags(TraceFlags.SAMPLED)),
            )
            exporter.export([span])
            collector.status = 401
            assert not exporter._deliver_one()
            refused = state()
            assert refused.collector_refused and refused.payload
            assert refused.retry_started_at is None

            with Session(engine) as session:
                now = datetime.now(UTC)
                alerts.check_otlp_rejections(session, now)
                alerts.check_otlp_rejections(session, now + timedelta(minutes=59))
                alerts.check_otlp_rejections(session, now + timedelta(hours=1))
            assert len(sent) == 2
            assert all(event == "otlp.rejected" and data == {} for event, data, _ in sent)
            assert all(endpoint not in message for _, _, message in sent)

            collector.status = 503
            force_ready()
            assert not exporter._deliver_one()
            first = state()
            assert not first.collector_refused and first.retry_started_at is not None
            assert first.available_at - first.retry_started_at == timedelta(seconds=5)
            force_ready()
            assert not exporter._deliver_one()
            second = state()
            assert second.available_at - first.available_at >= timedelta(seconds=5)

            collector.status = 200
            force_ready()
            assert exporter._deliver_one()
            done = state()
            assert done.payload is None and done.discard_reason is None
            assert done.batch_id == refused.batch_id
            assert len(collector.requests) == 1
            with Session(engine) as session:
                stats = session.get(OtlpDeliveryStats, done.destination)
                assert stats is not None and stats.discarded_batches == 0

            other = ReadableSpan(
                name="expiração fictícia",
                context=SpanContext(125, 126, False, TraceFlags(TraceFlags.SAMPLED)),
            )
            exporter.export([other])
            collector.status = 500
            with engine.begin() as conn:
                conn.execute(
                    update(OtlpBatch)
                    .where(OtlpBatch.trace_ids.contains([f"{125:032x}"]))
                    .values(retry_started_at=now - timedelta(hours=25))
                )
            assert exporter._deliver_one()
            with Session(engine) as session:
                expired = session.scalar(
                    select(OtlpBatch).where(OtlpBatch.trace_ids.contains([f"{125:032x}"]))
                )
                assert expired is not None and expired.payload is None
                assert expired.discard_reason == "temporary_retry_expired"
        finally:
            exporter.shutdown()
            collector.close()
            get_settings.cache_clear()
    get_settings.cache_clear()


def test_workflow_vai_e_volta_por_csv(client: TestClient) -> None:
    source = _workflow(client, "wf csv origem")
    case = {
        "name": "Troca",
        "input": "Quero trocar o produto",
        "context": ["Comprei semana passada"],
        "checks": [
            {"type": "steps", "steps": ["triagem", "revisao"], "exclusive": True},
            {"type": "text", "kind": "contains", "value": "troca", "step": "triagem"},
            {"type": "text", "kind": "not_empty", "value": ""},
        ],
    }
    created = client.post(f"/api/v1/configs/{source}/eval-cases", json=case)
    assert created.status_code == 201, created.text
    duplicate = client.post(f"/api/v1/configs/{source}/eval-cases", json={**case, "name": "TROCA"})
    assert duplicate.status_code == 409

    exported = client.get(f"/api/v1/configs/{source}/eval-cases/export").content
    target = _workflow(client, "wf csv destino")
    imported = client.post(
        f"/api/v1/configs/{target}/eval-cases/import",
        files={"file": ("casos.csv", exported, "text/csv")},
    )
    assert imported.status_code == 200, imported.text

    def shape(config: str) -> list[Any]:
        return [
            (c["name"], c["input"], c["context"], sorted(map(str, c["checks"])))
            for c in client.get(f"/api/v1/configs/{config}/eval-cases").json()
        ]

    assert shape(source) == shape(target)


def test_planilha_grande_com_tres_erros(client: TestClient) -> None:
    agent = _publish(client, "agent", "planilha grande", {"model_id": "claude-haiku-4-5"})
    lines = ["nome;mensagem;contem;criterio;nota_minima;bloqueio"]
    for i in range(12):
        lines.append(f"Caso {i};Pergunta {i};resposta {i};;;")
    lines[4] = "Caso 3;;resposta 3;;;"  # sem mensagem
    lines[8] = "Caso 7;Pergunta 7;;Curto;;"  # critério curto demais
    lines[11] = "Caso 10;Pergunta 10;;;;regra_que_nao_existe"  # bloqueio inválido
    raw = ("\r\n".join(lines) + "\r\n").encode("cp1252")
    resp = client.post(
        f"/api/v1/configs/{agent}/eval-cases/import",
        files={"file": ("casos.csv", raw, "text/csv")},
    )
    assert resp.status_code == 422
    bad = {r["line"]: r["errors"] for r in resp.json()["rows"] if r["errors"]}
    assert sorted(bad) == [5, 9, 12]
    assert client.get(f"/api/v1/configs/{agent}/eval-cases").json() == []
