"""Persiste o protobuf filtrado até o coletor confirmar a entrega."""

import hashlib
import hmac
import json
import logging
import os
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from enum import Enum

from google.protobuf.message import DecodeError  # type: ignore[import-untyped]
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.exporter.otlp.proto.http._common import _resolve_headers
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
    ExportTraceServiceResponse,
)
from opentelemetry.sdk.environment_variables import OTEL_EXPORTER_OTLP_TRACES_HEADERS
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from sqlalchemy import Connection, Engine, String, cast, delete, func, select
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.otlp_batch import OtlpBatch, OtlpDeliveryStats, OtlpErasedTrace

logger = logging.getLogger(__name__)
_RETRY_TTL = timedelta(hours=24)
_REFUSED_RETRY_DELAY = timedelta(minutes=5)
# Serializa a revogação com a entrada de novos lotes, sem bloquear outros INSERTs.
_ERASE_LOCK = 0x4F544C50


_RETRYABLE_STATUS = {429, 500, 502, 503, 504}
_REFUSED_STATUS = {401, 403, 404}
_MAX_RESPONSE_BYTES = 4 * 1024 * 1024


def otlp_endpoint() -> str | None:
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    if not endpoint and (base := os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")):
        endpoint = f"{base.removesuffix('/')}/v1/traces"
    return endpoint or None


def _configured_headers() -> dict[str, str]:
    headers = _resolve_headers(None, OTEL_EXPORTER_OTLP_TRACES_HEADERS)
    return {
        name.lower(): value for name, value in headers.items() if name.lower() != "idempotency-key"
    }


def otlp_destination(
    endpoint: str,
    include_content: bool,
    destination_key: str,
    *,
    headers: Mapping[str, str] | None = None,
) -> str:
    """Identifica endpoint, conta e política sem persistir credenciais."""
    # Uma URL pode servir várias contas. A fila e o painel usam os cabeçalhos
    # resolvidos pelo SDK sem gravar a URL, os valores ou a chave do HMAC.
    payload = json.dumps(
        [
            "automata:otlp-destination:v2",
            endpoint,
            include_content,
            dict(headers) if headers is not None else _configured_headers(),
        ],
        sort_keys=True,
        separators=(",", ":"),
    )
    return hmac.new(destination_key.encode(), payload.encode(), hashlib.sha256).hexdigest()


class RetryKind(Enum):
    temporary = "temporary"
    refused = "refused"


@dataclass(frozen=True)
class DeliveryResult:
    accepted_spans: int = 0
    rejected_spans: int = 0
    partial: bool = False
    discarded: bool = False


def erase_queued_traces(conn: Connection, trace_ids: Sequence[str]) -> int:
    if not trace_ids:
        return 0
    conn.execute(select(func.pg_advisory_xact_lock(_ERASE_LOCK)))
    conn.execute(
        insert(OtlpErasedTrace)
        .from_select(["trace_id"], select(func.unnest(cast(list(trace_ids), ARRAY(String(32))))))
        .on_conflict_do_nothing()
    )
    removed = conn.execute(delete(OtlpBatch).where(OtlpBatch.trace_ids.overlap(list(trace_ids))))
    return int(removed.rowcount or 0)


class PersistentOtlpExporter(SpanExporter):
    """Grava lotes por destino antes da entrega e preserva a chave de idempotência."""

    def __init__(
        self, engine: Engine, endpoint: str, *, include_content: bool, destination_key: str
    ) -> None:
        self._engine = engine
        headers = _configured_headers()
        self._exporter = OTLPSpanExporter(endpoint=endpoint, headers=headers)
        client = self._exporter._client
        self._destination = otlp_destination(
            client._endpoint, include_content, destination_key, headers=headers
        )
        self._headers = {name.lower(): value for name, value in client._headers.items()}
        self._closed = threading.Event()
        self._delivery_lock = threading.Lock()
        self._worker = threading.Thread(target=self._retry, name="otlp-outbox", daemon=True)
        self._worker.start()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        # Separa por trace para excluir um lote sem afetar traces de outros titulares.
        by_trace: dict[str, list[ReadableSpan]] = {}
        for span in spans:
            if span.context is not None and span.context.is_valid:
                by_trace.setdefault(f"{span.context.trace_id:032x}", []).append(span)
        if not by_trace:
            return SpanExportResult.SUCCESS
        payloads = {
            trace_id: encode_spans(items).SerializeToString(deterministic=True)
            for trace_id, items in by_trace.items()
        }
        try:
            with self._engine.begin() as conn:
                conn.execute(select(func.pg_advisory_xact_lock_shared(_ERASE_LOCK)))
                revoked = set(
                    conn.scalars(
                        select(OtlpErasedTrace.trace_id).where(
                            OtlpErasedTrace.trace_id.in_(payloads)
                        )
                    )
                )
                rows = [
                    {
                        "destination": self._destination,
                        "batch_id": hashlib.sha256(payload).hexdigest(),
                        "payload": payload,
                        "trace_ids": [trace_id],
                    }
                    for trace_id, payload in payloads.items()
                    if trace_id not in revoked
                ]
                if rows:
                    conn.execute(insert(OtlpBatch).on_conflict_do_nothing(), rows)
        except SQLAlchemyError:
            logger.error("não foi possível gravar o lote OTLP")
            return SpanExportResult.FAILURE
        self._drain()
        return SpanExportResult.SUCCESS

    def _send(self, batch_id: str, payload: bytes) -> DeliveryResult | RetryKind:
        # Adaptador para o SDK fixado no lockfile. Reaproveita TLS, compressão e
        # cabeçalhos configurados, fazendo uma tentativa por vez e sem redirects.
        client = self._exporter._client
        result = client._transport.request(
            "POST",
            client._endpoint,
            headers={**self._headers, "idempotency-key": batch_id},
            timeout=client._timeout,
            data=client._compress(payload),
        )
        if result.status_code is None or result.status_code in _RETRYABLE_STATUS:
            return RetryKind.temporary
        if result.status_code in _REFUSED_STATUS:
            return RetryKind.refused
        if result.status_code != 200:
            return DeliveryResult(discarded=True)
        body = result.content()
        if len(body) > _MAX_RESPONSE_BYTES:
            return DeliveryResult(discarded=True)
        try:
            response = ExportTraceServiceResponse.FromString(body)
            request = ExportTraceServiceRequest.FromString(payload)
        except DecodeError:
            return DeliveryResult(discarded=True)
        span_count = sum(
            len(scope.spans)
            for resource in request.resource_spans
            for scope in resource.scope_spans
        )
        rejected = response.partial_success.rejected_spans
        if not 0 <= rejected <= span_count:
            return DeliveryResult(discarded=True)
        return DeliveryResult(
            accepted_spans=span_count - rejected,
            rejected_spans=rejected,
            partial=response.HasField("partial_success"),
        )

    def _record_delivery(self, session: Session, result: DeliveryResult) -> None:
        stats = OtlpDeliveryStats
        entry = insert(stats).values(
            destination=self._destination,
            accepted_spans=result.accepted_spans,
            rejected_spans=result.rejected_spans,
            partial_batches=int(result.partial),
            discarded_batches=int(result.discarded),
            last_delivery_at=func.now() if result.accepted_spans else None,
        )
        session.execute(
            entry.on_conflict_do_update(
                index_elements=[stats.destination],
                set_={
                    "accepted_spans": stats.accepted_spans + entry.excluded.accepted_spans,
                    "rejected_spans": stats.rejected_spans + entry.excluded.rejected_spans,
                    "partial_batches": stats.partial_batches + entry.excluded.partial_batches,
                    "discarded_batches": stats.discarded_batches + entry.excluded.discarded_batches,
                    "last_delivery_at": func.greatest(
                        entry.excluded.last_delivery_at, stats.last_delivery_at
                    ),
                },
            )
        )

    def _deliver_one(self) -> bool:
        """Entrega um lote exclusivo ou persiste a próxima tentativa no mesmo destino."""
        # A transação mantém o lote exclusivo até confirmar a entrega. Outra
        # réplica pode trabalhar em outros lotes enquanto este está em trânsito.
        with Session(self._engine) as session, session.begin():
            batch = session.scalar(
                select(OtlpBatch)
                .where(
                    OtlpBatch.destination == self._destination,
                    OtlpBatch.payload.is_not(None),
                    OtlpBatch.available_at <= func.now(),
                )
                .order_by(OtlpBatch.available_at, OtlpBatch.batch_id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if batch is None or batch.payload is None:
                return False
            result = self._send(batch.batch_id, batch.payload)
            if isinstance(result, DeliveryResult):
                self._record_delivery(session, result)
                batch.collector_refused = False
                batch.payload = None
                if result.discarded:
                    batch.discard_reason = "invalid_or_permanent"
                return True

            now = session.scalar(select(func.now()))
            assert now is not None
            batch.collector_refused = result is RetryKind.refused
            if batch.collector_refused:
                batch.retry_step = 0
                batch.retry_started_at = None
                batch.available_at = now + _REFUSED_RETRY_DELAY
                return False

            started_at = batch.retry_started_at or now
            expires_at = started_at + _RETRY_TTL
            if now >= expires_at:
                self._record_delivery(session, DeliveryResult(discarded=True))
                batch.discard_reason = "temporary_retry_expired"
                batch.payload = None
                return True

            batch.retry_started_at = started_at
            delay = timedelta(seconds=min(300, 5 * 2 ** min(batch.retry_step, 6)))
            batch.retry_step = min(batch.retry_step + 1, 6)
            batch.available_at = min(expires_at, now + delay)
            return False

    def _drain(self) -> None:
        try:
            with self._delivery_lock:
                for _ in range(16):
                    if self._closed.is_set() or not self._deliver_one():
                        break
        except SQLAlchemyError:
            logger.warning("fila OTLP indisponível")

    def _retry(self) -> None:
        while not self._closed.wait(1):
            self._drain()

    def shutdown(self) -> None:
        self._closed.set()
        self._worker.join()
        with self._delivery_lock:
            self._exporter.shutdown()  # type: ignore[no-untyped-call]
