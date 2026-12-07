"""Filtra o conteúdo dos traces do Agno antes de gravar no Postgres."""

from dataclasses import replace

from agno.db.postgres import PostgresDb
from agno.tracing.schemas import Span, Trace

from app.privacy import redact_data, redact_text

# O Agno precisa desses identificadores para localizar o trace, autorizar leitura e apagar
# dados de um titular. O conteúdo retornado a quem consulta passa por outro filtro.
# Identificadores usados para busca e exclusão local por titular ou sessão.
_LOOKUP_ATTRIBUTES = {"user.id", "session.id", "agno.user.id", "agno.session.id"}
_ERROR_ATTRIBUTES = {"exception.message", "exception.stacktrace"}


class PrivacyPostgresDb(PostgresDb):
    def upsert_trace(self, trace: Trace) -> None:
        super().upsert_trace(replace(trace, name=redact_text(trace.name, personal=True)))

    def create_spans(self, spans: list[Span]) -> None:
        sanitized = []
        for span in spans:
            attributes = redact_data(
                {
                    key: value
                    for key, value in span.attributes.items()
                    if key not in _LOOKUP_ATTRIBUTES | _ERROR_ATTRIBUTES
                },
                personal=True,
            )
            sanitized.append(
                replace(
                    span,
                    name=redact_text(span.name, personal=True),
                    status_message=None,
                    attributes=attributes,
                )
            )
        super().create_spans(sanitized)
