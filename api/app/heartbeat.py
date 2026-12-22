"""Batimento das partes da instância que rodam sem ninguém olhando (ADR-0053).

Cada parte grava a própria última rodada, e a página de saúde só lê. Com mais de uma
réplica vale a batida mais recente: basta uma delas rodando.
"""

import logging
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_engine
from app.models.instance import InstanceHeartbeat

logger = logging.getLogger(__name__)

# rodada do poller de avisos mais velha que isso: o laço morreu ou travou (OPS-05)
POLLER_STALE_S = 600

HeartbeatPart = Literal["poller", "ingest_worker", "retention"]


def beat(part: HeartbeatPart, *, succeeded: bool = True, now: datetime | None = None) -> None:
    """Grava a rodada da parte. Nunca levanta: a saúde não pode parar o trabalho que ela mede."""
    column = "last_ok_at" if succeeded else "last_failed_at"
    values = {column: now or datetime.now(UTC)}
    try:
        with Session(get_engine()) as session:
            session.execute(
                insert(InstanceHeartbeat)
                .values(part=part, **values)
                .on_conflict_do_update(index_elements=[InstanceHeartbeat.part], set_=values)
            )
            session.commit()
    except Exception as exc:
        logger.warning(
            "batimento não gravado", extra={"part": part, "error_type": type(exc).__name__}
        )
