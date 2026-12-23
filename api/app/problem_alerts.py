"""Avisos de base desatualizada, de sincronização falhando e de contrato MCP que mudou.

O problema costuma durar dias. O `alert_episode` guarda o que já foi avisado de cada base ou
servidor: só o que é novo gera aviso, e o que se resolveu sai da lista e pode avisar de novo.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import one_of
from app.mcp.contracts import changed_contract, contract_revision, tool_catalog
from app.models.alert import AlertEpisode
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_connector import KnowledgeConnector
from app.models.knowledge_content import KnowledgeContent
from app.models.mcp_server import McpServer

logger = logging.getLogger(__name__)

KNOWLEDGE_STALE = "knowledge.stale"
KNOWLEDGE_SYNC_FAILING = "knowledge.sync_failing"
MCP_CHANGED = "mcp.changed"

# uma falha só costuma ser a origem fora do ar por instantes; a segunda seguida é problema
MIN_SYNC_FAILURES = 2
# os documentos de uma carga vencem um atrás do outro: sem este intervalo, cada um avisaria
STALE_INTERVAL = timedelta(days=1)
CHANGE_INTERVAL = timedelta(hours=1)


@dataclass
class Problem:
    """O que está errado numa base ou num servidor agora."""

    subject: str
    items: list[str] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)
    text: str = ""


def _reserve(
    session: Session, problem: Problem, event: str, known: list[str] | None, now: datetime
) -> bool:
    """Marca os problemas como avisados antes do envio; False se outra réplica marcou antes."""
    if known is None:
        statement: Any = (
            insert(AlertEpisode)
            .values(subject=problem.subject, event=event, known=problem.items, updated_at=now)
            .on_conflict_do_nothing()
            .returning(AlertEpisode.subject)
        )
    else:
        statement = (
            update(AlertEpisode)
            .where(
                AlertEpisode.subject == problem.subject,
                AlertEpisode.event == event,
                AlertEpisode.known == known,
            )
            .values(known=problem.items, updated_at=now)
            .returning(AlertEpisode.subject)
            .execution_options(synchronize_session=False)
        )
    reserved = session.execute(statement).first() is not None
    session.commit()
    return reserved


def _settle(
    session: Session, event: str, problems: list[Problem], now: datetime, interval: timedelta
) -> list[str]:
    """Avisa o que é novo em cada base ou servidor e esquece o que se resolveu."""
    from app.alerts import broadcast

    episodes = {
        row.subject: (list(row.known), row.updated_at)
        for row in session.scalars(select(AlertEpisode).where(AlertEpisode.event == event))
    }
    # inclui base ou servidor removido; dentro do intervalo a linha fica, para o problema que
    # vai e volta não avisar a cada volta
    solved = [
        subject
        for subject, (_, noticed_at) in episodes.items()
        if subject not in {problem.subject for problem in problems} and now - noticed_at >= interval
    ]
    session.execute(
        delete(AlertEpisode).where(
            AlertEpisode.event == event, one_of(AlertEpisode.subject, solved)
        )
    )
    session.commit()
    sent: list[str] = []
    for problem in problems:
        known, noticed_at = episodes.get(problem.subject, (None, None))
        if noticed_at is not None and now - noticed_at < interval:
            continue
        is_new = known is None or bool(set(problem.items) - set(known))
        if not is_new and known == problem.items:
            continue
        # sem novidade, só parte se resolveu: guarda o que resta, para avisar se ela voltar
        if not _reserve(session, problem, event, known, now) or not is_new:
            continue
        if broadcast(session, event, problem.data, problem.text) > 0:
            sent.append(problem.subject)
            continue
        # ninguém recebeu: volta ao que era, com a hora de agora para tentar no próximo intervalo
        _give_back(session, problem.subject, event, known)
    return sent


def _give_back(session: Session, subject: str, event: str, known: list[str] | None) -> None:
    session.execute(
        update(AlertEpisode)
        .where(AlertEpisode.subject == subject, AlertEpisode.event == event)
        .values(known=known or [])
        .execution_options(synchronize_session=False)
    )
    session.commit()


def _count(total: int, singular: str, plural: str) -> str:
    return f"{total} {singular if total == 1 else plural}"


def _stale_bases(session: Session, now: datetime) -> list[Problem]:
    """Bases com conteúdo além do prazo que o owner escolheu nelas."""
    rows = session.execute(
        select(
            KnowledgeBase.id,
            KnowledgeBase.name,
            KnowledgeBase.stale_after_days,
            func.array_agg(KnowledgeContent.id),
        )
        .join(KnowledgeContent, KnowledgeContent.base_id == KnowledgeBase.id)
        .where(
            KnowledgeBase.stale_after_days.is_not(None),
            # o que nunca entrou conta desde o envio
            func.coalesce(KnowledgeContent.last_ok_at, KnowledgeContent.created_at)
            < now - func.make_interval(0, 0, 0, KnowledgeBase.stale_after_days),
        )
        .group_by(KnowledgeBase.id)
        .order_by(KnowledgeBase.name)
    )
    return [
        Problem(
            f"base:{base_id}",
            sorted(str(content_id) for content_id in content_ids),
            {
                "base_id": str(base_id),
                "base_name": name,
                "contents": len(content_ids),
                "stale_after_days": days,
            },
            (
                f"A base {name} tem {_count(len(content_ids), 'conteúdo', 'conteúdos')} sem "
                f"atualização há mais de {_count(days, 'dia', 'dias')}."
            ),
        )
        for base_id, name, days, content_ids in rows
    ]


def _failing_bases(session: Session) -> list[Problem]:
    """Bases com conector ou página agendada que falhou duas vezes ou mais em seguida."""
    failing: dict[Any, dict[str, list[str]]] = {}
    connectors = select(KnowledgeConnector.base_id, KnowledgeConnector.id).where(
        KnowledgeConnector.sync_failures >= MIN_SYNC_FAILURES
    )
    pages = select(KnowledgeContent.base_id, KnowledgeContent.id).where(
        KnowledgeContent.refresh_failures >= MIN_SYNC_FAILURES
    )
    for kind, statement in (("connector", connectors), ("page", pages)):
        for base_id, item_id in session.execute(statement):
            failing.setdefault(base_id, {"connector": [], "page": []})[kind].append(str(item_id))
    if not failing:
        return []
    names = dict(
        session.execute(
            select(KnowledgeBase.id, KnowledgeBase.name).where(
                one_of(KnowledgeBase.id, list(failing))
            )
        )
        .tuples()
        .all()
    )
    problems = []
    for base_id, items in failing.items():
        name = names.get(base_id, str(base_id))
        broken = [
            _count(len(items[kind]), singular, plural)
            for kind, singular, plural in (
                ("connector", "conector", "conectores"),
                ("page", "página agendada", "páginas agendadas"),
            )
            if items[kind]
        ]
        text = (
            f"A base {name} não está sendo atualizada: {' e '.join(broken)} com falha em "
            f"{MIN_SYNC_FAILURES} ou mais tentativas seguidas. Confira a origem em Conhecimento."
        )
        problems.append(
            Problem(
                f"base:{base_id}",
                sorted(f"{kind}:{item}" for kind, ids in items.items() for item in ids),
                {
                    "base_id": str(base_id),
                    "base_name": name,
                    "connectors": len(items["connector"]),
                    "pages": len(items["page"]),
                },
                text,
            )
        )
    return problems


def check_knowledge(session: Session, now: datetime | None = None) -> list[str]:
    """Rodada do poller: base com conteúdo vencido ou que não consegue sincronizar."""
    from app.alerts import destinations_for

    now = now or datetime.now(UTC)
    sent: list[str] = []
    if destinations_for(session, KNOWLEDGE_STALE):
        sent += _settle(session, KNOWLEDGE_STALE, _stale_bases(session, now), now, STALE_INTERVAL)
    if destinations_for(session, KNOWLEDGE_SYNC_FAILING):
        failing = _failing_bases(session)
        sent += _settle(session, KNOWLEDGE_SYNC_FAILING, failing, now, CHANGE_INTERVAL)
    return sent


def contract_differences(server: McpServer) -> dict[str, str]:
    """Ferramenta aprovada → o que mudou nela: a revisão nova, ou `missing` se sumiu.

    A ferramenta nova, que ninguém aprovou, não entra: ela só aparece para quem acabou de
    testar a conexão, e nenhum agente a usa.
    """
    approved = tool_catalog(server.tools_snapshot)
    if server.observed_tools is None:
        return {}
    observed = tool_catalog(server.observed_tools)
    differences = {}
    for name, contract in approved.items():
        current = observed.get(name)
        if current is None:
            differences[name] = "missing"
        elif changed_contract(contract, current):
            differences[name] = contract_revision(current)
    return differences


def check_mcp_contracts(session: Session, now: datetime | None = None) -> list[str]:
    """Rodada do poller: servidor MCP cujas ferramentas aprovadas mudaram ou sumiram.

    Lê só o que os runs e o teste de conexão já gravaram. O poller não abre conexão própria:
    seria credencial em uso sem ninguém pedir, e servidor fora do ar viraria aviso falso.
    """
    from app.alerts import destinations_for

    now = now or datetime.now(UTC)
    if not destinations_for(session, MCP_CHANGED):
        return []
    problems = []
    for server in session.scalars(select(McpServer).order_by(McpServer.name)):
        differences = contract_differences(server)
        if not differences:
            continue
        missing = sum(1 for change in differences.values() if change == "missing")
        parts = [
            _count(total, singular, plural)
            for total, singular, plural in (
                (len(differences) - missing, "mudou", "mudaram"),
                (missing, "sumiu da lista", "sumiram da lista"),
            )
            if total
        ]
        effects = []
        if len(differences) > missing:
            effects.append("A que mudou não executa até a revisão na página MCP.")
        if missing:
            effects.append("O agente que usa a que sumiu falha até ela voltar ou sair dele.")
        text = (
            f"O servidor MCP {server.name} mudou: das ferramentas aprovadas, "
            f"{' e '.join(parts)}. {' '.join(effects)}"
        )
        problems.append(
            Problem(
                f"mcp:{server.id}",
                sorted(f"{name}:{change}" for name, change in differences.items()),
                {
                    "server_id": str(server.id),
                    "server_name": server.name,
                    "changed": len(differences) - missing,
                    "missing": missing,
                },
                text,
            )
        )
    return _settle(session, MCP_CHANGED, problems, now, CHANGE_INTERVAL)
