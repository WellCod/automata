"""Webhook de saída das integrações (ADR-0057): evento gravado, entrega em segundo plano.

O evento entra em `integration_delivery` na mesma transação do que aconteceu, e quem
responde ao usuário não espera o destino. Um executor pequeno entrega logo depois; o poller
retoma o que ficou para trás. A entrega é ao menos uma vez: o id dela, igual em todas as
tentativas, deixa o destino descartar a repetição. O corpo leva só ids e situação.
"""

import logging
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.db import get_engine
from app.evals import webhook
from app.integrations import INTEGRATION_PREFIX
from app.models.config import AgentConfig
from app.models.integration import Integration, IntegrationDelivery
from app.secrets import SecretsKeyMissing

logger = logging.getLogger(__name__)

RUN_FINISHED = "run.finished"
RUN_PAUSED = "run.paused"
HANDED_OFF = "conversation.handed_off"
TEST = "webhook.test"

PENDING, DELIVERED, FAILED = "pending", "delivered", "failed"

# espera antes de cada nova tentativa; depois da última, a entrega falha de vez
RETRY_WAITS = tuple(timedelta(minutes=minutes) for minutes in (1, 5, 30, 120, 360))
# prazo de quem reservou a entrega: se o processo cair, outra réplica a retoma
LEASE = timedelta(minutes=2)
# prazo da tentativa inteira, menor que o da reserva: um destino que manda um byte por vez
# nunca estoura o prazo de cada operação e prenderia um dos executores
DEADLINE_S = 30.0
# entrega encerrada fica uns dias para conferência e sai
KEEP_FINISHED = timedelta(days=7)
WORKERS = 4

_executor = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="outbound")
# destino lento ocupa uma vaga só: as outras integrações seguem pelas demais
_busy: set[UUID] = set()
_busy_lock = threading.Lock()


def _enqueue(
    session: Session,
    integration: Integration,
    event: str,
    data: dict[str, Any],
    text: str,
    session_id: str | None,
) -> None:
    """Grava a entrega com o corpo pronto; quem chama confirma a transação."""
    delivery_id = uuid4()
    body = webhook.body_for(
        event,
        {"delivery_id": str(delivery_id), "integration_id": str(integration.id), **data},
        text,
    )
    session.add(
        IntegrationDelivery(
            id=delivery_id,
            integration_id=integration.id,
            event=event,
            body=body.decode(),
            session_id=session_id,
            status=PENDING,
            next_attempt_at=datetime.now(UTC),
        )
    )


def _subscribed(event: str) -> Any:
    """Integração ativa com webhook que pediu este evento."""
    return (
        Integration.revoked_at.is_(None)
        & Integration.webhook_encrypted.is_not(None)
        & Integration.webhook_events.contains([event])
    )


def emit_run(
    session: Session,
    *,
    config_id: UUID,
    user_id: str,
    run_id: str | None,
    session_id: str | None,
    status: str,
    parent_run_id: str | None = None,
    eval_run_id: UUID | None = None,
) -> bool:
    """Evento do run de uma integração; True quando há o que entregar.

    Só o run que a integração pediu: etapa de workflow e caso da suíte não são resposta a
    ninguém. O id do usuário final não vai no corpo.
    """
    if run_id is None or parent_run_id is not None or eval_run_id is not None:
        return False
    if not user_id.startswith(INTEGRATION_PREFIX):
        return False
    try:
        integration_id = UUID(user_id.removeprefix(INTEGRATION_PREFIX))
    except ValueError:
        return False
    event = RUN_PAUSED if status == "paused" else RUN_FINISHED
    integration = session.scalar(
        select(Integration).where(Integration.id == integration_id, _subscribed(event))
    )
    if integration is None:
        return False
    data = {
        "config_id": str(config_id),
        "config_kind": session.scalar(select(AgentConfig.kind).where(AgentConfig.id == config_id)),
        "run_id": run_id,
        "session_id": session_id,
        "status": status,
    }
    what = "espera uma decisão" if event == RUN_PAUSED else f"terminou: {status}"
    _enqueue(session, integration, event, data, f"Execução {run_id} {what}.", session_id)
    return True


def emit_handoff(
    session: Session, *, config_id: UUID, channel_id: UUID, conversation_id: UUID
) -> bool:
    """Conversa de canal que passou para uma pessoa, a cada integração que usa o config dele."""
    key = [str(config_id)]
    integrations = session.scalars(
        select(Integration).where(
            _subscribed(HANDED_OFF),
            or_(
                Integration.agent_ids.contains(key),
                Integration.team_ids.contains(key),
                Integration.workflow_ids.contains(key),
            ),
        )
    ).all()
    data = {
        "config_id": str(config_id),
        "channel_id": str(channel_id),
        "conversation_id": str(conversation_id),
        "status": "human",
    }
    text = f"Conversa {conversation_id} passou para um atendente."
    for integration in integrations:
        _enqueue(session, integration, HANDED_OFF, data, text, str(conversation_id))
    return bool(integrations)


@contextmanager
def guarded(session: Session, what: str) -> Iterator[None]:
    """Savepoint do evento: webhook com problema não desfaz o run nem a passagem."""
    try:
        with session.begin_nested():
            yield
    except Exception as exc:
        logger.error(
            "evento de webhook não gravado",
            extra={"event": what, "error_type": type(exc).__name__},
        )


def wake(jobs: int = 1) -> None:
    """Acorda o executor depois do commit; no fim do processo, o poller da próxima subida faz."""
    try:
        for _ in range(jobs):
            _executor.submit(_work)
    except RuntimeError:
        logger.info("entrega de webhook fica para a próxima subida")


def poll() -> None:
    """Rodada do poller: limpa as antigas e retoma as vencidas, sem esperar os destinos."""
    with Session(get_engine()) as session:
        session.execute(
            delete(IntegrationDelivery).where(
                IntegrationDelivery.finished_at < datetime.now(UTC) - KEEP_FINISHED
            )
        )
        session.commit()
    wake(WORKERS)


def _work() -> None:
    """Uma entrega por vez; se havia alguma, volta para a fila do executor."""
    try:
        if deliver_next():
            wake()
    except Exception as exc:
        logger.warning("entrega de webhook falhou", extra={"error_type": type(exc).__name__})


@dataclass(frozen=True)
class _Claimed:
    """Entrega reservada para uma tentativa, com o webhook ainda cifrado."""

    delivery_id: UUID
    integration_id: UUID
    event: str
    body: str
    attempts: int
    encrypted: str | None


def _claim(now: datetime) -> _Claimed | None:
    """Reserva a próxima entrega vencida; SKIP LOCKED separa as réplicas."""
    with _busy_lock, Session(get_engine()) as session:
        row = session.scalar(
            select(IntegrationDelivery)
            .where(
                IntegrationDelivery.status == PENDING,
                IntegrationDelivery.next_attempt_at <= now,
                IntegrationDelivery.integration_id.not_in(_busy),
            )
            .order_by(IntegrationDelivery.next_attempt_at, IntegrationDelivery.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row is None:
            return None
        row.attempts += 1
        row.next_attempt_at = now + LEASE
        integration = session.get(Integration, row.integration_id)
        active = integration is not None and integration.revoked_at is None
        claimed = _Claimed(
            row.id,
            row.integration_id,
            row.event,
            row.body,
            row.attempts,
            integration.webhook_encrypted if integration is not None and active else None,
        )
        session.commit()
        _busy.add(claimed.integration_id)
        return claimed


def _is_final(result: str) -> bool:
    """4xx não melhora repetindo, menos o prazo (408) e o limite do destino (429)."""
    return result.startswith("HTTP 4") and result not in ("HTTP 408", "HTTP 429")


def _send(claimed: _Claimed) -> str:
    if claimed.encrypted is None:
        return "webhook removido"
    try:
        target = webhook.unseal(claimed.encrypted)
    except SecretsKeyMissing:
        return "recusado: segredo não abre com as chaves configuradas"
    return webhook.deliver(
        target,
        claimed.event,
        claimed.body.encode(),
        attempts=1,
        delivery_id=str(claimed.delivery_id),
        deadline_s=DEADLINE_S,
    )


def deliver_next(now: datetime | None = None) -> bool:
    """Tenta uma entrega vencida e grava o resultado; False quando não havia nenhuma."""
    claimed = _claim(now or datetime.now(UTC))
    if claimed is None:
        return False
    try:
        result = _send(claimed)
        _settle(claimed, result, now or datetime.now(UTC))
    finally:
        with _busy_lock:
            _busy.discard(claimed.integration_id)
    return True


def _settle(claimed: _Claimed, result: str, now: datetime) -> None:
    """Encerra a entrega ou marca a próxima tentativa, e mostra o resultado na integração."""
    delivered = result.startswith("HTTP 2")
    exhausted = claimed.attempts > len(RETRY_WAITS)
    with Session(get_engine()) as session:
        row = session.get(IntegrationDelivery, claimed.delivery_id, with_for_update=True)
        if row is not None:
            row.last_result = result[:255]
            if delivered or exhausted or claimed.encrypted is None or _is_final(result):
                row.status = DELIVERED if delivered else FAILED
                row.finished_at = now
            else:
                row.next_attempt_at = now + RETRY_WAITS[claimed.attempts - 1]
                # destino fora do ar: as outras entregas dele esperam em vez de falhar em fila
                session.execute(
                    update(IntegrationDelivery)
                    .where(
                        IntegrationDelivery.integration_id == claimed.integration_id,
                        IntegrationDelivery.status == PENDING,
                        IntegrationDelivery.id != claimed.delivery_id,
                        IntegrationDelivery.next_attempt_at < now + RETRY_WAITS[0],
                    )
                    .values(next_attempt_at=now + RETRY_WAITS[0])
                )
        if claimed.encrypted is not None:
            record_result(session, claimed.integration_id, result, now)
        session.commit()


def record_result(session: Session, integration_id: UUID, result: str, now: datetime) -> None:
    """Último resultado do webhook, mostrado na página Integrações."""
    session.execute(
        update(Integration)
        .where(Integration.id == integration_id)
        .values(webhook_last_status=result[:255], webhook_last_at=now)
    )


def remove(session: Session, integration: Integration) -> None:
    """Tira o webhook e o que ainda ia sair por ele; quem chama confirma a transação."""
    integration.webhook_encrypted = None
    integration.webhook_host = None
    integration.webhook_events = []
    integration.webhook_last_status = None
    integration.webhook_last_at = None
    session.execute(
        delete(IntegrationDelivery).where(
            IntegrationDelivery.integration_id == integration.id,
            IntegrationDelivery.status == PENDING,
        )
    )


def send_test(encrypted: str) -> str:
    """Evento de teste, uma tentativa e sem fila: a tela mostra o resultado na hora."""
    delivery_id = str(uuid4())
    body = webhook.body_for(
        TEST, {"delivery_id": delivery_id}, "Teste do webhook: a entrega está funcionando."
    )
    return webhook.deliver(
        webhook.unseal(encrypted),
        TEST,
        body,
        attempts=1,
        delivery_id=delivery_id,
        deadline_s=DEADLINE_S,
    )
