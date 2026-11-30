"""Persiste o protobuf filtrado até o coletor confirmar a entrega."""

import hashlib
import logging
import threading
from collections.abc import Sequence
from datetime import timedelta

from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.otlp_batch import OtlpBatch

logger = logging.getLogger(__name__)
_RETRY_DELAY = timedelta(seconds=5)


class PersistentOtlpExporter(SpanExporter):
    def __init__(self, engine: Engine, endpoint: str, *, include_content: bool) -> None:
        self._engine = engine
        # Não guardar a URL (que pode conter credenciais) nem entregar lotes se
        # o destino ou a política de conteúdo mudar.
        self._destination = hashlib.sha256(f"{include_content}\n{endpoint}".encode()).hexdigest()
        self._exporter = OTLPSpanExporter(endpoint=endpoint)
        self._closed = threading.Event()
        self._delivery_lock = threading.Lock()
        self._worker = threading.Thread(target=self._retry, name="otlp-outbox", daemon=True)
        self._worker.start()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        payload = encode_spans(spans).SerializeToString(deterministic=True)
        batch_id = hashlib.sha256(payload).hexdigest()
        try:
            with self._engine.begin() as conn:
                conn.execute(
                    insert(OtlpBatch)
                    .values(destination=self._destination, batch_id=batch_id, payload=payload)
                    .on_conflict_do_nothing()
                )
        except SQLAlchemyError:
            logger.error("não foi possível gravar o lote OTLP")
            return SpanExportResult.FAILURE
        self._drain()
        return SpanExportResult.SUCCESS

    def _send(self, batch_id: str, payload: bytes) -> bool:
        # Adaptador para o SDK fixado no lockfile. Reaproveita TLS, compressão e
        # cabeçalhos configurados, fazendo uma tentativa por vez e sem redirects.
        client = self._exporter._client
        result = client._transport.request(
            "POST",
            client._endpoint,
            headers={**client._headers, "idempotency-key": batch_id},
            timeout=client._timeout,
            data=client._compress(payload),
        )
        return result.status_code is not None and 200 <= result.status_code < 300

    def _deliver_one(self) -> bool:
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
            if self._send(batch.batch_id, batch.payload):
                # Conserva só o identificador para deduplicar novas inclusões.
                batch.payload = None
                return True
            now = session.scalar(select(func.now()))
            assert now is not None
            batch.available_at = now + _RETRY_DELAY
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
