"""Envio contínuo da trilha de auditoria a um destino da instância (ADR-0062).

A trilha já é a fila: `audit_export.sent_seq` marca o último evento que o destino confirmou
com 2xx, e cada rodada manda o que vem depois, em lotes de JSON por linha.

O número do evento não nasce na inserção. Uma sequência daria o número antes do commit, e uma
transação lenta confirmaria o 7 depois de o cursor já ter passado pelo 8: o 7 nunca sairia.
Aqui quem envia numera o que já está confirmado, com a linha de `audit_export` travada. O
evento atrasado continua sem número e entra na vez assim que aparecer. Quem grava a trilha não
espera ninguém.

O envio não segura transação nem conexão durante o HTTP. No lugar da trava fica uma reserva com
prazo e senha: outra réplica só assume depois do prazo, e quem perdeu a vez não mexe no cursor.
"""

import json
import logging
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import uuid4

from sqlalchemy import ColumnElement, and_, delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.audit import exported
from app.db import get_engine
from app.evals import webhook
from app.models.audit import AuditEvent, AuditExport
from app.secrets import SecretsKeyMissing

logger = logging.getLogger(__name__)

EXPORT_ID = 1
BATCH_EVENT = "audit.batch"
TEST_EVENT = "audit.test"
CONTENT_TYPE = "application/x-ndjson"

MAX_BATCH_EVENTS = 500
MAX_BATCH_BYTES = 1_000_000

# prazo da requisição inteira; a reserva tem folga para o DNS e para gravar o resultado
DEADLINE_S = 30.0
LEASE = timedelta(minutes=3)
# espera depois da 1ª, 2ª... falha seguida; a última se repete até o destino voltar
RETRY_WAITS = tuple(timedelta(minutes=minutes) for minutes in (1, 2, 5, 15, 30, 60))
# a quinta falha seguida chega cerca de 25 minutos depois da primeira
ALERT_AFTER_FAILURES = 5
RETRY_ALERT = timedelta(hours=1)
# evento esperando há mais que isso, sem lote aceito nesse tempo, é falha na página de saúde
LATE_AFTER = timedelta(hours=1)
# tempo a mais que a retenção dá ao evento que o destino ainda não recebeu
RETENTION_GRACE = timedelta(days=30)
# depois disso a rodada para, para não prender o encerramento do processo; o poller continua
ROUND_S = 45.0
# a contagem da fila para aqui: a tela não precisa do número exato de uma fila enorme
COUNT_LIMIT = 10_000

FAILING, RECOVERED = "audit_export.failing", "audit_export.recovered"

Start = Literal["now", "beginning"]


# --- lote ---


@dataclass(frozen=True)
class _Batch:
    """Lote reservado, pronto para sair."""

    lease_token: str
    encrypted: str
    first_seq: int
    last_seq: int
    count: int
    body: bytes


def _line(event: AuditEvent) -> bytes:
    """Evento numa linha de JSON só com ASCII, para nenhum separador unicode quebrar a linha.

    O evento que sozinho passa do teto sai sem o detalhe e com `detail_omitted`: cortado em
    silêncio enganaria quem lê, e esperando seguraria os seguintes para sempre.
    """
    fields = {"id": str(event.id), "seq": event.seq, **exported(event)}
    line = json.dumps(fields, separators=(",", ":")).encode() + b"\n"
    if len(line) > MAX_BATCH_BYTES:
        fields |= {"detail": None, "detail_omitted": True}
        line = json.dumps(fields, separators=(",", ":")).encode() + b"\n"
    return line


def _read_lines(session: Session, export: AuditExport) -> tuple[list[int], bytes]:
    """Números e corpo do próximo lote, até o teto de eventos e de bytes."""
    numbers: list[int] = []
    body = bytearray()
    # cursor no servidor: um lote de detalhes grandes não vem inteiro para a memória
    events = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.seq > export.sent_seq)
        .order_by(AuditEvent.seq)
        .limit(export.batch_size)
        .execution_options(yield_per=50)
    )
    for event in events:
        line = _line(event)
        if numbers and len(body) + len(line) > MAX_BATCH_BYTES:
            break
        assert event.seq is not None
        numbers.append(event.seq)
        body += line
    events.close()
    return numbers, bytes(body)


def _started(export: AuditExport) -> ColumnElement[bool]:
    """Evento dentro do começo escolhido ao ligar."""
    if export.start_from is None:
        return AuditEvent.created_at.is_not(None)
    return AuditEvent.created_at >= export.start_from


_NUMBER = """
    WITH picked AS (
        SELECT id, created_at FROM audit_event
        WHERE seq IS NULL {since}
        ORDER BY created_at, id
        LIMIT :limit
        FOR UPDATE SKIP LOCKED
    ),
    ordered AS (
        SELECT id, row_number() OVER (ORDER BY created_at, id) AS position FROM picked
    )
    UPDATE audit_event SET seq = :last_seq + ordered.position
    FROM ordered WHERE audit_event.id = ordered.id
"""


def _number(session: Session, export: AuditExport) -> int:
    """Dá número aos próximos eventos confirmados. A linha de `audit_export` já está travada.

    SKIP LOCKED: linha que a exclusão de um titular está mudando fica para a próxima rodada,
    sem esperar por ela; continua sem número, então não se perde.
    """
    parameters: dict[str, Any] = {"limit": MAX_BATCH_EVENTS, "last_seq": export.last_seq}
    since = ""
    if export.start_from is not None:
        since = "AND created_at >= :start_from"
        parameters["start_from"] = export.start_from
    numbered = session.execute(text(_NUMBER.format(since=since)), parameters)
    count = int(getattr(numbered, "rowcount", 0) or 0)
    export.last_seq += count
    return count


def _claim(now: datetime) -> _Batch | None:
    """Reserva o próximo lote; None sem destino, sem evento, em espera ou com outra réplica."""
    with Session(get_engine()) as session:
        export = session.scalar(
            select(AuditExport)
            .where(
                AuditExport.id == EXPORT_ID,
                AuditExport.enabled,
                AuditExport.webhook_encrypted.is_not(None),
                or_(AuditExport.next_attempt_at.is_(None), AuditExport.next_attempt_at <= now),
                or_(AuditExport.lease_until.is_(None), AuditExport.lease_until <= now),
            )
            .with_for_update(skip_locked=True)
        )
        if export is None or export.webhook_encrypted is None:
            return None
        numbers, body = _read_lines(session, export)
        # só numera com a fila numerada vazia: destino parado não faz numerar a tabela inteira
        if not numbers and _number(session, export):
            numbers, body = _read_lines(session, export)
        if not numbers:
            session.commit()
            return None
        export.lease_token = str(uuid4())
        export.lease_until = now + LEASE
        batch = _Batch(
            export.lease_token,
            export.webhook_encrypted,
            numbers[0],
            numbers[-1],
            len(numbers),
            body,
        )
        session.commit()
        return batch


def _post(encrypted: str, event: str, body: bytes, delivery_id: str) -> str:
    """Uma tentativa; devolve a situação sem URL, segredo nem corpo da resposta."""
    try:
        return webhook.deliver(
            webhook.unseal(encrypted),
            event,
            body,
            attempts=1,
            delivery_id=delivery_id,
            content_type=CONTENT_TYPE,
            deadline_s=DEADLINE_S,
        )
    except SecretsKeyMissing:
        return "recusado: segredo não abre com as chaves configuradas"
    except Exception as exc:
        # a mensagem do erro pode citar a URL, que pode ter chave
        return f"erro: {type(exc).__name__}"


def _settle(batch: _Batch, result: str, now: datetime) -> bool:
    """Grava o resultado; True quando vale mandar o próximo lote em seguida."""
    with Session(get_engine()) as session:
        export = session.get(AuditExport, EXPORT_ID, with_for_update=True)
        if export is None or export.lease_token != batch.lease_token:
            # a reserva venceu e outra réplica assumiu: o cursor agora é dela
            return False
        export.lease_token = None
        export.lease_until = None
        keep_going = True
        if export.webhook_encrypted != batch.encrypted:
            # destino trocado ou removido durante o envio: o resultado era do antigo, e o novo
            # ainda precisa receber este lote
            keep_going = False
        elif result.startswith("HTTP 2"):
            export.sent_seq = batch.last_seq
            export.failures = 0
            export.next_attempt_at = None
            export.last_sent_at = now
            export.last_error = None
            export.last_error_at = None
        elif result == "HTTP 413" and batch.count > 1:
            # o destino aceita menos que o nosso teto: metade, sem contar como falha
            export.batch_size = batch.count // 2
        else:
            keep_going = False
            export.failures += 1
            export.last_error = result[:255]
            export.last_error_at = now
            export.next_attempt_at = now + RETRY_WAITS[min(export.failures, len(RETRY_WAITS)) - 1]
        session.commit()
        return keep_going


def send_next(now: datetime | None = None) -> bool:
    """Manda um lote; True quando pode haver outro para mandar em seguida.

    O lote é relido do banco a cada tentativa, então a exclusão de um titular entre uma e
    outra já sai com o pseudônimo.
    """
    batch = _claim(now or datetime.now(UTC))
    if batch is None:
        return False
    delivery_id = f"audit-{batch.first_seq}-{batch.last_seq}"
    result = _post(batch.encrypted, BATCH_EVENT, batch.body, delivery_id)
    return _settle(batch, result, now or datetime.now(UTC))


def send_round() -> None:
    """Manda lotes até esvaziar a fila, falhar ou acabar o tempo da rodada."""
    started = time.monotonic()
    try:
        while send_next() and time.monotonic() - started < ROUND_S:
            pass
    except Exception as exc:
        logger.warning("envio da trilha falhou", extra={"error_type": type(exc).__name__})


_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="audit-export")
_round: Future[None] | None = None


def wake() -> None:
    """Chamado pelo poller a cada minuto; rodada ainda em andamento não ganha outra."""
    global _round
    if _round is not None and not _round.done():
        return
    try:
        _round = _executor.submit(send_round)
    except RuntimeError:
        logger.info("envio da trilha fica para a próxima subida")


# --- destino ---


class StartNeeded(ValueError):
    """Destino novo sem dizer por onde começar, ou começo pedido com o envio em andamento."""


def locked(session: Session) -> AuditExport | None:
    """A linha do destino, travada; None quando nunca houve destino."""
    return session.get(AuditExport, EXPORT_ID, with_for_update=True)


def save_destination(session: Session, url: str, start: Start | None) -> tuple[AuditExport, str]:
    """Grava a URL e devolve o segredo novo; quem chama confirma a transação.

    Destino novo diz por onde começar. Trocar a URL continua do cursor, e o segredo é sempre
    outro: o endereço novo nunca recebe nada assinado com o do antigo.
    """
    encrypted, host, secret = webhook.seal(url)
    session.execute(insert(AuditExport).values(id=EXPORT_ID).on_conflict_do_nothing())
    export = locked(session)
    assert export is not None
    if export.webhook_encrypted is None:
        if start is None:
            raise StartNeeded("Escolha por onde começar: de agora em diante ou desde o início")
        # a hora do banco é a mesma que carimba os eventos
        export.start_from = session.scalar(select(func.now())) if start == "now" else None
        export.sent_seq = export.last_seq if start == "now" else 0
        export.enabled = True
        export.last_sent_at = None
        export.lost_events = 0
        export.lost_at = None
        export.alerted_at = None
        export.next_alert_at = None
    elif start is not None:
        raise StartNeeded(
            "O envio continua de onde parou. Para escolher outro começo, remova o destino e "
            "cadastre de novo"
        )
    export.webhook_encrypted = encrypted
    export.webhook_host = host
    export.batch_size = MAX_BATCH_EVENTS
    _retry_now(export)
    # a reserva em andamento fica: o endereço pode ser o mesmo, e dois envios se misturariam
    return export, secret


def _retry_now(export: AuditExport) -> None:
    export.failures = 0
    export.next_attempt_at = None
    export.last_error = None
    export.last_error_at = None


def set_enabled(export: AuditExport, enabled: bool) -> None:
    """Pausa ou retoma. Retomar tenta logo, com o lote no tamanho cheio de novo."""
    if enabled and not export.enabled:
        export.batch_size = MAX_BATCH_EVENTS
        _retry_now(export)
    export.enabled = enabled


def remove_destination(export: AuditExport) -> None:
    """Tira o destino; os números já dados ficam, e a retenção volta ao prazo normal."""
    export.webhook_encrypted = None
    export.webhook_host = None
    export.alerted_at = None
    export.next_alert_at = None
    _retry_now(export)


def send_test(encrypted: str) -> str:
    """Uma linha de teste, fora do cursor: não é evento da trilha e não tem `id` nem `seq`."""
    body = json.dumps({"test": True, "created_at": datetime.now(UTC).isoformat()}).encode()
    result = _post(encrypted, TEST_EVENT, body + b"\n", f"audit-test-{uuid4()}")
    if result.startswith("HTTP 2"):
        # o destino voltou: não espera o resto do recuo
        with Session(get_engine()) as session:
            session.execute(
                update(AuditExport)
                .where(AuditExport.id == EXPORT_ID, AuditExport.webhook_encrypted == encrypted)
                .values(next_attempt_at=None)
            )
            session.commit()
    return result


# --- situação ---


@dataclass(frozen=True)
class Backlog:
    """O que falta enviar; `count` para em COUNT_LIMIT + 1."""

    count: int
    oldest_at: datetime | None

    def count_text(self) -> str:
        if self.count > COUNT_LIMIT:
            return "Mais de 10 mil eventos"
        return "1 evento" if self.count == 1 else f"{self.count} eventos"


@dataclass(frozen=True)
class ExportState:
    """Situação do envio, sem URL nem segredo."""

    host: str
    enabled: bool
    start_from: datetime | None
    last_sent_at: datetime | None
    sent_seq: int
    failures: int
    last_error: str | None
    last_error_at: datetime | None
    next_attempt_at: datetime | None
    lost_events: int
    lost_at: datetime | None
    backlog: Backlog


def _backlog(session: Session, export: AuditExport) -> Backlog:
    """Conta e data da fila em duas consultas, cada uma no próprio índice e com limite."""
    numbered = AuditEvent.seq > export.sent_seq
    unnumbered = and_(AuditEvent.seq.is_(None), _started(export))
    count = 0
    oldest: list[datetime] = []
    for condition, order in ((numbered, AuditEvent.seq), (unnumbered, AuditEvent.created_at)):
        waiting = select(AuditEvent.id).where(condition).limit(COUNT_LIMIT + 1).subquery()
        count += session.scalar(select(func.count()).select_from(waiting)) or 0
        first = session.scalar(
            select(AuditEvent.created_at).where(condition).order_by(order).limit(1)
        )
        if first is not None:
            oldest.append(first)
    return Backlog(min(count, COUNT_LIMIT + 1), min(oldest, default=None))


def read_state(session: Session) -> ExportState | None:
    """Situação do destino; None quando não há um."""
    export = session.get(AuditExport, EXPORT_ID)
    if export is None or export.webhook_encrypted is None:
        return None
    return ExportState(
        host=export.webhook_host or "",
        enabled=export.enabled,
        start_from=export.start_from,
        last_sent_at=export.last_sent_at,
        sent_seq=export.sent_seq,
        failures=export.failures,
        last_error=export.last_error,
        last_error_at=export.last_error_at,
        next_attempt_at=export.next_attempt_at,
        lost_events=export.lost_events,
        lost_at=export.lost_at,
        backlog=_backlog(session, export),
    )


# --- retenção ---


def unsent_filter(session: Session) -> ColumnElement[bool] | None:
    """Condição do evento que o destino ainda não confirmou; None sem destino.

    Trava a linha do destino até o fim da transação de quem apaga: o cursor não anda enquanto
    se decide o que foi perdido.
    """
    export = locked(session)
    if export is None or export.webhook_encrypted is None:
        return None
    # cada lado testa o nulo: `seq > x` sozinho daria nulo, e o NOT de quem usa também
    return or_(
        and_(AuditEvent.seq.is_(None), _started(export)),
        and_(AuditEvent.seq.is_not(None), AuditEvent.seq > export.sent_seq),
    )


def drop_overdue(
    session: Session, waiting: ColumnElement[bool], cutoff: datetime, now: datetime
) -> int:
    """Apaga o não enviado que passou também da folga e registra quantos se perderam."""
    result = session.execute(
        delete(AuditEvent).where(AuditEvent.created_at < cutoff - RETENTION_GRACE, waiting)
    )
    lost = int(getattr(result, "rowcount", 0) or 0)
    if lost:
        session.execute(
            update(AuditExport)
            .where(AuditExport.id == EXPORT_ID)
            .values(lost_events=AuditExport.lost_events + lost, lost_at=now)
        )
        logger.warning("trilha apagada sem o destino receber", extra={"count": lost})
    return lost


# --- aviso ---


def _notice(event: str, export: AuditExport) -> tuple[dict[str, Any], str]:
    """Dados e texto do aviso, com o host e a situação, nunca a URL."""
    data = {
        "host": export.webhook_host,
        "failures": export.failures,
        "last_error": export.last_error,
        "last_sent_at": export.last_sent_at.isoformat() if export.last_sent_at else None,
    }
    if event == RECOVERED:
        return data, f"O envio da trilha de auditoria para {export.webhook_host} voltou."
    return data, (
        f"O envio da trilha de auditoria para {export.webhook_host} falhou "
        f"{export.failures} vezes seguidas ({export.last_error}). Os eventos continuam "
        "guardados e saem quando o destino voltar. Confira em Auditoria."
    )


def check_audit_export(session: Session, now: datetime) -> str | None:
    """Rodada do poller: um aviso quando o envio para e outro quando volta.

    A tentativa é reservada antes, para duas réplicas não avisarem juntas, e só conta quando
    algum destino de aviso recebe; sem isso, tenta de novo em uma hora.
    """
    from app.alerts import broadcast, destinations_for

    export = session.get(AuditExport, EXPORT_ID)
    if export is None or export.webhook_encrypted is None or not export.enabled:
        return None
    same_state: ColumnElement[bool]
    if export.alerted_at is None:
        if export.failures < ALERT_AFTER_FAILURES:
            return None
        event, same_state = FAILING, AuditExport.alerted_at.is_(None)
    else:
        # trocar a URL zera as falhas: só um lote aceito depois do aviso conta como volta
        came_back = export.failures == 0 and (
            export.last_sent_at is not None and export.last_sent_at > export.alerted_at
        )
        if not came_back:
            return None
        event, same_state = RECOVERED, AuditExport.alerted_at == export.alerted_at
    data, message = _notice(event, export)
    subscribed = bool(destinations_for(session, event))
    if not subscribed and event == FAILING:
        return None
    claimed = session.execute(
        update(AuditExport)
        .where(
            AuditExport.id == EXPORT_ID,
            same_state,
            or_(AuditExport.next_alert_at.is_(None), AuditExport.next_alert_at <= now),
        )
        .values(next_alert_at=now + RETRY_ALERT)
    )
    session.commit()
    if not getattr(claimed, "rowcount", 0):
        return None
    # sem quem assine a volta, o estado fecha do mesmo jeito: senão a próxima parada não avisa
    if subscribed and broadcast(session, event, data, message) == 0:
        return None
    session.execute(
        update(AuditExport)
        .where(AuditExport.id == EXPORT_ID)
        .values(alerted_at=now if event == FAILING else None, next_alert_at=None)
    )
    session.commit()
    return event if subscribed else None
