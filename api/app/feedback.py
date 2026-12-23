"""Avaliação bom ou ruim das respostas (ADR-0054): uma por run e pessoa.

Serve ao painel, ao token de integração e às reações dos canais. O comentário é gravado
já sem dado pessoal e sem credencial, com os padrões próprios do agente.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import ColumnElement, delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.data_subjects import aggregate_export_blocked, erase_in_progress
from app.evals.suggest import masked
from app.guardrails.instance import config_patterns
from app.models.feedback import RunFeedback
from app.models.run import AgentRun
from app.privacy import redact_text
from app.retention import EXPIRED_USER

Rating = Literal["good", "bad"]
Reason = Literal["incorrect", "incomplete", "off_topic", "tone", "slow", "other"]
Source = Literal["panel", "integration", "channel", "share"]

REASON_LABELS: dict[str, str] = {
    "incorrect": "informação errada",
    "incomplete": "resposta incompleta",
    "off_topic": "não respondeu ao pedido",
    "tone": "tom inadequado",
    "slow": "demorou",
    "other": "outro motivo",
}
MAX_COMMENT_CHARS = 500
# sem resposta final: não há o que avaliar ainda, ou não vai haver
UNFINISHED = frozenset({"paused", "cancelled"})


class SubjectBeingErased(RuntimeError):
    """Exclusão do titular pendente: gravar agora deixaria dado depois dela."""


@dataclass(frozen=True)
class Verdict:
    """O que a pessoa disse da resposta; `rating` vazio é reação retirada."""

    rating: Rating | None
    reason: Reason | None = None
    comment: str | None = None


def anonymized(run: AgentRun) -> bool:
    """Run que já perdeu a conversa na retenção ou na exclusão do titular."""
    return run.user_id == EXPIRED_USER or run.user_id.startswith("apagado:")


def rateable_run(session: Session, run_id: str) -> AgentRun | None:
    """Run de conversa que aceita avaliação.

    Ficam de fora o run de teste, a etapa interna de workflow e o que já perdeu a conversa
    na retenção ou na exclusão do titular.
    """
    run = session.scalars(
        select(AgentRun).where(
            AgentRun.run_id == run_id,
            AgentRun.is_conversation,
            AgentRun.parent_run_id.is_(None),
        )
    ).first()
    return None if run is None or anonymized(run) else run


def save(
    session: Session,
    run: AgentRun,
    *,
    rated_by: str,
    own: bool,
    source: Source,
    verdict: Verdict,
    event_at: datetime | None = None,
    replaces: ColumnElement[bool] | None = None,
) -> None:
    """Grava ou troca a avaliação num comando só, sem duplicar em chamadas simultâneas.

    O evento mais antigo que o gravado não vale: o provedor do canal reenvia e pode
    entregar fora de ordem. `replaces` restringe ainda mais o que pode ser trocado.
    """
    # mesma ordem em toda chamada: duas travas em ordem trocada se bloqueariam
    for subject in sorted({rated_by, run.user_id}):
        if erase_in_progress(session, subject):
            raise SubjectBeingErased
    # o painel avalia run de usuário final, cuja exclusão é pedida com outro id
    if source == "panel" and aggregate_export_blocked(session, run.user_id):
        raise SubjectBeingErased
    now = datetime.now(UTC)
    comment = None
    if verdict.comment:
        custom = config_patterns(session, run.agent_config_id)
        comment = masked(redact_text(verdict.comment), custom)
    values: dict[str, Any] = {
        "own": own,
        "rating": verdict.rating,
        "reason": verdict.reason,
        "comment": comment,
        "source": source,
        "event_at": event_at or now,
        "updated_at": now,
    }
    newer = RunFeedback.event_at <= values["event_at"]
    session.execute(
        insert(RunFeedback)
        .values(run_id=run.run_id, agent_config_id=run.agent_config_id, rated_by=rated_by, **values)
        .on_conflict_do_update(
            index_elements=["run_id", "rated_by"],
            set_=values,
            where=newer if replaces is None else newer & replaces,
        )
    )


def remove(session: Session, run_id: str, rated_by: str) -> None:
    """Desfaz a avaliação da pessoa; sem avaliação, não faz nada."""
    session.execute(
        delete(RunFeedback).where(RunFeedback.run_id == run_id, RunFeedback.rated_by == rated_by)
    )


def by_run(session: Session, run_ids: Sequence[str]) -> dict[str, list[RunFeedback]]:
    """Avaliações de cada run, da mais antiga à mais nova, sem as retiradas."""
    found: dict[str, list[RunFeedback]] = {}
    if not run_ids:
        return found
    rows = session.scalars(
        select(RunFeedback)
        .where(RunFeedback.run_id.in_(run_ids), RunFeedback.rating.is_not(None))
        .order_by(RunFeedback.created_at)
    )
    for row in rows:
        found.setdefault(row.run_id, []).append(row)
    return found


def authored_by(user_id: str) -> ColumnElement[bool]:
    """Avaliações que a pessoa fez; a integração inteira leva as dos usuários finais dela."""
    from app.integration_sessions import split_integration_subject

    own = RunFeedback.rated_by == user_id
    if user_id.startswith("integration:") and split_integration_subject(user_id) is None:
        return or_(own, RunFeedback.rated_by.startswith(f"{user_id}:", autoescape=True))
    return own


def subject_filter(user_id: str, run_filter: ColumnElement[bool]) -> ColumnElement[bool]:
    """Avaliações do titular: as que ele fez e as feitas nas conversas dele."""
    return or_(
        authored_by(user_id),
        RunFeedback.run_id.in_(select(AgentRun.run_id).where(run_filter)),
    )
