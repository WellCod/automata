"""Retenção de conversas por instância (ADR-0045, COM-03).

Com `CONVERSATION_RETENTION_DAYS` acima de zero, a rodada diária do poller apaga o que
passou do prazo: sessões do Agno com runs, transcrições e compactações (na ordem do
`delete_session`, como a exclusão do titular), traces com spans, aprovações, resultados
de tool guardados, mensagens de canal e perguntas sem resposta. `agent_run` e `usage_event`
ficam para as métricas e o custo, com `EXPIRED_USER` no lugar do id de quem falou e sem o
conteúdo que o run guardava. A nota da avaliação também fica, sem a pessoa e sem o comentário.
"""

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import Table, delete, func, or_, select, text, update
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.budget import current_period
from app.channels import identity as whatsapp_identity
from app.data_subjects import _affected, agno_table, pseudonym
from app.db import get_engine, one_of
from app.heartbeat import beat
from app.integration_sessions import forget_integration_sessions
from app.models.channel import ChannelConversation, ChannelMessage
from app.models.feedback import RunFeedback
from app.models.integration import IntegrationDelivery
from app.models.knowledge_usage import KnowledgeGap
from app.models.run import AgentRun
from app.models.usage import UsageEvent
from app.otlp_queue import erase_queued_traces
from app.share import subject as share_subject
from app.widget import subject as widget_subject

logger = logging.getLogger(__name__)

# no lugar do id de quem falou, em run e consumo que passaram do prazo
EXPIRED_USER = "retencao-expirada"


def _delete_in(conn: Connection, table: Table | None, column: str, values: list[Any]) -> int:
    """Apaga as linhas com `column` em `values`; tabela do Agno ainda não criada conta zero."""
    if table is None or column not in table.c or not values:
        return 0
    return int(conn.execute(table.delete().where(one_of(table.c[column], values))).rowcount or 0)


def _older(table: Table, column: str, cutoff: datetime) -> Any:
    """Condição de linha anterior ao corte, no formato em que o Agno grava a coluna."""
    # o Agno grava época em segundos nas sessões e ISO 8601 em UTC nos traces
    if str(table.c[column].type).upper().startswith("BIGINT"):
        return table.c[column] < int(cutoff.timestamp())
    return table.c[column] < cutoff.isoformat()


def _expire_eval_content(session: Session, cutoff: datetime, now: datetime) -> dict[str, int]:
    """Remove texto e detalhes de suítes encerradas, preservando resultados e consumo."""
    runs, results = session.execute(
        text("""
            WITH expired_runs AS (
                UPDATE eval_run
                SET cases = '[]'::jsonb, error = NULL, content_expired_at = :now
                WHERE status IN ('completed', 'failed')
                  AND coalesce(finished_at, created_at) < :cutoff
                  AND content_expired_at IS NULL
                RETURNING id
            ),
            expired_results AS (
                UPDATE eval_result
                SET output = NULL, error = NULL, session_id = NULL,
                    tools_called = '[]'::jsonb,
                    case_name = 'Caso ' || (position + 1),
                    checks = coalesce((
                        SELECT jsonb_agg(jsonb_build_object(
                            'type', item->'type', 'passed', item->'passed'
                        ) ORDER BY ordinal)
                        FROM jsonb_array_elements(eval_result.checks)
                        WITH ORDINALITY AS checks(item, ordinal)
                    ), '[]'::jsonb)
                WHERE eval_run_id IN (SELECT id FROM expired_runs)
                RETURNING id
            )
            SELECT (SELECT count(*) FROM expired_runs),
                   (SELECT count(*) FROM expired_results)
        """),
        {"cutoff": cutoff, "now": now},
    ).one()
    return {"eval_runs_expired": runs, "eval_results_expired": results}


def purge(now: datetime, days: int) -> dict[str, int]:
    """Apaga o que passou de `days` dias; devolve quantas linhas saíram ou mudaram."""
    cutoff = now - timedelta(days=days)
    counts: dict[str, int] = {}
    engine = get_engine()
    with engine.begin() as conn:
        sessions = agno_table(conn, "sessions")
        session_ids: list[Any] = []
        if sessions is not None:
            last_activity = func.coalesce(sessions.c.updated_at, sessions.c.created_at)
            session_ids = list(
                conn.scalars(
                    select(sessions.c.session_id).where(last_activity < int(cutoff.timestamp()))
                )
            )
        for key in ("transcripts", "compactions", "runs", "approvals", "tool_results"):
            counts[key] = _delete_in(conn, agno_table(conn, key), "session_id", session_ids)
        counts["sessions"] = _delete_in(conn, sessions, "session_id", session_ids)
        forget_integration_sessions(conn, session_ids)

        traces = agno_table(conn, "traces")
        trace_ids: list[Any] = []
        if traces is not None and "created_at" in traces.c:
            trace_ids = list(
                conn.scalars(select(traces.c.trace_id).where(_older(traces, "created_at", cutoff)))
            )
        counts["otlp_batches"] = erase_queued_traces(conn, trace_ids)
        counts["spans"] = _delete_in(conn, agno_table(conn, "spans"), "trace_id", trace_ids)
        counts["traces"] = _delete_in(conn, traces, "trace_id", trace_ids)

    with Session(engine) as session:
        counts.update(_expire_eval_content(session, cutoff, now))
        counts["agent_runs"] = _affected(
            session.execute(
                update(AgentRun)
                .where(AgentRun.created_at < cutoff, AgentRun.user_id != EXPIRED_USER)
                .values(
                    user_id=EXPIRED_USER,
                    error=None,
                    pending_tools=None,
                    pending_steps=None,
                    review_log=None,
                    screened_tools=None,
                    block_detail=None,
                    observed_detail=None,
                )
            )
        )
        # reação retirada não conta em nada: some; a nota fica, sem a pessoa e sem o texto
        session.execute(
            delete(RunFeedback).where(RunFeedback.created_at < cutoff, RunFeedback.rating.is_(None))
        )
        counts["run_feedback"] = _affected(
            session.execute(
                update(RunFeedback)
                .where(
                    RunFeedback.created_at < cutoff,
                    or_(RunFeedback.rated_by.is_not(None), RunFeedback.comment.is_not(None)),
                )
                .values(rated_by=None, comment=None)
            )
        )
        counts["knowledge_gaps"] = _affected(
            session.execute(delete(KnowledgeGap).where(KnowledgeGap.last_seen_at < cutoff))
        )
        eligible = (
            UsageEvent.created_at < cutoff,
            UsageEvent.period != current_period(now),
            UsageEvent.user_id != EXPIRED_USER,
            ~UsageEvent.user_id.startswith("apagado:"),
        )
        subjects = session.scalars(select(UsageEvent.user_id).where(*eligible).distinct()).all()
        # a entrega de webhook cita a conversa; nem a que ainda espera passa do prazo
        counts["integration_deliveries"] = _affected(
            session.execute(
                delete(IntegrationDelivery).where(IntegrationDelivery.created_at < cutoff)
            )
        )
        counts["usage_events"] = 0
        for subject in subjects:
            counts["usage_events"] += _affected(
                session.execute(
                    update(UsageEvent)
                    .where(*eligible, UsageEvent.user_id == subject)
                    .values(user_id=pseudonym(subject))
                )
            )
        # a chave da pessoa só serve ao teto do mês corrente (ADR-0065); à parte do laço acima
        # porque o consumo de titular excluído já está com pseudônimo e também a perde
        session.execute(
            update(UsageEvent)
            .where(
                UsageEvent.person_key.is_not(None),
                UsageEvent.created_at < cutoff,
                UsageEvent.period != current_period(now),
            )
            .values(person_key=None)
        )
        # a conversa do visitante do link de teste já saiu acima, com as sessões
        counts["share_visitors"] = share_subject.expire(session, cutoff)
        counts["widget_visitors"] = widget_subject.expire(session, cutoff)
        counts["channel_messages"] = _affected(
            session.execute(delete(ChannelMessage).where(ChannelMessage.created_at < cutoff))
        )
        # conversa sem mensagem e parada há mais que o prazo some junto com o número
        has_no_messages = (
            ~select(ChannelMessage.id)
            .where(ChannelMessage.conversation_id == ChannelConversation.id)
            .exists()
        )
        counts["channel_conversations"] = _affected(
            session.execute(
                delete(ChannelConversation).where(
                    ChannelConversation.last_message_at < cutoff, has_no_messages
                )
            )
        )
        # depois das conversas: a que saiu agora deixa de segurar a ligação
        whatsapp_identity.expire(session, cutoff)
        session.commit()
    return counts


_last_run: date | None = None


def check_retention(session: Session, now: datetime) -> None:
    """Checagem da rodada do poller de avisos (`alerts.poll_once`)."""
    purge_daily(now)


def purge_daily(now: datetime | None = None) -> dict[str, int]:
    """Uma vez por dia em cada processo; os DELETE são idempotentes entre réplicas."""
    global _last_run
    from app.settings import get_settings

    days = get_settings().conversation_retention_days
    now = now or datetime.now(UTC)
    if days <= 0 or _last_run == now.date():
        return {}
    try:
        counts = purge(now, days)
    except Exception:
        beat("retention", succeeded=False)
        raise
    _last_run = now.date()
    beat("retention")
    if any(counts.values()):
        logger.info("retenção de conversas aplicada", extra={"days": days, **counts})
    return counts
