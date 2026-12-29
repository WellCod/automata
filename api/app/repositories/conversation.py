"""Leitura da conversa inteira por sessão (ADR-0054), paginada do turno mais novo ao mais antigo."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import SQLColumnExpression, Text, cast, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.data_subjects import agno_table
from app.models.channel import Channel, ChannelConversation
from app.models.config import AgentConfig, AgentConfigVersion
from app.models.run import AgentRun
from app.models.usage import UsageEvent

# por mensagem ou resposta: um anexo colado na conversa não infla a página inteira
MAX_TEXT_CHARS = 20_000


@dataclass(frozen=True)
class Consumption:
    """Tokens e custo; `partial` quando algum evento não tem preço conhecido."""

    tokens: int = 0
    cost: float | None = None
    partial: bool = False


@dataclass(frozen=True)
class Texts:
    message: str | None = None
    answer: str | None = None


@dataclass(frozen=True)
class Totals:
    turns: int
    started_at: datetime
    last_at: datetime
    consumption: Consumption


def _turn_filter(session_id: str, user_id: str | None) -> list[SQLColumnExpression[bool]]:
    """Turnos da conversa: sem etapa interna, sem teste e, com `user_id`, só os da pessoa."""
    conditions = [
        AgentRun.session_id == session_id,
        AgentRun.parent_run_id.is_(None),
        AgentRun.is_conversation,
    ]
    if user_id is not None:
        conditions.append(AgentRun.user_id == user_id)
    return conditions


def _consumption(tokens: Any, cost: Any, events: int, priced: int) -> Consumption:
    return Consumption(
        tokens=int(tokens or 0),
        cost=float(cost) if cost is not None else None,
        partial=events > priced,
    )


def _is_same_run(run: AgentRun, session_id: str | None, owner: str | None) -> bool:
    """Se o run gravado pelo Agno é o mesmo que o Automata registrou, e não só o mesmo id.

    O Agno grava como dono quem abriu a sessão. Em dois casos ele difere da pessoa do run:
    a integração chama por vários usuários finais, e a thread do Slack tem vários autores.
    """
    if session_id != run.session_id:
        return False
    if owner == run.user_id:
        return True
    # só sem autenticação o Agno fica sem dono, e o Automata grava "anonymous"
    if owner is None:
        return run.user_id == "anonymous"
    if owner.startswith("integration:"):
        return run.user_id.startswith(f"{owner}:")
    return owner.startswith("slack:") and run.user_id.startswith("slack:")


class ConversationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def totals(self, session_id: str, user_id: str | None) -> Totals | None:
        """Tamanho, período e custo da conversa inteira; None quando não há turno visível."""
        conditions = _turn_filter(session_id, user_id)
        turns, started_at, last_at = self._session.execute(
            select(func.count(), func.min(AgentRun.created_at), func.max(AgentRun.created_at))
            .select_from(AgentRun)
            .where(*conditions)
        ).one()
        if not turns:
            return None
        parents = select(AgentRun.run_id).where(*conditions)
        # o workflow não tem consumo próprio: o dele está nas etapas
        steps = select(AgentRun.run_id).where(AgentRun.parent_run_id.in_(parents))
        row = self._session.execute(
            select(
                func.sum(UsageEvent.total_tokens),
                func.sum(UsageEvent.cost),
                func.count(UsageEvent.id),
                func.count(UsageEvent.cost),
            ).where(or_(UsageEvent.run_id.in_(parents), UsageEvent.run_id.in_(steps)))
        ).one()
        return Totals(turns, started_at, last_at, _consumption(*row))

    def page(
        self, session_id: str, user_id: str | None, *, before: UUID | None, limit: int
    ) -> list[AgentRun] | None:
        """Até `limit + 1` turnos anteriores a `before`; None quando ele não é da conversa."""
        conditions = _turn_filter(session_id, user_id)
        if before is not None:
            cursor = self._session.execute(
                select(AgentRun.created_at, AgentRun.id).where(AgentRun.id == before, *conditions)
            ).first()
            if cursor is None:
                return None
            # o id desempata turnos gravados no mesmo instante
            conditions.append(tuple_(AgentRun.created_at, AgentRun.id) < tuple_(*cursor))
        return list(
            self._session.scalars(
                select(AgentRun)
                .where(*conditions)
                .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
                .limit(limit + 1)
            )
        )

    def consumption(self, run_ids: Sequence[str]) -> dict[str, Consumption]:
        """Tokens e custo de cada run, com as etapas somadas ao workflow delas."""
        if not run_ids:
            return {}
        turn = func.coalesce(AgentRun.parent_run_id, AgentRun.run_id)
        # um run aparece uma vez por config: sem o distinct o consumo contaria em dobro
        members = (
            select(turn.label("turn"), AgentRun.run_id.label("run_id"))
            .where(or_(AgentRun.run_id.in_(run_ids), AgentRun.parent_run_id.in_(run_ids)))
            .distinct()
            .subquery()
        )
        rows = self._session.execute(
            select(
                members.c.turn,
                func.sum(UsageEvent.total_tokens),
                func.sum(UsageEvent.cost),
                func.count(UsageEvent.id),
                func.count(UsageEvent.cost),
            )
            .join(UsageEvent, UsageEvent.run_id == members.c.run_id)
            .group_by(members.c.turn)
        )
        return {row[0]: _consumption(*row[1:]) for row in rows}

    def texts(self, turns: Sequence[AgentRun]) -> dict[str, Texts]:
        """Mensagem e resposta de cada run, cortadas no banco.

        O id sozinho não basta: o texto só sai se o run do Agno for da mesma conversa e da
        mesma pessoa do turno que quem lê já pôde ver.

        O `run_data` do Agno tem as mensagens, as tools e os eventos do turno; só os dois
        textos saem do banco. Um caractere a mais que o teto diz que houve corte.
        """
        turn_by_run_id = {turn.run_id: turn for turn in turns if turn.run_id}
        runs = agno_table(self._session.connection(), "runs") if turn_by_run_id else None
        if runs is None:
            return {}
        data = cast(runs.c.run_data, JSONB)
        keep = MAX_TEXT_CHARS + 1
        # agente e time guardam a entrada em `input_content`; o workflow, direto em `input`
        message = func.coalesce(
            data["input"]["input_content"].astext, cast(data["input"].astext, Text)
        )
        rows = self._session.execute(
            select(
                runs.c.run_id,
                runs.c.session_id,
                runs.c.user_id,
                func.left(message, keep),
                func.left(data["content"].astext, keep),
            ).where(runs.c.run_id.in_(list(turn_by_run_id)))
        )
        return {
            run_id: Texts(message, answer)
            for run_id, session_id, owner, message, answer in rows
            if _is_same_run(turn_by_run_id[run_id], session_id, owner)
        }

    def versions(self, runs: Sequence[AgentRun]) -> dict[UUID, int]:
        """Número de cada versão que respondeu."""
        version_ids = {run.version_id for run in runs if run.version_id}
        rows = self._session.execute(
            select(AgentConfigVersion.id, AgentConfigVersion.version_number).where(
                AgentConfigVersion.id.in_(version_ids)
            )
        )
        return {version_id: number for version_id, number in rows}

    def configs(self, runs: Sequence[AgentRun]) -> dict[UUID, AgentConfig]:
        config_ids = {run.agent_config_id for run in runs}
        rows = self._session.scalars(select(AgentConfig).where(AgentConfig.id.in_(config_ids)))
        return {config.id: config for config in rows}

    def channel_kind(self, session_id: str) -> str | None:
        """Canal da conversa, quando ela veio do WhatsApp ou do Slack."""
        try:
            conversation_id = UUID(session_id)
        except ValueError:
            return None
        kind: str | None = self._session.scalar(
            select(Channel.kind)
            .join(ChannelConversation, ChannelConversation.channel_id == Channel.id)
            .where(ChannelConversation.id == conversation_id)
        )
        return kind
