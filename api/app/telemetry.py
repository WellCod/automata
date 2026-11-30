"""Traces por OTLP (ADR-0043): os mesmos spans que o AgentOS grava no banco, para a
ferramenta de observabilidade da empresa.

O provider do OpenTelemetry é global e é criado pelo AgentOS no construtor. Aqui só
entra mais um processador, uma vez por processo. Sem `OTEL_EXPORT_CONTENT`, o span sai
sem o texto da conversa e sem o id do usuário final.
"""

import hmac
import logging
import os
import secrets
import threading
from collections.abc import Mapping, Sequence
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import SpanContext, Status

from app.db import get_engine
from app.otlp_queue import PersistentOtlpExporter
from app.privacy import redact_data, redact_text
from app.settings import Settings

logger = logging.getLogger(__name__)

_OPERATIONAL_ATTRIBUTES = {
    "agno.agent.id",
    "agno.team.id",
    "agno.workflow.id",
    "agno.run.id",
    "openinference.span.kind",
    "llm.model_name",
    "llm.provider",
    "llm.token_count.prompt",
    "llm.token_count.completion",
    "llm.token_count.total",
    "session.id",
}

_lock = threading.Lock()
_attached = False
_processor: BatchSpanProcessor | None = None
_session_digest_key = secrets.token_bytes(32)


def _export_attributes(
    attributes: Mapping[str, Any] | None, *, include_content: bool
) -> dict[str, Any]:
    kept = {
        key: value
        for key, value in (attributes or {}).items()
        if key not in ("user.id", "agno.user.id", "agno.session.id")
        and (include_content or key in _OPERATIONAL_ATTRIBUTES)
    }
    # Uma chave por processo permite juntar os spans sem enviar um hash previsível
    # de telefones ou e-mails usados como identificadores de sessão.
    if isinstance(session_id := kept.get("session.id"), str):
        kept["session.id"] = hmac.digest(_session_digest_key, session_id.encode(), "sha256").hex()[
            :16
        ]
    return redact_data(kept, personal=True)  # type: ignore[no-any-return]


def _events_without_content(events: Sequence[Event]) -> list[Event]:
    # exceção fica com o tipo; a mensagem pode trazer o texto que falhou
    kept: list[Event] = []
    for event in events:
        event_attributes = event.attributes or {}
        if event.name == "exception":
            kept.append(
                Event(
                    "exception",
                    {
                        "exception.type": redact_text(
                            str(event_attributes.get("exception.type", "")), personal=True
                        )
                    },
                    event.timestamp,
                )
            )
    return kept


class FilteringExporter(SpanExporter):
    """Troca o recurso pelo da instância e tira o conteúdo antes de exportar."""

    def __init__(self, inner: SpanExporter, resource: Resource, include_content: bool) -> None:
        self._inner = inner
        self._resource = resource
        self._include_content = include_content

    def _rewrite(self, span: ReadableSpan) -> ReadableSpan:
        """Cópia do span com o recurso da instância e, sem conteúdo ligado, sem a conversa."""
        context = span.context
        if context is not None and context.trace_state:
            # O protobuf também inclui o tracestate recebido, que pode trazer valores livres.
            context = SpanContext(
                context.trace_id, context.span_id, context.is_remote, context.trace_flags
            )
        return ReadableSpan(
            name=redact_text(span.name, personal=True),
            context=context,
            parent=span.parent,
            resource=self._resource,
            attributes=_export_attributes(span.attributes, include_content=self._include_content),
            events=_events_without_content(span.events),
            links=(),
            kind=span.kind,
            # o instrumentador põe str(exceção) na descrição, com o texto que falhou
            status=Status(span.status.status_code),
            start_time=span.start_time,
            end_time=span.end_time,
        )

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        return self._inner.export([self._rewrite(span) for span in spans])

    def shutdown(self) -> None:
        self._inner.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self._inner.force_flush(timeout_millis)


def attach_otlp(settings: Settings, exporter: SpanExporter | None = None) -> bool:
    """Liga a exportação; devolve se o processador entrou agora."""
    global _attached, _processor
    if not settings.otel_export_enabled:
        return False
    if not settings.tracing_enabled:
        logger.warning("OTEL_EXPORT_ENABLED sem TRACING_ENABLED: não há spans para exportar")
        return False
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    if not endpoint and (base := os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")):
        endpoint = f"{base.removesuffix('/')}/v1/traces"
    if exporter is None and not endpoint:
        logger.warning("OTEL_EXPORT_ENABLED sem endpoint OTLP configurado")
        return False
    provider = trace.get_tracer_provider()
    if not isinstance(provider, TracerProvider):
        logger.warning("tracing do AgentOS não configurado; exportação OTLP desligada")
        return False
    with _lock:
        if _attached:
            return False
        resource = Resource(
            {"service.name": redact_text(settings.otel_service_name, personal=True)}
        )
        if exporter is None:
            assert endpoint
            exporter = PersistentOtlpExporter(
                get_engine(), endpoint, include_content=settings.otel_export_content
            )
        processor = BatchSpanProcessor(
            FilteringExporter(exporter, resource, settings.otel_export_content)
        )
        provider.add_span_processor(processor)
        _processor = processor
        _attached = True
    logger.info(
        "exportação OTLP ligada",
        extra={"service": settings.otel_service_name, "content": settings.otel_export_content},
    )
    return True


def shutdown_otlp() -> None:
    """Esvazia e desliga o processador; o provider segue gravando no banco."""
    global _attached, _processor
    with _lock:
        if _processor is not None:
            _processor.shutdown()  # type: ignore[no-untyped-call]
        _processor = None
        _attached = False
