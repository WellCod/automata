"""Aplica as proteções de sessões e traces no armazenamento do Agno."""

from dataclasses import replace
from typing import Any

from agno.db.base import SessionType
from agno.db.postgres import PostgresDb
from agno.session import Session
from agno.tracing.schemas import Span, Trace

from app.integration_sessions import check_integration_session
from app.privacy import redact_data, redact_text

# O Agno precisa desses identificadores para localizar o trace, autorizar leitura e apagar
# dados de um titular. O conteúdo retornado a quem consulta passa por outro filtro.
# Identificadores usados para busca e exclusão local por titular ou sessão.
_LOOKUP_ATTRIBUTES = {"user.id", "session.id", "agno.user.id", "agno.session.id"}
_ERROR_ATTRIBUTES = {"exception.message", "exception.stacktrace"}


class PrivacyPostgresDb(PostgresDb):
    def get_session(
        self,
        session_id: str,
        session_type: SessionType | None = None,
        user_id: str | None = None,
        deserialize: bool | None = True,
        runs_limit: int | None = None,
    ) -> Session | dict[str, Any] | None:
        check_integration_session(session_id)
        return super().get_session(session_id, session_type, user_id, deserialize, runs_limit)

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
