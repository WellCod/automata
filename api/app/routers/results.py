"""Página de resultados (ADR-0054): números do período para quem paga, sem conteúdo."""

import csv
import io
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict

from app.authz import Scope, require_scopes
from app.csv_cells import safe_cell
from app.db import SessionDep
from app.feedback import REASON_LABELS
from app.repositories.results import MIN_FOR_RATE, ResultRow, ResultsRepository
from app.routers.metrics import RangeDep

router = APIRouter(
    prefix="/api/v1/results",
    tags=["results"],
    dependencies=[Depends(require_scopes(Scope.METRICS_READ))],
)


class ResultItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    # vazio na linha do total
    config_id: UUID | None
    name: str
    kind: str
    conversations: int
    runs: int
    # só as chamadas de modelo com preço conhecido
    cost: float | None
    cost_per_conversation: float | None
    cost_events: int
    unpriced_events: int
    good: int
    bad: int
    # vazia com menos avaliações que `min_for_rate`
    satisfaction: float | None
    reasons: dict[str, int]
    team_good: int
    team_bad: int
    # só conversas de canal: nas outras não existe passagem para atendente
    channel_conversations: int
    without_attendant: int
    resolution: float | None


class ResultTopic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    base_id: UUID
    name: str
    answers: int
    unanswered: int


class Results(BaseModel):
    start: date
    end: date
    min_for_rate: int
    total: ResultItem
    items: list[ResultItem]
    topics: list[ResultTopic]


@router.get("", response_model=Results)
def get_results(session: SessionDep, window: RangeDep, agent_id: UUID | None = None) -> Results:
    """Volume, custo, satisfação, atendimento e temas do período, por recurso e no total."""
    repo = ResultsRepository(session, window, agent_id)
    total, items = repo.rows()
    return Results(
        start=window.start,
        end=window.end,
        min_for_rate=MIN_FOR_RATE,
        total=ResultItem.model_validate(total),
        items=[ResultItem.model_validate(item) for item in items],
        topics=[ResultTopic.model_validate(topic) for topic in repo.topics()],
    )


_COLUMNS = [
    "inicio_utc",
    "fim_utc",
    "recurso_id",
    "recurso",
    "tipo",
    "conversas",
    "execucoes",
    "custo_conhecido_usd",
    "custo_por_conversa_usd",
    "eventos_sem_preco",
    "avaliacoes_boas",
    "avaliacoes_ruins",
    "satisfacao",
    "conversas_de_canal",
    "sem_atendente",
    "resolucao_sem_atendente",
]


@router.get("/export", response_class=Response)
def export_results(session: SessionDep, window: RangeDep, agent_id: UUID | None = None) -> Response:
    """Os mesmos números em CSV, uma linha por recurso e a do total no fim."""
    total, items = ResultsRepository(session, window, agent_id).rows()
    total.name = "Total"
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow([*_COLUMNS, *(f"ruins_{reason}" for reason in REASON_LABELS)])
    for row in [*items, total]:
        writer.writerow([window.start, window.end, *_cells(row)])
    filename = f"resultados-{window.start}-{window.end}.csv"
    return Response(
        "\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _cells(row: ResultRow) -> list[object]:
    return [
        row.config_id,
        safe_cell(row.name),
        row.kind,
        row.conversations,
        row.runs,
        row.cost,
        row.cost_per_conversation,
        row.unpriced_events,
        row.good,
        row.bad,
        row.satisfaction,
        row.channel_conversations,
        row.without_attendant,
        row.resolution,
        *(row.reasons.get(reason, 0) for reason in REASON_LABELS),
    ]
