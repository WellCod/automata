"""Números agregados da página de resultados (ADR-0054): nada de texto nem de pessoa."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, distinct, func, select
from sqlalchemy.orm import Session, aliased

from app.analytics_range import AnalyticsRange
from app.models.channel_activity import ChannelActivity
from app.models.config import AgentConfig
from app.models.feedback import RunFeedback
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_usage import KnowledgeGap, RunSource
from app.models.run import AgentRun
from app.models.usage import UsageEvent

# abaixo disso a taxa diria mais do acaso que do agente: aparece só a contagem
MIN_FOR_RATE = 10
MAX_TOPICS = 20


@dataclass
class ResultRow:
    """Resultados de um agente, time ou workflow; sem `config_id`, o total do período."""

    config_id: UUID | None = None
    name: str = ""
    kind: str = ""
    conversations: int = 0
    runs: int = 0
    cost: float | None = None
    cost_events: int = 0
    unpriced_events: int = 0
    good: int = 0
    bad: int = 0
    # motivo das ruins → quantidade
    reasons: dict[str, int] = field(default_factory=dict)
    # revisão da equipe pelo painel, à parte do que disse quem perguntou
    team_good: int = 0
    team_bad: int = 0
    channel_conversations: int = 0
    without_attendant: int = 0

    @property
    def cost_per_conversation(self) -> float | None:
        if self.cost is None or not self.conversations:
            return None
        return self.cost / self.conversations

    @property
    def satisfaction(self) -> float | None:
        """Parte das avaliações que é boa; None com poucas avaliações."""
        return _rate(self.good, self.good + self.bad)

    @property
    def resolution(self) -> float | None:
        """Parte das conversas de canal sem atendente; None com poucas conversas."""
        return _rate(self.without_attendant, self.channel_conversations)


def _rate(part: int, whole: int) -> float | None:
    return part / whole if whole >= MIN_FOR_RATE else None


@dataclass(frozen=True)
class Topic:
    """Tema: a base de conhecimento que as respostas usaram."""

    base_id: UUID
    name: str
    answers: int
    unanswered: int


def _within(column: Any, window: AnalyticsRange) -> ColumnElement[bool]:
    return and_(column >= window.since, column < window.until)


class ResultsRepository:
    def __init__(self, session: Session, window: AnalyticsRange, config_id: UUID | None) -> None:
        self._session = session
        self._window = window
        self._config_id = config_id

    def _only(self, statement: Select[Any], owner: Any) -> Select[Any]:
        """Restringe ao recurso escolhido, quando há um."""
        return statement if self._config_id is None else statement.where(owner == self._config_id)

    def rows(self) -> tuple[ResultRow, list[ResultRow]]:
        """Total do período e uma linha por recurso com movimento, das maiores às menores."""
        found: dict[UUID, ResultRow] = {}

        def row(config_id: UUID) -> ResultRow:
            return found.setdefault(config_id, ResultRow(config_id=config_id))

        total = ResultRow()
        # conversa sem sessão conta pelo run
        conversation = func.coalesce(AgentRun.session_id, AgentRun.run_id)
        top_level = (
            _within(AgentRun.created_at, self._window),
            AgentRun.parent_run_id.is_(None),
            AgentRun.is_conversation,
        )
        volume = select(
            AgentRun.agent_config_id, func.count(distinct(conversation)), func.count()
        ).where(*top_level)
        for config_id, conversations, runs in self._session.execute(
            self._only(volume, AgentRun.agent_config_id).group_by(AgentRun.agent_config_id)
        ):
            row(config_id).conversations, row(config_id).runs = conversations, runs
            total.runs += runs
        # à parte: a mesma sessão pode passar por mais de um recurso
        everything = select(func.count(distinct(conversation))).where(*top_level)
        total.conversations = int(
            self._session.scalar(self._only(everything, AgentRun.agent_config_id)) or 0
        )
        for config_id, cost, events, priced in self._costs():
            for target in (row(config_id), total):
                if cost is not None:
                    target.cost = (target.cost or 0.0) + float(cost)
                target.cost_events += events
                target.unpriced_events += events - priced
        for config_id, own, rating, reason, count in self._ratings():
            for target in (row(config_id), total):
                _add_rating(target, own=own, rating=rating, reason=reason, count=count)
        for config_id, conversations, handed_off in self._channels():
            for target in (row(config_id), total):
                target.channel_conversations += conversations
                target.without_attendant += conversations - handed_off
        self._name(found.values())
        ordered = sorted(
            found.values(), key=lambda item: (-item.conversations, item.name, str(item.config_id))
        )
        return total, ordered

    def _name(self, rows: Iterable[ResultRow]) -> None:
        by_id = {row.config_id: row for row in rows}
        for config_id, name, kind in self._session.execute(
            select(AgentConfig.id, AgentConfig.name, AgentConfig.kind).where(
                AgentConfig.id.in_(by_id)
            )
        ):
            by_id[config_id].name, by_id[config_id].kind = name, kind

    def _costs(self) -> Iterable[Any]:
        """Custo por recurso, com o das etapas somado ao workflow que as chamou."""
        step, parent = aliased(AgentRun), aliased(AgentRun)
        owner = func.coalesce(parent.agent_config_id, UsageEvent.agent_config_id)
        statement = (
            select(
                owner,
                func.sum(UsageEvent.cost),
                func.count(UsageEvent.id),
                func.count(UsageEvent.cost),
            )
            .outerjoin(
                step,
                and_(
                    step.run_id == UsageEvent.run_id,
                    step.agent_config_id == UsageEvent.agent_config_id,
                    step.parent_run_id.is_not(None),
                ),
            )
            .outerjoin(parent, parent.run_id == step.parent_run_id)
            .where(_within(UsageEvent.created_at, self._window), UsageEvent.is_conversation)
        )
        return self._session.execute(self._only(statement, owner).group_by(owner))

    def _ratings(self) -> Iterable[Any]:
        """Notas das conversas; a do link de teste é de homologação e fica no painel do link."""
        statement = select(
            RunFeedback.agent_config_id,
            RunFeedback.own,
            RunFeedback.rating,
            RunFeedback.reason,
            func.count(),
        ).where(
            _within(RunFeedback.created_at, self._window),
            RunFeedback.rating.is_not(None),
            RunFeedback.source != "share",
        )
        return self._session.execute(
            self._only(statement, RunFeedback.agent_config_id).group_by(
                RunFeedback.agent_config_id,
                RunFeedback.own,
                RunFeedback.rating,
                RunFeedback.reason,
            )
        )

    def _channels(self) -> Iterable[Any]:
        """Conversas de canal por recurso e quantas tiveram atendente em algum dia."""
        conversations = self._only(
            select(
                ChannelActivity.config_id,
                func.bool_or(ChannelActivity.handed_off).label("handed_off"),
            ).where(
                ChannelActivity.day >= self._window.start, ChannelActivity.day <= self._window.end
            ),
            ChannelActivity.config_id,
        )
        per_conversation = conversations.group_by(
            ChannelActivity.config_id, ChannelActivity.session_id
        ).subquery()
        return self._session.execute(
            select(
                per_conversation.c.config_id,
                func.count(),
                func.count().filter(per_conversation.c.handed_off),
            ).group_by(per_conversation.c.config_id)
        )

    def topics(self) -> list[Topic]:
        """Bases mais usadas nas respostas, com as perguntas que elas não responderam.

        A pergunta sem resposta conta no recurso que fez a busca; a resposta do workflow
        conta uma vez, mesmo com várias etapas buscando.
        """
        step, parent = aliased(AgentRun), aliased(AgentRun)
        owner = func.coalesce(parent.agent_config_id, RunSource.agent_config_id)
        turn = func.coalesce(step.parent_run_id, RunSource.run_id)
        used = (
            select(RunSource.base_id, func.max(RunSource.base_name), func.count(distinct(turn)))
            .outerjoin(step, and_(step.run_id == RunSource.run_id, step.parent_run_id.is_not(None)))
            .outerjoin(parent, parent.run_id == step.parent_run_id)
            .where(_within(RunSource.created_at, self._window))
        )
        answers = {
            base_id: (name, count)
            for base_id, name, count in self._session.execute(
                self._only(used, owner).group_by(RunSource.base_id)
            )
        }
        missing = select(KnowledgeGap.base_id, func.count()).where(
            _within(KnowledgeGap.last_seen_at, self._window)
        )
        unanswered = {
            base_id: count
            for base_id, count in self._session.execute(
                self._only(missing, KnowledgeGap.agent_config_id).group_by(KnowledgeGap.base_id)
            )
        }
        # o nome de hoje quando a base existe; o gravado, quando ela já saiu
        names = {
            base_id: name
            for base_id, name in self._session.execute(
                select(KnowledgeBase.id, KnowledgeBase.name).where(
                    KnowledgeBase.id.in_(answers.keys() | unanswered.keys())
                )
            )
        }
        topics = [
            Topic(
                base_id=base_id,
                name=names.get(base_id) or answers.get(base_id, ("", 0))[0],
                answers=answers.get(base_id, ("", 0))[1],
                unanswered=unanswered.get(base_id, 0),
            )
            for base_id in answers.keys() | unanswered.keys()
        ]
        topics.sort(key=lambda topic: (-topic.answers, -topic.unanswered, topic.name))
        return topics[:MAX_TOPICS]


def _add_rating(
    target: ResultRow, *, own: bool, rating: str, reason: str | None, count: int
) -> None:
    if not own:
        if rating == "good":
            target.team_good += count
        else:
            target.team_bad += count
        return
    if rating == "good":
        target.good += count
        return
    target.bad += count
    if reason:
        target.reasons[reason] = target.reasons.get(reason, 0) + count
