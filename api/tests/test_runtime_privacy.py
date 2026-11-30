import json
import logging
from datetime import UTC, datetime
from typing import Any

import pytest
from agno.db.postgres import PostgresDb
from agno.tracing.schemas import Span
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter
from opentelemetry.trace import Link, SpanContext, Status, StatusCode, TraceFlags, TraceState

from app.logging_config import JsonFormatter
from app.privacy import EXECUTION_ERROR, REDACTED, redact_text
from app.runtime_privacy import RuntimePrivacyMiddleware
from app.telemetry import FilteringExporter
from app.trace_storage import PrivacyPostgresDb

CREDENTIAL = "test-credential-only-123456"
EMAIL = "pessoa@exemplo.test"


def test_logs_filtram_mensagem_extras_e_texto_de_excecao(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAMPLE_API_KEY", CREDENTIAL)
    error = RuntimeError(f"Falha para {EMAIL} com {CREDENTIAL}")
    record = logging.LogRecord(
        "app.test", logging.ERROR, __file__, 1, "Pedido de %s", (EMAIL,), (type(error), error, None)
    )
    record.provider = {"authorization": CREDENTIAL, "account": EMAIL}  # type: ignore[attr-defined]
    record.error = "texto livre do provedor"  # type: ignore[attr-defined]
    formatted = JsonFormatter().format(record)
    data = json.loads(formatted)
    assert data["error_type"] == "RuntimeError"
    assert data["provider"]["authorization"] == REDACTED
    assert EMAIL not in formatted and CREDENTIAL not in formatted
    assert "texto livre do provedor" not in formatted


def test_json_de_texto_preserva_a_sintaxe_ao_redigir_credencial() -> None:
    result = redact_text(json.dumps({"api_key": CREDENTIAL, "status": "ok"}))
    assert json.loads(result) == {"api_key": REDACTED, "status": "ok"}


@pytest.mark.parametrize("include_content", [True, False])
def test_otlp_filtra_links_status_e_campos_novos(
    monkeypatch: pytest.MonkeyPatch, include_content: bool
) -> None:
    monkeypatch.setenv("EXAMPLE_API_KEY", CREDENTIAL)
    exporter = FilteringExporter(SpanExporter(), Resource({}), include_content)
    context = SpanContext(1, 1, False, TraceFlags(1), TraceState())
    span = exporter._rewrite(
        ReadableSpan(
            name=f"execução {CREDENTIAL}",
            attributes={
                "agno.run.id": "run-ok",
                "session.id": EMAIL,
                "input.value": f"texto de teste {EMAIL} {CREDENTIAL}",
                "unknown.provider.field": "campo novo",
            },
            links=[Link(context, {"internal": CREDENTIAL})],
            status=Status(StatusCode.ERROR, CREDENTIAL),
        )
    )
    assert span.attributes["agno.run.id"] == "run-ok"  # type: ignore[index]
    assert not span.links and span.status.description is None
    assert EMAIL not in repr(span.attributes) and CREDENTIAL not in repr(span.attributes)
    assert CREDENTIAL not in span.name
    assert ("input.value" in (span.attributes or {})) is include_content
    assert ("unknown.provider.field" in (span.attributes or {})) is include_content


def test_postgres_filtra_o_span_antes_de_chamar_o_sdk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXAMPLE_API_KEY", CREDENTIAL)
    seen = []
    monkeypatch.setattr(PostgresDb, "create_spans", lambda self, spans: seen.extend(spans))
    db = PrivacyPostgresDb.__new__(PrivacyPostgresDb)
    now = datetime.now(UTC)
    db.create_spans(
        [
            Span(
                span_id="1",
                trace_id="2",
                parent_span_id=None,
                name=EMAIL,
                span_kind="INTERNAL",
                status_code="ERROR",
                status_message=CREDENTIAL,
                start_time=now,
                end_time=now,
                duration_ms=0,
                attributes={"tool.parameters": CREDENTIAL, "user.id": EMAIL},
                created_at=now,
            )
        ]
    )
    assert seen[0].status_message is None
    assert EMAIL not in repr(seen) and CREDENTIAL not in repr(seen)


def _frame(name: str, **payload: Any) -> bytes:
    return f"event: {name}\r\ndata: {json.dumps(payload)}\r\n\r\n".encode()


@pytest.mark.parametrize("kind", ["Run", "TeamRun"])
def test_sse_segura_emitindo_apenas_resposta_final_revisada(
    kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EXAMPLE_API_KEY", CREDENTIAL)
    app = FastAPI()
    app.add_middleware(RuntimePrivacyMiddleware)

    @app.get("/agents/test/runs")
    def stream() -> StreamingResponse:
        data = b"".join(
            (
                _frame(kind + "Content", content=CREDENTIAL[:12]),
                _frame(kind + "Content", content=CREDENTIAL[12:]),
                _frame(kind + "ReasoningContentDelta", content="rascunho privado"),
                _frame(
                    kind + "Completed",
                    run_id="run-1",
                    content=f"Resposta final {CREDENTIAL}",
                    reasoning_content="diagnóstico privado",
                ),
                _frame(kind + "Error", content=f"Detalhe interno {EMAIL}"),
            )
        )
        return StreamingResponse(
            (data[index : index + 11] for index in range(0, len(data), 11)),
            media_type="text/event-stream",
        )

    payload = TestClient(app).get("/agents/test/runs").text
    assert CREDENTIAL not in payload and CREDENTIAL[:12] not in payload
    assert "privado" not in payload and EMAIL not in payload
    assert payload.count(f"event: {kind}Content\n") == 1
    assert f"Resposta final {REDACTED}" in payload
    assert EXECUTION_ERROR in payload


def test_sse_cancelada_omite_o_texto_de_run_completed() -> None:
    app = FastAPI()
    app.add_middleware(RuntimePrivacyMiddleware)

    @app.get("/agents/test/runs")
    def stream() -> StreamingResponse:
        return StreamingResponse(
            iter(
                (
                    _frame("RunCancelled", run_id="r1"),
                    _frame("RunCompleted", run_id="r1", content="resposta parcial"),
                    _frame("RunPaused", run_id="r2", content="texto antes da aprovação"),
                    _frame("RunContinued", run_id="r2"),
                    _frame("RunCompleted", run_id="r2", content="outra resposta válida"),
                )
            ),
            media_type="text/event-stream",
        )

    payload = TestClient(app).get("/agents/test/runs").text
    assert "RunCancelled" in payload
    assert "resposta parcial" not in payload
    assert "texto antes da aprovação" not in payload
    assert "outra resposta válida" in payload
