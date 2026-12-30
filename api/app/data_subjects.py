"""Dados de um titular na instância (ADR-0032): o que há, a cópia e a exclusão.

O titular é o `user_id` do run. As tabelas do Agno ficam no schema `ai`, com os nomes
do próprio `PostgresDb`; tabela que o Agno ainda não criou não tem nada a mostrar.
"""

import gzip
import hashlib
import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Select,
    Table,
    and_,
    case,
    delete,
    exists,
    func,
    inspect,
    or_,
    select,
    update,
)
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, aliased
from sqlalchemy.sql.schema import MetaData

from app import user_sessions
from app.db import get_engine, one_of
from app.models.data_subject import DataSubjectRequest, DataSubjectRequestItem
from app.models.feedback import RunFeedback
from app.models.integration import IntegrationDelivery
from app.models.knowledge_usage import KnowledgeGap
from app.models.run import AgentRun
from app.models.usage import UsageEvent
from app.otlp_queue import erase_queued_traces
from app.privacy import redact_data
from app.settings import get_settings
from app.share import subject as share_subject
from app.widget import subject as widget_subject

logger = logging.getLogger(__name__)

_EXPORT_DIAGNOSTICS = frozenset(
    {
        "spans",
        "pending_tools",
        "pending_steps",
        "review_log",
        "screened_tools",
        "observed_detail",
        "tools",
        "tool_calls",
        "tool_args",
        "tool_results",
        "error",
    }
)
_EXPORT_OMIT = frozenset({"status_message", "exception.message", "exception.stacktrace"})

EXPORT_TTL = timedelta(days=7)
AGNO_SCHEMA = "ai"
_SESSION_HISTORY = frozenset({"sessions", "runs", "approvals", "tool_results", "traces", "jobs"})
# tabelas do Agno com a coluna user_id, pela chave do nome no PostgresDb
AGNO_BY_USER: dict[str, str] = {
    "sessions": "session_table_name",
    "runs": "runs_table_name",
    "memories": "memory_table_name",
    "approvals": "approvals_table_name",
    "tool_results": "tool_results_table_name",
    "traces": "trace_table_name",
    "jobs": "job_table_name",
    "eval_runs": "eval_table_name",
    "learnings": "learnings_table_name",
    "goals": "goals_table_name",
    "metrics": "metrics_table_name",
    # métricas diárias por usuário do Agno 3.2 (painel do AgentOS): também são do titular
    "aggregate_metrics": "aggregate_metrics_table_name",
    "component_metrics": "component_metrics_table_name",
}


def subject_hash(user_id: str) -> str:
    return hashlib.sha256(user_id.encode()).hexdigest()


def _lock_erase_admission(session: Session, digest: str) -> None:
    # Pedido de exclusão e admissão de mensagem concorrem pelo mesmo titular entre réplicas.
    lock_id = int.from_bytes(bytes.fromhex(digest[:16]), byteorder="big", signed=True)
    session.execute(select(func.pg_advisory_xact_lock(lock_id)))


def _active_erase_items() -> Select[tuple[UUID]]:
    """Ids com exclusão na fila ou rodando; o que já saiu não segura mais ninguém."""
    return (
        select(DataSubjectRequestItem.request_id)
        .join(DataSubjectRequest, DataSubjectRequest.id == DataSubjectRequestItem.request_id)
        .where(
            DataSubjectRequest.kind == "erase",
            DataSubjectRequestItem.status.in_(("pending", "running")),
        )
    )


def erase_in_progress(session: Session, user_id: str) -> bool:
    """Consulta a exclusão sob trava, mantida até o commit ou rollback da admissão."""
    digest = subject_hash(user_id)
    _lock_erase_admission(session, digest)
    active = _active_erase_items().where(DataSubjectRequestItem.subject_hash == digest)
    return bool(session.scalar(select(active.exists())))


def aggregate_export_blocked(session: Session, user_id: str) -> bool:
    """Mantém a trava da integração até registrar a exportação ou recusar o pedido."""
    from app.integration_sessions import split_integration_subject

    if not user_id.startswith("integration:") or split_integration_subject(user_id) is not None:
        return False
    digest = subject_hash(user_id)
    _lock_erase_admission(session, digest)
    active = _active_erase_items().where(
        or_(
            DataSubjectRequestItem.subject_hash == digest,
            # A migração marca os pedidos ativos antigos cuja integração é desconhecida.
            DataSubjectRequestItem.integration_hash.in_((digest, "unknown")),
        ),
    )
    return bool(session.scalar(select(active.exists())))


@lru_cache(maxsize=1)
def agno_table_names() -> dict[str, str]:
    """Nome de cada tabela do Agno, lido do próprio `PostgresDb` para seguir a versão instalada."""
    from agno.db.postgres import PostgresDb

    # o construtor não conecta: serve só para ler os nomes que o Agno usa
    db = PostgresDb(db_engine=get_engine())
    names = {key: getattr(db, attr) for key, attr in AGNO_BY_USER.items()}
    names["spans"] = db.span_table_name
    names["transcripts"] = db.transcripts_table_name
    names["compactions"] = db.compactions_table_name
    return names


def agno_table(conn: Connection, key: str) -> Table | None:
    """Tabela do Agno refletida do banco; None quando o Agno ainda não a criou."""
    name = agno_table_names()[key]
    if not inspect(conn).has_table(name, schema=AGNO_SCHEMA):
        return None
    return Table(name, MetaData(), schema=AGNO_SCHEMA, autoload_with=conn)


def _subject_session_ids(conn: Connection, user_id: str) -> list[Any]:
    """Sessões do titular no Agno.

    Transcrições e compactações não têm `user_id`: são da pessoa por pertencerem a uma
    sessão dela. Consulta, exportação e exclusão usam a mesma lista.
    """
    from app.integration_sessions import bound_integration_session_ids, split_integration_subject

    sessions = agno_table(conn, "sessions")
    integration_subject = split_integration_subject(user_id)
    if integration_subject is not None:
        return bound_integration_session_ids(conn, sessions, *integration_subject)
    if sessions is None:
        return []
    return list(conn.scalars(select(sessions.c.session_id).where(sessions.c.user_id == user_id)))


def _shared_session_ids(
    session: Session, run_filter: ColumnElement[bool], own_session_ids: list[Any]
) -> list[Any]:
    """Conversas de outra pessoa em que o titular falou, como a thread do Slack que ela abriu."""
    own = set(own_session_ids)
    spoken = session.scalars(
        select(AgentRun.session_id).where(run_filter, AgentRun.session_id.is_not(None)).distinct()
    )
    return [session_id for session_id in spoken if session_id not in own]


def _subject_lookup(
    key: str, user_id: str, session_ids: list[Any], *, by_binding: bool
) -> tuple[str, list[Any]]:
    if key in {"transcripts", "compactions"} or (by_binding and key in _SESSION_HISTORY):
        return "session_id", session_ids
    return "user_id", [user_id]


def _run_subject_filter(user_id: str, session_ids: list[Any]) -> ColumnElement[bool]:
    from app.integration_sessions import split_integration_subject

    integration_subject = split_integration_subject(user_id)
    if integration_subject is not None:
        actor, _ = integration_subject
        return and_(AgentRun.user_id == actor, one_of(AgentRun.session_id, session_ids))
    return AgentRun.user_id == user_id


def _gap_subject_filter(user_id: str, session_ids: list[Any]) -> ColumnElement[bool]:
    """Perguntas sem resposta do titular, achadas como os runs dele."""
    from app.integration_sessions import split_integration_subject

    integration_subject = split_integration_subject(user_id)
    if integration_subject is not None:
        actor, _ = integration_subject
        return and_(KnowledgeGap.user_id == actor, one_of(KnowledgeGap.session_id, session_ids))
    return KnowledgeGap.user_id == user_id


def _count_in(conn: Connection, table: Table | None, column: str, values: list[Any]) -> int:
    """Linhas com `column` em `values`; tabela ou coluna ausente, ou lista vazia, conta zero."""
    if table is None or column not in table.c or not values:
        return 0
    return int(conn.scalar(select(func.count()).where(one_of(table.c[column], values))) or 0)


def _usage_subject_filter(
    user_id: str, run_filter: ColumnElement[bool], *, by_binding: bool
) -> ColumnElement[bool]:
    direct = UsageEvent.user_id == user_id
    if by_binding:
        return or_(direct, UsageEvent.run_id.in_(select(AgentRun.run_id).where(run_filter)))
    return direct


def inventory(user_id: str) -> dict[str, int]:
    """Quantas linhas de cada lugar são do titular."""
    from app.feedback import subject_filter as feedback_filter
    from app.integration_sessions import split_integration_subject

    counts: dict[str, int] = {}
    engine = get_engine().execution_options(isolation_level="REPEATABLE READ")
    with engine.connect() as conn, Session(bind=conn) as session:
        session_ids = _subject_session_ids(conn, user_id)
        by_binding = split_integration_subject(user_id) is not None
        for key in (*AGNO_BY_USER, "transcripts", "compactions"):
            lookup = _subject_lookup(key, user_id, session_ids, by_binding=by_binding)
            counts[key] = _count_in(conn, agno_table(conn, key), *lookup)
        run_filter = _run_subject_filter(user_id, session_ids)
        counts["agent_runs"] = int(session.scalar(select(func.count()).where(run_filter)) or 0)
        usage_filter = _usage_subject_filter(user_id, run_filter, by_binding=by_binding)
        counts["usage_events"] = int(session.scalar(select(func.count()).where(usage_filter)) or 0)
        counts["run_feedback"] = int(
            session.scalar(select(func.count()).where(feedback_filter(user_id, run_filter))) or 0
        )
        gap_filter = _gap_subject_filter(user_id, session_ids)
        counts["knowledge_gaps"] = int(session.scalar(select(func.count()).where(gap_filter)) or 0)
        from app.channels import subject as channel_subject

        counts["channel_messages"] = channel_subject.count(session, user_id)
        counts["share_visitors"] = share_subject.count(session, user_id)
        counts["widget_visitors"] = widget_subject.count(session, user_id)
        account_id = _account_id(user_id)
        counts["user_sessions"] = (
            len(user_sessions.export(session, account_id)) if account_id else 0
        )
    return counts


def _rows(
    conn: Connection, table: Table | None, column: str, values: list[Any]
) -> list[dict[str, Any]]:
    """Linhas inteiras com `column` em `values`, como dicionário."""
    if table is None or column not in table.c or not values:
        return []
    return [
        dict(row._mapping)
        for row in conn.execute(select(table).where(one_of(table.c[column], values)))
    ]


def _decisions_for(user_id: str, review_log: list[Any] | None) -> list[dict[str, Any]] | None:
    """Decisões humanas do run sem o id de quem decidiu, que é dado de outra pessoa.

    Serve também ao arquivo gerado antes desta regra; o já filtrado passa sem mudança.
    """
    if review_log is None:
        return None
    return [
        {
            **{key: value for key, value in entry.items() if key != "by"},
            "mine": entry["by"] == user_id if "by" in entry else bool(entry.get("mine")),
        }
        for entry in review_log
        if isinstance(entry, dict)
    ]


def build_export(user_id: str) -> dict[str, Any]:
    """Tudo o que a instância guarda do titular, no formato das tabelas."""
    from app.feedback import subject_filter as feedback_filter
    from app.integration_sessions import split_integration_subject

    export_data: dict[str, Any] = {
        "user_id": user_id,
        "generated_at": datetime.now(UTC).isoformat(),
        "agno": {},
    }
    engine = get_engine().execution_options(isolation_level="REPEATABLE READ")
    with engine.connect() as conn, Session(bind=conn) as session:
        session_ids = _subject_session_ids(conn, user_id)
        by_binding = split_integration_subject(user_id) is not None
        for key in (*AGNO_BY_USER, "transcripts", "compactions"):
            lookup = _subject_lookup(key, user_id, session_ids, by_binding=by_binding)
            export_data["agno"][key] = _rows(conn, agno_table(conn, key), *lookup)
        # span não tem user_id: vem pelos traces do titular
        trace_ids = [
            trace["trace_id"] for trace in export_data["agno"]["traces"] if trace.get("trace_id")
        ]
        export_data["agno"]["spans"] = _rows(conn, agno_table(conn, "spans"), "trace_id", trace_ids)
        run_filter = _run_subject_filter(user_id, session_ids)
        usage_filter = _usage_subject_filter(user_id, run_filter, by_binding=by_binding)
        export_data["agent_runs"] = [
            {
                "run_id": run.run_id,
                "agent_config_id": str(run.agent_config_id),
                "session_id": run.session_id,
                "status": run.status,
                "created_at": run.created_at.isoformat(),
                "review_log": _decisions_for(user_id, run.review_log),
                "screened_tools": run.screened_tools,
                "block_detail": run.block_detail,
                "observed_detail": run.observed_detail,
                "pending_tools": run.pending_tools,
                "pending_steps": run.pending_steps,
                "error": run.error,
            }
            for run in session.scalars(select(AgentRun).where(run_filter))
        ]
        # sem o id de outra pessoa que avaliou a mesma conversa
        export_data["run_feedback"] = [
            {
                "run_id": entry.run_id,
                "rating": entry.rating,
                "reason": entry.reason,
                "comment": entry.comment,
                "mine": entry.own or entry.rated_by == user_id,
                "created_at": entry.created_at.isoformat(),
            }
            for entry in session.scalars(
                select(RunFeedback).where(feedback_filter(user_id, run_filter))
            )
        ]
        export_data["knowledge_gaps"] = [
            {
                "base_id": str(gap.base_id),
                "question": gap.question,
                "times": gap.times,
                "session_id": gap.session_id,
                "created_at": gap.created_at.isoformat(),
                "last_seen_at": gap.last_seen_at.isoformat(),
            }
            for gap in session.scalars(
                select(KnowledgeGap).where(_gap_subject_filter(user_id, session_ids))
            )
        ]
        export_data["usage"] = [
            {"period": period, "events": events, "total_tokens": int(tokens or 0), "cost": cost}
            for period, events, tokens, cost in session.execute(
                select(
                    UsageEvent.period,
                    func.count(),
                    func.sum(UsageEvent.total_tokens),
                    func.sum(UsageEvent.cost),
                )
                .where(usage_filter)
                .group_by(UsageEvent.period)
                .order_by(UsageEvent.period)
            )
        ]
        from app.channels import identity as whatsapp_identity
        from app.channels import subject as channel_subject

        # conversas do WhatsApp, do Slack e do site (ADR-0044)
        export_data["channel_conversations"] = channel_subject.export(session, user_id)
        # telefone e id da Meta da mesma pessoa (ADR-0070)
        export_data["whatsapp_identities"] = whatsapp_identity.export(session, user_id)
        # visitante do link de teste (ADR-0059)
        export_data["share_visitors"] = share_subject.export(session, user_id)
        # sessões do chat do site (ADR-0060)
        export_data["widget_visitors"] = widget_subject.export(session, user_id)
        # onde a conta do painel foi aberta: navegador e rede do IP (ADR-0058)
        account_id = _account_id(user_id)
        export_data["user_sessions"] = (
            user_sessions.export(session, account_id) if account_id else []
        )
    return export_data


def _set_export_state(
    session: Session, export_request: DataSubjectRequest, status: str, error: str | None = None
) -> None:
    """Encerra a exportação sem arquivo: o id em claro sai do pedido junto."""
    export_request.status = status
    export_request.error = error
    export_request.result = None
    export_request.expires_at = None
    export_request.finished_at = datetime.now(UTC)
    for item in export_request.items:
        item.status = status
        item.error = error
        item.subject = None
        item.finished_at = export_request.finished_at
    session.commit()


def sanitized_export_archive(payload: bytes) -> bytes:
    """Filtra o JSON antes de arquivar ou servir, inclusive para arquivos antigos."""
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError("Exportação inválida")
    # pedido com vários ids: um bloco por id, no formato do arquivo de um id só
    for block in (data, *(data.get("subjects") or [])):
        for run in block.get("agent_runs") or []:
            if isinstance(run, dict) and isinstance(run.get("screened_tools"), list):
                run["screened_tools"] = [
                    {key: value for key, value in screen.items() if key in {"tool", "rule", "at"}}
                    for screen in run["screened_tools"]
                    if isinstance(screen, dict)
                ]
            if isinstance(run, dict) and isinstance(run.get("review_log"), list):
                run["review_log"] = _decisions_for(
                    str(block.get("user_id") or ""), run["review_log"]
                )
    safe = redact_data(data, omit=_EXPORT_OMIT, personal_fields=_EXPORT_DIAGNOSTICS)
    return gzip.compress(json.dumps(safe, ensure_ascii=False).encode())


def _export_counts(export_data: dict[str, Any]) -> dict[str, int]:
    """Quantas linhas o arquivo leva de cada lugar."""
    counts = {key: len(rows) for key, rows in export_data["agno"].items()}
    for key in ("agent_runs", "run_feedback", "knowledge_gaps", "user_sessions"):
        counts[key] = len(export_data[key])
    counts["usage_periods"] = len(export_data["usage"])
    return counts


def sum_counts(all_counts: Iterable[dict[str, Any] | None]) -> dict[str, int]:
    """Contagens dos ids de um pedido somadas por categoria."""
    total: dict[str, int] = {}
    for counts in all_counts:
        for key, value in (counts or {}).items():
            total[key] = total.get(key, 0) + int(value or 0)
    return total


def run_export(request_id: UUID) -> None:
    """Background: gera um arquivo com todos os ids do pedido e guarda por 7 dias. Nunca levanta.

    Um id que falha derruba o arquivo inteiro: uma cópia incompleta passaria por completa.
    """
    with Session(get_engine()) as session:
        request = session.get(DataSubjectRequest, request_id, with_for_update=True)
        if request is None:
            return
        user_ids = [item.subject for item in request.items if item.subject is not None]
        if request.status != "pending" or len(user_ids) < len(request.items):
            # a exclusão de um dos ids chegou antes: não há o que exportar (Fase 43)
            if request.status == "pending":
                _set_export_state(session, request, "expired")
            return
        request.status = "running"
        for item in request.items:
            item.status = "running"
        session.commit()
    try:
        blocks = [build_export(user_id) for user_id in user_ids]
        # com um id só, o arquivo continua no formato que o integrador já lê
        export_data = (
            blocks[0]
            if len(blocks) == 1
            else {"generated_at": datetime.now(UTC).isoformat(), "subjects": blocks}
        )
        payload = json.dumps(export_data, ensure_ascii=False, default=str).encode()
        counts_by_hash = {
            subject_hash(user_id): _export_counts(block)
            for user_id, block in zip(user_ids, blocks, strict=True)
        }
        archive = sanitized_export_archive(payload)
        with Session(get_engine()) as session:
            request = session.get(DataSubjectRequest, request_id, with_for_update=True)
            if request is None:
                return
            # só grava se a exclusão não zerou o pedido enquanto o arquivo era montado
            if request.status != "running" or any(item.subject is None for item in request.items):
                if request.status in ("pending", "running"):
                    _set_export_state(session, request, "expired")
                return
            finished_at = datetime.now(UTC)
            for item in request.items:
                item.status = "done"
                item.counts = counts_by_hash.get(item.subject_hash)
                item.finished_at = finished_at
            request.status = "done"
            request.counts = sum_counts(counts_by_hash.values())
            request.result = archive
            request.expires_at = finished_at + EXPORT_TTL
            request.finished_at = finished_at
            session.commit()
        logger.info("exportação do titular pronta", extra={"request_id": str(request_id)})
    except Exception:
        logger.warning("exportação do titular falhou", extra={"request_id": str(request_id)})
        with Session(get_engine()) as session:
            request = session.get(DataSubjectRequest, request_id, with_for_update=True)
            if request is not None and request.status == "running":
                _set_export_state(
                    session, request, "failed", "Não foi possível preparar a exportação."
                )


def purge_expired(session: Session, now: datetime | None = None) -> int:
    """Arquivo vencido sai do banco, e o id em claro com ele."""
    moment = now or datetime.now(UTC)
    expired = session.scalars(
        select(DataSubjectRequest).where(
            DataSubjectRequest.expires_at.is_not(None), DataSubjectRequest.expires_at <= moment
        )
    ).all()
    for request in expired:
        request.result = None
        request.expires_at = None
        request.status = "expired"
        for item in request.items:
            item.subject = None
            item.status = "expired"
    if expired:
        session.commit()
    return len(expired)


def pseudonym(user_id: str) -> str:
    """O id que fica no consumo e nos runs depois da exclusão: conta, mas não identifica."""
    return pseudonym_of_hash(subject_hash(user_id))


def pseudonym_of_hash(digest: str) -> str:
    """O mesmo pseudônimo, a partir do hash que o pedido guarda."""
    return f"apagado:{digest[:16]}"


def _affected(result: Any) -> int:
    """Linhas atingidas por um UPDATE ou DELETE."""
    return int(getattr(result, "rowcount", 0) or 0)


def _delete(conn: Connection, table: Table | None, column: str, values: list[Any]) -> int:
    """Apaga as linhas com `column` em `values`; tabela ou coluna ausente conta zero."""
    if table is None or column not in table.c or not values:
        return 0
    return int(conn.execute(table.delete().where(one_of(table.c[column], values))).rowcount or 0)


def _account_id(user_id: str) -> UUID | None:
    """Id de usuário do painel; None para token de integração e pessoa de canal."""
    try:
        return UUID(user_id)
    except ValueError:
        return None


def has_account(session: Session, user_id: str) -> bool:
    """Se o titular é um usuário do painel cuja conta ainda existe."""
    from app.models.user import User

    account_id = _account_id(user_id)
    return account_id is not None and session.get(User, account_id) is not None


def _forget_trail(session: Session, user_id: str, alias: str) -> int:
    """Troca o id pelo pseudônimo na trilha e nos pedidos que a própria pessoa fez.

    O autor do pedido só muda para quem era usuário do painel: o token de integração segue
    existindo e lista os próprios pedidos por esse campo.
    """
    from app.audit import forget_subject

    if _account_id(user_id) is not None:
        session.execute(
            update(DataSubjectRequest)
            .where(DataSubjectRequest.requested_by == user_id)
            .values(requested_by=alias)
        )
        session.execute(
            update(DataSubjectRequest)
            .where(DataSubjectRequest.retried_by == user_id)
            .values(retried_by=alias)
        )
    return forget_subject(session, user_id, alias)


def forget_removed_account(session: Session, user_id: str) -> str | None:
    """Ao remover a conta de quem já pediu a exclusão, tira o id dela da trilha (ADR-0056).

    A exclusão com a conta ativa mantém o autor; a pessoa não precisa pedir de novo ao sair.
    Devolve o pseudônimo, ou None quando não houve pedido.
    """
    asked = session.scalar(
        select(DataSubjectRequest.id)
        .join(DataSubjectRequestItem, DataSubjectRequestItem.request_id == DataSubjectRequest.id)
        .where(
            DataSubjectRequest.kind == "erase",
            DataSubjectRequestItem.subject_hash == subject_hash(user_id),
        )
        .limit(1)
    )
    if asked is None:
        return None
    alias = pseudonym(user_id)
    _forget_trail(session, user_id, alias)
    return alias


def erase(user_id: str) -> dict[str, int]:
    """Apaga o titular numa transação; devolve quantas linhas saíram ou mudaram de cada lugar.

    A conversa sai na ordem do `delete_session` do Agno (transcrições, runs e sessão),
    com as compactações junto. No consumo e nos runs registrados, o id vira pseudônimo.
    """
    from app.budget import current_period
    from app.channels.locks import session_subject, wait_for_channel_work
    from app.feedback import authored_by as feedback_author
    from app.feedback import subject_filter as feedback_filter
    from app.integration_sessions import forget_integration_sessions, split_integration_subject
    from app.models.caller_budget import CallerBudget
    from app.models.eval import EvalCase
    from app.person_budget import person_keys

    counts: dict[str, int] = {}
    alias = user_id if user_id.startswith("apagado:") else pseudonym(user_id)
    with get_engine().begin() as conn, Session(bind=conn) as session:
        wait_for_channel_work(conn, user_id)
        session_ids = _subject_session_ids(conn, user_id)
        by_binding = split_integration_subject(user_id) is not None
        run_filter = _run_subject_filter(user_id, session_ids)
        # quem retoma um run pausado é quem aprova, e não o titular
        paused = session.scalars(
            select(AgentRun.session_id)
            .where(run_filter, AgentRun.status == "paused", AgentRun.session_id.is_not(None))
            .distinct()
        ).all()
        if paused:
            wait_for_channel_work(conn, *(session_subject(str(paused_id)) for paused_id in paused))
        counts["transcripts"] = _delete(
            conn, agno_table(conn, "transcripts"), "session_id", session_ids
        )
        # o resumo mistura as falas de todos: na conversa de outra pessoa ele sai inteiro, e o
        # Agno refaz com o que ficou
        shared_ids = _shared_session_ids(session, run_filter, session_ids)
        counts["compactions"] = _delete(
            conn, agno_table(conn, "compactions"), "session_id", [*session_ids, *shared_ids]
        )
        counts["runs"] = _delete(conn, agno_table(conn, "runs"), "session_id", session_ids)
        if shared_ids:
            # nela o Agno grava o turno como de quem a abriu: o do titular é achado pelo run
            spoken = select(AgentRun.run_id).where(
                run_filter, one_of(AgentRun.session_id, shared_ids), AgentRun.run_id.is_not(None)
            )
            spoken_ids = list(session.scalars(spoken))
            # `parent_run_id`: os membros do time e as etapas daquele turno
            for column in ("parent_run_id", "run_id"):
                counts["runs"] += _delete(conn, agno_table(conn, "runs"), column, spoken_ids)
        traces = agno_table(conn, "traces")
        trace_ids: list[Any] = []
        trace_column, trace_values = _subject_lookup(
            "traces", user_id, session_ids, by_binding=by_binding
        )
        if traces is not None and trace_column in traces.c:
            trace_ids = list(
                conn.scalars(
                    select(traces.c.trace_id).where(one_of(traces.c[trace_column], trace_values))
                )
            )
        counts["otlp_batches"] = erase_queued_traces(conn, trace_ids)
        counts["spans"] = _delete(conn, agno_table(conn, "spans"), "trace_id", trace_ids)
        for key in AGNO_BY_USER:
            lookup = _subject_lookup(key, user_id, session_ids, by_binding=by_binding)
            removed = _delete(conn, agno_table(conn, key), *lookup)
            counts[key] = counts.get(key, 0) + removed
        forget_integration_sessions(conn, session_ids)

        run_ids = [
            run_id
            for run_id in session.scalars(select(AgentRun.run_id).where(run_filter))
            if run_id
        ]
        # o corpo do webhook cita a conversa (ADR-0057); a sessão pode não ter chegado ao Agno
        run_sessions = select(AgentRun.session_id).where(
            run_filter, AgentRun.session_id.is_not(None)
        )
        counts["integration_deliveries"] = _affected(
            session.execute(
                delete(IntegrationDelivery)
                .where(
                    or_(
                        one_of(IntegrationDelivery.session_id, session_ids),
                        IntegrationDelivery.session_id.in_(run_sessions),
                    )
                )
                .execution_options(synchronize_session=False)
            )
        )
        # antes de o run perder o id do titular, que é como a avaliação dele é achada
        counts["run_feedback"] = _affected(
            session.execute(
                update(RunFeedback)
                .where(feedback_filter(user_id, run_filter))
                .values(
                    comment=None,
                    # a nota de outra pessoa sobre a conversa continua sendo dela
                    rated_by=case((feedback_author(user_id), None), else_=RunFeedback.rated_by),
                )
                .execution_options(synchronize_session=False)
            )
        )
        counts["agent_runs"] = _affected(
            session.execute(
                update(AgentRun)
                .where(run_filter)
                .values(
                    user_id=alias,
                    review_log=None,
                    screened_tools=None,
                    block_detail=None,
                    observed_detail=None,
                    # conteúdo de conversa que o run guardava (Fase 43)
                    pending_tools=None,
                    pending_steps=None,
                    error=None,
                )
            )
        )
        # depois do run: quem estava gravando a pergunta segura a trava dele e já terminou
        counts["knowledge_gaps"] = _affected(
            session.execute(
                delete(KnowledgeGap)
                .where(_gap_subject_filter(user_id, session_ids))
                .execution_options(synchronize_session=False)
            )
        )
        counts["usage_events"] = _affected(
            session.execute(
                update(UsageEvent).where(UsageEvent.user_id == user_id).values(user_id=alias)
            )
        )
        # a chave da pessoa (ADR-0065) fica só no mês corrente: pedir a exclusão não zera o
        # teto, como o orçamento por chamador já faz com o pseudônimo
        session.execute(
            update(UsageEvent)
            .where(
                one_of(UsageEvent.person_key, person_keys(session, user_id)),
                UsageEvent.period != current_period(),
            )
            .values(person_key=None)
        )
        # caso de teste criado a partir de conversa do titular perde o vínculo com o run
        counts["eval_cases_unlinked"] = (
            _affected(
                session.execute(
                    update(EvalCase)
                    .where(one_of(EvalCase.source_run_id, run_ids))
                    .values(source_run_id=None)
                )
            )
            if run_ids
            else 0
        )
        # quem ainda tem conta no painel continua respondendo pelo que fez (ADR-0056)
        counts["audit_events"] = (
            0 if has_account(session, user_id) else _forget_trail(session, user_id, alias)
        )
        from app.channels import identity as whatsapp_identity
        from app.channels import subject as channel_subject

        counts["channel_conversations"] = channel_subject.erase(session, user_id)
        whatsapp_identity.erase(session, user_id)
        counts["share_visitors"] = share_subject.erase(session, user_id)
        counts["widget_visitors"] = widget_subject.erase(session, user_id)
        account_id = _account_id(user_id)
        counts["user_sessions"] = user_sessions.erase(session, account_id) if account_id else 0
        # o orçamento é configuração do owner: fica, com o pseudônimo no lugar do id. Apagar
        # deixava quem estourou o próprio orçamento pedir a exclusão e voltar a gastar (Fase 43)
        counts["caller_budget"] = 0
        if alias != user_id:
            budgets = {
                row.subject: row
                for row in session.scalars(
                    select(CallerBudget)
                    .where(CallerBudget.subject.in_((alias, user_id)))
                    .order_by(CallerBudget.subject)
                    .with_for_update()
                )
            }
            original, saved = budgets.get(user_id), budgets.get(alias)
            if original is not None and saved is None:
                original.subject = alias
                counts["caller_budget"] = 1
            elif original is not None and saved is not None:
                if original.updated_at >= saved.updated_at:
                    saved.monthly_usd = original.monthly_usd
                    saved.warn_percent = original.warn_percent
                    saved.hard_stop = original.hard_stop
                    saved.updated_by = original.updated_by
                    saved.warned_period = original.warned_period
                    saved.exceeded_period = original.exceeded_period
                session.delete(original)
                counts["caller_budget"] = 1
        session.commit()
    return counts


@dataclass(frozen=True)
class Retry:
    """Pedido que está sendo refeito e quem clicou (ADR-0067)."""

    original: DataSubjectRequest
    retried_by: str


def build_request(
    kind: str, user_ids: list[str], actor: str, source: str, retry: Retry | None = None
) -> DataSubjectRequest:
    """Monta o pedido com um item por id; a exclusão nunca leva o id em claro.

    O pedido refeito mantém o dono, a origem e o prazo do original, e traz pronto o id que já
    tinha saído, com as contagens e a data de quando saiu.
    """
    from app.integration_sessions import split_integration_subject

    request = DataSubjectRequest(
        kind=kind, status="pending", requested_by=actor, source=source, due_at=due_date()
    )
    carried: list[DataSubjectRequestItem] = []
    if retry is not None:
        original = retry.original
        request.requested_by = original.requested_by
        request.source = original.source
        request.due_at = original.due_at or due_date(original.created_at)
        request.retry_of_id = original.id
        request.retried_by = retry.retried_by
        reopened = {subject_hash(user_id) for user_id in user_ids}
        carried = [item for item in original.items if item.subject_hash not in reopened]
    items = [
        DataSubjectRequestItem(
            subject_hash=item.subject_hash,
            integration_hash=item.integration_hash,
            status=item.status,
            counts=item.counts,
            finished_at=item.finished_at,
        )
        for item in carried
    ]
    for user_id in dict.fromkeys(user_ids):
        end_user = split_integration_subject(user_id)
        items.append(
            DataSubjectRequestItem(
                subject_hash=subject_hash(user_id),
                integration_hash=subject_hash(end_user[0]) if end_user else None,
                subject=user_id if kind == "export" else None,
                status="pending",
            )
        )
    for position, item in enumerate(items):
        item.position = position
    request.items = items
    return request


class RetryNotAllowed(ValueError):
    """O pedido não está numa situação que se refaz."""


class SubjectIdNeeded(ValueError):
    """O id em claro não está mais em lugar nenhum: só quem pede pode informar."""


def can_retry(request: DataSubjectRequest) -> bool:
    """Exclusão que falhou, ou exportação que falhou ou cujo arquivo saiu."""
    return request.status == "failed" or (request.kind == "export" and request.status == "expired")


def retried_by_request(session: Session, request_id: UUID) -> DataSubjectRequest | None:
    """O pedido que refez este, se alguém já refez."""
    return session.scalar(
        select(DataSubjectRequest).where(DataSubjectRequest.retry_of_id == request_id)
    )


def ids_to_retry(session: Session, original: DataSubjectRequest, known: Iterable[str]) -> list[str]:
    """Ids em claro do que falta fazer: na exclusão, só o que não saiu; no arquivo, todos.

    O pedido não guarda o id depois que termina, então ele vem de quem pede (`known`) ou do
    dado que ainda existe na instância.
    """
    from app.data_subject_ids import find_subject_ids

    if not can_retry(original):
        raise RetryNotAllowed(
            "Só dá para refazer um pedido que falhou ou uma exportação com o arquivo vencido"
        )
    pending = [
        item.subject_hash
        for item in original.items
        if original.kind == "export" or item.status != "done"
    ]
    found = find_subject_ids(session, pending, known)
    lost = [digest for digest in pending if digest not in found]
    if lost:
        names = ", ".join(pseudonym_of_hash(digest) for digest in lost)
        raise SubjectIdNeeded(
            "O id em claro não fica guardado no pedido e não há mais dado com ele na instância. "
            f"Informe o id para refazer: {names}"
        )
    return [found[digest] for digest in pending]


def new_erase_request(
    session: Session,
    user_ids: str | list[str],
    actor: str,
    source: str,
    retry: Retry | None = None,
) -> UUID:
    """Grava o pedido de exclusão sem o id em claro e derruba as exportações do titular.

    Quem chama roda `run_erase(id, *user_ids)` em seguida, com os ids só no argumento.
    """
    from app.integration_sessions import split_integration_subject

    if isinstance(user_ids, str):
        user_ids = [user_ids]
    integrations = [
        end_user[0] for user_id in user_ids if (end_user := split_integration_subject(user_id))
    ]
    # O arquivo da integração inteira também pode conter o histórico do titular. A ordem é a
    # mesma de quem trava mais de um id nos canais, para dois pedidos não se esperarem.
    locked_digests = [subject_hash(name) for name in sorted({*user_ids, *integrations})]
    for digest in locked_digests:
        _lock_erase_admission(session, digest)
    erase_request = build_request("erase", user_ids, actor, source, retry)
    session.add(erase_request)
    # o arquivo de um pedido com vários ids sai inteiro quando um deles é apagado
    expired_ids = session.scalars(
        update(DataSubjectRequest)
        .where(
            DataSubjectRequest.kind == "export",
            DataSubjectRequest.id.in_(
                select(DataSubjectRequestItem.request_id).where(
                    DataSubjectRequestItem.subject_hash.in_(locked_digests)
                )
            ),
            DataSubjectRequest.status.in_(("pending", "running", "done")),
        )
        .values(result=None, expires_at=None, status="expired")
        .returning(DataSubjectRequest.id)
        .execution_options(synchronize_session=False)
    ).all()
    session.execute(
        update(DataSubjectRequestItem)
        .where(one_of(DataSubjectRequestItem.request_id, expired_ids))
        .values(subject=None, status="expired")
        .execution_options(synchronize_session=False)
    )
    session.commit()
    return erase_request.id


def _set_item(request_id: UUID, user_id: str, **values: Any) -> None:
    """Grava a situação de um id do pedido."""
    with Session(get_engine()) as session:
        session.execute(
            update(DataSubjectRequestItem)
            .where(
                DataSubjectRequestItem.request_id == request_id,
                DataSubjectRequestItem.subject_hash == subject_hash(user_id),
            )
            .values(**values)
        )
        session.commit()


def _close_erase(session: Session, request: DataSubjectRequest) -> None:
    """Fecha o pedido pela situação dos ids: um que falhou basta para o pedido falhar."""
    left = [item for item in request.items if item.status != "done"]
    request.counts = sum_counts(item.counts for item in request.items)
    request.finished_at = datetime.now(UTC)
    if not left:
        request.status = "done"
        request.error = None
    else:
        request.status = "failed"
        request.error = (
            "Não foi possível concluir a exclusão."
            if len(request.items) == 1
            else f"{len(left)} de {len(request.items)} ids não foram apagados. "
            "Refazer cobre só o que falta."
        )
    session.commit()


def run_erase(request_id: UUID, *user_ids: str) -> None:
    """Background: apaga um id por vez; o id em claro só existe nesta chamada.

    Cada id é uma transação própria. O que saiu fica registrado, e a falha de um não impede
    os outros.
    """
    with Session(get_engine()) as session:
        request = session.get(DataSubjectRequest, request_id)
        if request is None:
            return
        request.status = "running"
        session.commit()
    for user_id in user_ids:
        _erase_item(request_id, user_id)
    with Session(get_engine()) as session:
        request = session.get(DataSubjectRequest, request_id, with_for_update=True)
        if request is None:
            return
        _close_erase(session, request)
        if request.status != "done":
            return
        logger.info("titular apagado", extra={"request_id": str(request_id)})
        try:
            from app.erasure_receipt import issue

            issue(session, request)
        except Exception as exc:
            # os dados já saíram: o comprovante é emitido no primeiro download
            logger.warning(
                "comprovante da exclusão não emitido",
                extra={"request_id": str(request_id), "error_type": type(exc).__name__},
            )


def _erase_item(request_id: UUID, user_id: str) -> None:
    """Apaga um id do pedido e grava o resultado dele. Não levanta por falha da exclusão."""
    # importado aqui: a trava dos runs consulta este módulo
    from app import run_guard

    _set_item(request_id, user_id, status="running")
    try:
        if user_id.startswith(("slack:", "whatsapp:", "web:")):
            from app.channels.service import request_cancellation

            request_cancellation(user_id)
        share_subject.request_cancellation(user_id)
        widget_subject.request_cancellation(user_id)
        run_guard.request_cancellation(user_id)
        counts = erase(user_id)
        from app import caller_budget

        caller_budget.forget(user_id)
        _set_item(
            request_id,
            user_id,
            status="done",
            counts=counts,
            error=None,
            finished_at=datetime.now(UTC),
        )
    except Exception as exc:
        logger.warning(
            "exclusão do titular falhou",
            extra={"request_id": str(request_id), "error_type": type(exc).__name__},
        )
        # a mensagem da exceção (SQLAlchemy inclui os parâmetros) pode trazer o id em claro,
        # que o pedido gravado nunca guarda; a API devolve este campo
        _set_item(
            request_id,
            user_id,
            status="failed",
            error="Não foi possível concluir a exclusão.",
            finished_at=datetime.now(UTC),
        )


DATA_SUBJECT_FAILED = "data_subject.failed"
# exportação e exclusão terminam em minutos; parado há mais que isso, o processo caiu
STALE_REQUEST = timedelta(hours=1)
DATA_SUBJECT_DUE = "data_subject.due"
# o aviso de vencimento sai com essa folga antes do prazo
DUE_NOTICE = timedelta(days=2)


def due_date(now: datetime | None = None) -> datetime:
    """Prazo de resposta do pedido, `DATA_SUBJECT_DEADLINE_DAYS` depois de `now`."""
    return (now or datetime.now(UTC)) + timedelta(days=get_settings().data_subject_deadline_days)


def _claim(session: Session, request_id: UUID, column: str, now: datetime) -> bool:
    """Marca o aviso no próprio pedido; False quando ele já saiu (aqui ou em outra réplica)."""
    field = getattr(DataSubjectRequest, column)
    updated = session.execute(
        update(DataSubjectRequest)
        .where(DataSubjectRequest.id == request_id, field.is_(None))
        .values({column: now})
    )
    session.commit()
    return _affected(updated) > 0


def _fail_stale_requests(session: Session, now: datetime) -> None:
    """Encerra o pedido parado; na exclusão, o id que já tinha saído continua como feito."""
    interrupted = "interrompido antes de terminar"
    stale = session.scalars(
        select(DataSubjectRequest)
        .where(
            DataSubjectRequest.status.in_(["pending", "running"]),
            DataSubjectRequest.created_at < now - STALE_REQUEST,
        )
        .with_for_update(skip_locked=True)
    ).all()
    for request in stale:
        for item in request.items:
            if item.status in ("pending", "running"):
                item.status = "failed"
                item.error = interrupted
                item.finished_at = now
            # a exportação guarda o id em claro só enquanto trabalha
            item.subject = None
        # o processo pode ter caído depois do último id e antes de fechar o pedido
        finished = all(item.status == "done" for item in request.items)
        request.status = "done" if finished and request.kind == "erase" else "failed"
        request.error = None if request.status == "done" else interrupted
        request.counts = sum_counts(item.counts for item in request.items) or None
        request.finished_at = now
    session.commit()


def _subject_label(request: DataSubjectRequest) -> str:
    """Titular no texto do aviso: o começo do primeiro hash e quantos ids vão com ele."""
    first, *others = [item.subject_hash[:12] for item in request.items]
    return f"{first} (e mais {len(others)})" if others else first


def check_requests(session: Session, now: datetime) -> list[tuple[UUID, str]]:
    """Rodada do poller de avisos (ADR-0036): pedido que falhou e pedido perto do prazo."""
    from app.alerts import broadcast, destinations_for

    sent: list[tuple[UUID, str]] = []
    # sem isto, o arquivo só saía quando alguém abria a página depois dos 7 dias
    purge_expired(session, now)
    # pedido que roda em background e parou no meio de um deploy (OPS-07): vira falha, e
    # o aviso de falha abaixo pede para refazer
    _fail_stale_requests(session, now)
    if destinations_for(session, DATA_SUBJECT_FAILED):
        failed = session.scalars(
            select(DataSubjectRequest).where(
                DataSubjectRequest.status == "failed",
                DataSubjectRequest.failed_alerted_at.is_(None),
            )
        ).all()
        for row in failed:
            if not _claim(session, row.id, "failed_alerted_at", now):
                continue
            broadcast(
                session,
                DATA_SUBJECT_FAILED,
                {"request_id": str(row.id), "kind": row.kind, "source": row.source},
                f"Pedido de {_KIND[row.kind]} do titular {_subject_label(row)} falhou. "
                "Refaça o pedido na página Titulares.",
            )
            sent.append((row.id, DATA_SUBJECT_FAILED))
    if destinations_for(session, DATA_SUBJECT_DUE):
        # pedido que falhou também está sem resposta, a não ser que alguém o tenha refeito
        newer, newer_item = aliased(DataSubjectRequest), aliased(DataSubjectRequestItem)
        remade = exists().where(
            newer_item.request_id == newer.id,
            newer_item.subject_hash == DataSubjectRequestItem.subject_hash,
            newer.kind == DataSubjectRequest.kind,
            newer.created_at > DataSubjectRequest.created_at,
        )
        # com vários ids, basta um que falhou e ninguém refez
        unanswered = exists().where(
            DataSubjectRequestItem.request_id == DataSubjectRequest.id,
            DataSubjectRequestItem.status != "done",
            ~remade.correlate(DataSubjectRequest, DataSubjectRequestItem),
        )
        late = session.scalars(
            select(DataSubjectRequest).where(
                or_(
                    DataSubjectRequest.status.in_(["pending", "running"]),
                    and_(DataSubjectRequest.status == "failed", unanswered),
                ),
                DataSubjectRequest.due_at.is_not(None),
                DataSubjectRequest.due_at <= now + DUE_NOTICE,
                DataSubjectRequest.due_alerted_at.is_(None),
            )
        ).all()
        for row in late:
            if row.due_at is None or not _claim(session, row.id, "due_alerted_at", now):
                continue
            broadcast(
                session,
                DATA_SUBJECT_DUE,
                {
                    "request_id": str(row.id),
                    "kind": row.kind,
                    "due_at": row.due_at.isoformat(),
                },
                f"Pedido de {_KIND[row.kind]} do titular {_subject_label(row)} segue sem "
                f"resposta; o prazo é {row.due_at:%d/%m/%Y}.",
            )
            sent.append((row.id, DATA_SUBJECT_DUE))
    return sent


# nome do tipo de pedido no texto dos avisos
_KIND = {"export": "exportação", "erase": "exclusão"}
