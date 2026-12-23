"""Envio contínuo da trilha a um destino externo (ADR-0062)."""

import csv
import io
import json
import os
import threading
import time
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.test_audit import OWNER, _h, _pair

PATH = "/api/v1/audit/destination"


class Siem:
    """Destino falso: guarda o que chega e responde o que o teste mandar."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        # situação por requisição; o teste troca para falhar, demorar ou ler o banco no meio
        self.answer: Callable[[bytes], int] = lambda body: 200
        siem = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                body = self.rfile.read(int(self.headers["Content-Length"]))
                headers = {name.lower(): value for name, value in self.headers.items()}
                siem.requests.append({"headers": headers, "body": body, "path": self.path})
                status = siem.answer(body)
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/outro")
                self.end_headers()

            def log_message(self, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/coleta"

    def events(self) -> list[dict[str, Any]]:
        """Todos os eventos recebidos, na ordem de chegada."""
        return [
            json.loads(line)
            for request in self.requests
            if request["headers"]["x-automata-event"] == "audit.batch"
            for line in request["body"].splitlines()
        ]

    def actions(self) -> list[str]:
        return [str(event["action"]) for event in self.events()]


@pytest.fixture(scope="module")
def siem() -> Generator[Siem]:
    receiver = Siem()
    yield receiver
    receiver.server.shutdown()


@pytest.fixture(scope="module")
def client() -> Generator[TestClient]:
    private, public = _pair()
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        env = {
            "DATABASE_URL": pg.get_connection_url().replace("psycopg2", "psycopg"),
            "JWT_PRIVATE_KEY": private,
            "JWT_PUBLIC_KEY": public,
            "MCP_SECRETS_KEY": Fernet.generate_key().decode(),
            # o destino falso é http em 127.0.0.1: só passa pela lista de liberados
            "MCP_ALLOWED_HOSTS": "127.0.0.1",
            "DEMO_REPLAY": "true",
        }
        old = {name: os.environ.get(name) for name in env}
        os.environ.update(env)
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        from app.main import create_app

        app = create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=False)
        with TestClient(app) as test_client:
            yield test_client
        for name, value in old.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
def clean(client: TestClient, siem: Siem) -> None:
    from app.models.alert import AlertDestination

    with _session() as session:
        session.execute(text("TRUNCATE audit_event, audit_export"))
        session.execute(AlertDestination.__table__.delete())  # type: ignore[attr-defined]
        session.commit()
    siem.requests.clear()
    siem.answer = lambda body: 200


def _session() -> Session:
    from app.db import get_engine

    return Session(get_engine())


def _owner() -> dict[str, str]:
    return _h("owner", OWNER)


def _record(action: str, actor: str = "owner", detail: dict[str, Any] | None = None) -> None:
    from app.audit import record

    record(
        actor=actor,
        action=action,
        params={},
        status_code=200,
        ip="203.0.113.7",
        request_id="r1",
        detail=detail,
    )


def _connect(siem: Siem, start: str = "now") -> str:
    """Liga o destino sem passar pela rota, que gravaria os próprios eventos na trilha."""
    from app.audit_export import save_destination

    with _session() as session:
        _, secret = save_destination(session, siem.url, start)  # type: ignore[arg-type]
        session.commit()
    return secret


def _export() -> Any:
    from app.models.audit import AuditExport

    with _session() as session:
        row = session.get(AuditExport, 1)
        assert row is not None
        session.expunge(row)
        return row


def _send_all(now: datetime | None = None) -> None:
    from app.audit_export import send_next

    while send_next(now):
        pass


# --- nenhum evento perdido, em ordem ---


def test_transacao_lenta_nao_perde_o_evento(client: TestClient, siem: Siem) -> None:
    """Quem inseriu antes e confirmou depois sai, mesmo com o cursor já adiante."""
    from app.audit_export import send_next
    from app.models.audit import AuditEvent

    _connect(siem)
    with _session() as slow:
        slow.add(AuditEvent(action="lenta", status_code=200))
        slow.flush()  # inserida, sem commit
        _record("rápida")
        assert send_next()
        assert siem.actions() == ["rápida"]
        assert _export().sent_seq == 1
        # nada a mandar enquanto a lenta não confirma, e o envio não espera por ela
        assert not send_next()
        slow.commit()
    _send_all()
    assert siem.actions() == ["rápida", "lenta"]
    assert [event["seq"] for event in siem.events()] == [1, 2]


def test_gravacoes_concorrentes_durante_o_envio(client: TestClient, siem: Siem) -> None:
    """Quatro conexões gravando, com commits fora de ordem, e o envio rodando ao mesmo tempo."""
    from app.models.audit import AuditEvent

    _connect(siem)
    writing = threading.Event()
    writing.set()

    def sender() -> None:
        while writing.is_set():
            _send_all()

    def writer(name: int) -> None:
        for position in range(25):
            with _session() as session:
                session.add(AuditEvent(action=f"{name}-{position}", status_code=200))
                session.flush()
                time.sleep(0.001 * ((position * 7 + name * 3) % 9))
                session.commit()

    sending = threading.Thread(target=sender)
    sending.start()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(writer, range(4)))
    writing.clear()
    sending.join()
    _send_all()
    expected = {f"{name}-{position}" for name in range(4) for position in range(25)}
    assert len(siem.actions()) == 100 and set(siem.actions()) == expected
    assert [event["seq"] for event in siem.events()] == list(range(1, 101))


def test_linha_travada_por_outra_transacao_sai_depois(client: TestClient, siem: Siem) -> None:
    """A exclusão de um titular segura linhas: o envio segue sem esperar e volta a elas."""
    from app.models.audit import AuditEvent

    _connect(siem)
    _record("presa", actor="pessoa-1")
    _record("livre")
    with _session() as erasing:
        erasing.execute(
            update(AuditEvent).where(AuditEvent.actor == "pessoa-1").values(actor="apagado:1")
        )
        _send_all()
        assert siem.actions() == ["livre"]
        erasing.commit()
    _send_all()
    assert siem.actions() == ["livre", "presa"]
    assert siem.events()[1]["actor"] == "apagado:1"


# --- entrega ---


def test_lote_assinado_com_o_conteudo_do_csv(client: TestClient, siem: Siem) -> None:
    from app.evals.webhook import sign

    secret = _connect(siem)
    _record("=SOMA(1)", detail={"before": None, "after": {"host": "a\u2028b"}})
    _record("segunda")
    _send_all()
    [request] = siem.requests
    headers = request["headers"]
    assert headers["content-type"] == "application/x-ndjson"
    assert headers["x-automata-event"] == "audit.batch"
    assert headers["x-automata-delivery"] == "audit-1-2"
    assert headers["x-automata-signature"] == sign(secret, request["body"])
    # nenhum separador unicode no corpo: uma linha por evento em qualquer leitor
    assert len(request["body"].decode().splitlines()) == 2

    exported = client.get("/api/v1/audit/export", headers=_owner())
    rows = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig")), delimiter=";"))
    columns = {
        "quando": "created_at",
        "quem": "actor",
        "acao": "action",
        "config": "config_id",
        "status": "status_code",
        "ip": "ip",
        "request_id": "request_id",
        "detalhe": "detail",
    }
    sent = list(reversed(siem.events()))
    assert set(sent[0]) == {"id", "seq", *columns.values()}
    for row, event in zip(rows, sent, strict=True):
        for column, field in columns.items():
            value = event[field]
            as_text = json.dumps(value, ensure_ascii=False) if field == "detail" else str(value)
            # só o CSV neutraliza fórmula
            expected = "" if value is None else as_text
            assert row[column] == ("'" + expected if expected.startswith("=") else expected)


@pytest.mark.parametrize("status", [302, 400, 404, 429, 500])
def test_cursor_so_anda_com_2xx(client: TestClient, siem: Siem, status: int) -> None:
    from app.audit_export import send_next

    _connect(siem)
    _record("primeira")
    siem.answer = lambda body: status
    now = datetime.now(UTC)
    assert not send_next(now)
    state = _export()
    assert (state.sent_seq, state.failures, state.last_error) == (0, 1, f"HTTP {status}")
    # nem com 4xx desiste, e o redirecionamento não é seguido
    assert [request["path"] for request in siem.requests] == ["/coleta"]
    # antes da hora não tenta
    assert not send_next(now + timedelta(seconds=59))
    assert len(siem.requests) == 1

    siem.answer = lambda body: 204
    _record("segunda")
    _send_all(now + timedelta(minutes=1))
    # o primeiro evento volta com o mesmo id, e a ordem se mantém
    events = siem.events()
    assert [event["action"] for event in events] == ["primeira", "primeira", "segunda"]
    assert events[0] == events[1]
    state = _export()
    assert (state.sent_seq, state.failures, state.last_error) == (2, 0, None)


def test_recuo_cresce_ate_uma_hora(client: TestClient, siem: Siem) -> None:
    from app.audit_export import RETRY_WAITS, send_next

    _connect(siem)
    _record("x")
    siem.answer = lambda body: 503
    now = datetime.now(UTC)
    waits = []
    for _ in range(8):
        assert not send_next(now)
        next_attempt = _export().next_attempt_at
        waits.append(next_attempt - now)
        now = next_attempt
    assert waits == [*RETRY_WAITS, RETRY_WAITS[-1], RETRY_WAITS[-1]]


def test_duas_replicas_nao_mandam_em_paralelo(client: TestClient, siem: Siem) -> None:
    from app import audit_export

    _connect(siem)
    _record("a")
    _record("b")
    busy = 0
    peak = 0
    lock = threading.Lock()

    def slow(body: bytes) -> int:
        nonlocal busy, peak
        with lock:
            busy += 1
            peak = max(peak, busy)
        _record("durante") if len(siem.requests) < 5 else None
        time.sleep(0.05)
        with lock:
            busy -= 1
        return 200

    siem.answer = slow
    # cada `send_next` é uma réplica: não há estado em memória entre elas
    with ThreadPoolExecutor(6) as pool:
        for _ in range(8):
            list(pool.map(lambda _: audit_export.send_next(), range(6)))
    assert peak == 1
    numbers = [event["seq"] for event in siem.events()]
    assert numbers == sorted(set(numbers)) and len(numbers) == 6


def test_queda_no_meio_e_retomada(client: TestClient, siem: Siem) -> None:
    from app import audit_export

    _connect(siem)
    _record("a")
    now = datetime.now(UTC)
    batch = audit_export._claim(now)
    assert batch is not None
    # caiu depois de reservar: até o prazo ninguém manda, depois qualquer réplica retoma
    assert not audit_export.send_next(now + timedelta(minutes=1))
    assert siem.requests == []
    assert audit_export.send_next(now + audit_export.LEASE)
    assert siem.actions() == ["a"]
    _record("b")
    _send_all(now + audit_export.LEASE)
    # a dona antiga acorda tarde: não mexe no cursor que já andou
    assert not audit_export._settle(batch, "HTTP 500", now)
    state = _export()
    assert (state.sent_seq, state.failures) == (2, 0)


def test_envio_nao_segura_transacao_nem_quem_grava(client: TestClient, siem: Siem) -> None:
    _connect(siem)
    _record("a")
    open_transactions: list[int] = []

    def inspect(body: bytes) -> int:
        with _session() as session:
            open_transactions.append(
                session.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity WHERE xact_start IS NOT NULL "
                        "AND datname = current_database() AND pid <> pg_backend_pid() "
                        "AND backend_type = 'client backend'"
                    )
                )
                or 0
            )
            session.execute(text("SET lock_timeout = '500ms'"))
            session.execute(
                text(
                    "INSERT INTO audit_event (id, action, status_code) "
                    "VALUES (gen_random_uuid(), 'durante', 200)"
                )
            )
            session.commit()
        return 500

    siem.answer = inspect
    _send_all()
    assert open_transactions == [0]


# --- tamanho ---


def test_lote_limitado_em_quantidade_e_bytes(
    client: TestClient, siem: Siem, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import audit_export

    monkeypatch.setattr(audit_export, "MAX_BATCH_EVENTS", 4)
    monkeypatch.setattr(audit_export, "MAX_BATCH_BYTES", 2000)
    _connect(siem)
    for position in range(6):
        _record(f"curta-{position}")
    _record("média", detail={"texto": "x" * 1500})
    _record("gigante", detail={"texto": "x" * 5000})
    _record("última")
    _send_all()
    sizes = [len(request["body"].splitlines()) for request in siem.requests]
    assert max(sizes) <= 4
    assert all(len(request["body"]) <= 2000 for request in siem.requests)
    # o evento que sozinho passa do teto sai sem o detalhe, avisando, e não segura os outros
    events = siem.events()
    assert [event["seq"] for event in events] == list(range(1, 10))
    giant = next(event for event in events if event["action"] == "gigante")
    assert giant["detail"] is None and giant["detail_omitted"] is True
    assert all("detail_omitted" not in event for event in events if event != giant)


def test_destino_com_teto_menor_recebe_em_lotes_menores(client: TestClient, siem: Siem) -> None:
    _connect(siem)
    for position in range(8):
        _record(f"e{position}")
    siem.answer = lambda body: 413 if len(body.splitlines()) > 2 else 200
    _send_all()
    accepted = [request for request in siem.requests if len(request["body"].splitlines()) <= 2]
    assert sum(len(request["body"].splitlines()) for request in accepted) == 8
    assert _export().failures == 0 and _export().sent_seq == 8


def test_consultas_do_envio_usam_indice(client: TestClient, siem: Siem) -> None:
    """Com 300 mil eventos: em tabela pequena o Postgres lê em sequência porque sai mais barato."""
    from app.audit_export import read_state

    with _session() as session:
        session.execute(
            text(
                "INSERT INTO audit_event (id, action, status_code, created_at) "
                "SELECT gen_random_uuid(), 'antiga', 200, now() - n * interval '1 minute' "
                "FROM generate_series(1, 300000) AS n"
            )
        )
        session.commit()
        session.execute(text("ANALYZE audit_event"))
        session.commit()
    _connect(siem, start="beginning")
    statements: list[tuple[str, Any]] = []
    from sqlalchemy import event as sa_event

    from app.db import get_engine

    def keep(conn: Any, cursor: Any, statement: str, parameters: Any, *rest: Any) -> None:
        if "audit_event" in statement and not statement.startswith("EXPLAIN"):
            statements.append((statement, parameters))

    from app.audit_export import send_next

    sa_event.listen(get_engine(), "before_cursor_execute", keep)
    try:
        assert send_next()
        with _session() as session:
            state = read_state(session)
    finally:
        sa_event.remove(get_engine(), "before_cursor_execute", keep)
    assert state is not None and state.backlog.count_text() == "Mais de 10 mil eventos"
    # numerou só um lote, não a tabela
    assert _export().last_seq == 500
    assert len(statements) >= 6
    with get_engine().connect() as conn:
        for statement, parameters in statements:
            plan = "\n".join(
                row[0] for row in conn.exec_driver_sql(f"EXPLAIN {statement}", parameters)
            )
            # a contagem que para em 10 mil pode ler a tabela em sequência: tem limite próprio
            if "count(" not in statement:
                assert "Seq Scan on audit_event" not in plan, plan


# --- resposta do destino ---


def _raw_server(serve: Callable[[Any], None]) -> str:
    """Servidor de uma conexão que fala HTTP à mão, para respostas malcomportadas."""
    import socket

    listener = socket.create_server(("127.0.0.1", 0))

    def run() -> None:
        connection, _ = listener.accept()
        with connection, listener:
            try:
                connection.recv(65536)
                serve(connection)
            except OSError:
                pass

    threading.Thread(target=run, daemon=True).start()
    return f"http://127.0.0.1:{listener.getsockname()[1]}/"


def test_resposta_sem_fim_nao_e_lida(client: TestClient) -> None:
    from app.evals.webhook import Webhook, deliver

    def endless(connection: Any) -> None:
        connection.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n")
        while True:
            connection.sendall(b"400\r\n" + b"x" * 1024 + b"\r\n")

    started = time.monotonic()
    assert deliver(Webhook(_raw_server(endless), "s"), "t", b"{}", attempts=1) == "HTTP 200"
    assert time.monotonic() - started < 3


def test_resposta_a_conta_gotas_para_no_prazo(client: TestClient) -> None:
    from app.evals.webhook import Webhook, deliver

    def drip(connection: Any) -> None:
        for byte in b"HTTP/1.1 200 OK\r\n" + b"X-A: " + b"a" * 1000:
            connection.sendall(bytes([byte]))
            time.sleep(0.1)

    started = time.monotonic()
    result = deliver(Webhook(_raw_server(drip), "s"), "t", b"{}", attempts=1, deadline_s=1)
    assert result == "erro: ReadTimeout"
    assert time.monotonic() - started < 3


# --- titular ---


def test_titular_apagado_antes_do_envio_sai_com_pseudonimo(client: TestClient, siem: Siem) -> None:
    """Vale para o evento sem número e para o lote que falhou e vai ser repetido."""
    from app.audit import forget_subject
    from app.audit_export import send_next

    _connect(siem)
    _record("falhou", actor="pessoa-1")
    siem.answer = lambda body: 500
    now = datetime.now(UTC)
    send_next(now)
    siem.requests.clear()
    _record("na fila", actor="pessoa-1")
    with _session() as session:
        forget_subject(session, "pessoa-1", "apagado:abc")
        session.commit()
    siem.answer = lambda body: 200
    _send_all(now + timedelta(minutes=1))
    assert [(event["actor"], event["ip"]) for event in siem.events()] == [
        ("apagado:abc", None),
        ("apagado:abc", None),
    ]
    assert b"pessoa-1" not in b"".join(request["body"] for request in siem.requests)


# --- retenção ---


def _age(action: str, days: int) -> None:
    from app.models.audit import AuditEvent

    _record(action)
    with _session() as session:
        session.execute(
            update(AuditEvent)
            .where(AuditEvent.action == action)
            .values(created_at=datetime.now(UTC) - timedelta(days=days))
        )
        session.commit()


def _kept() -> set[str]:
    from app.models.audit import AuditEvent

    with _session() as session:
        return set(session.scalars(select(AuditEvent.action)))


def _purge() -> int:
    from app.audit import purge

    with _session() as session:
        return purge(session, datetime.now(UTC), days=10)


def test_retencao_espera_o_envio_por_trinta_dias(client: TestClient, siem: Siem) -> None:
    _connect(siem, start="beginning")
    _age("enviada", 11)
    _send_all()
    _age("espera", 39)
    _age("perdida", 41)
    _record("nova")
    assert _purge() == 2
    assert _kept() == {"espera", "nova"}
    state = _export()
    assert state.lost_events == 1 and state.lost_at is not None
    # a que esperou sai, e depois de enviada a retenção normal a leva
    _send_all()
    assert siem.actions() == ["enviada", "espera", "nova"]
    assert _purge() == 1
    assert _export().lost_events == 1


def test_retencao_do_que_ja_tinha_numero_e_nao_saiu(client: TestClient, siem: Siem) -> None:
    from app.audit_export import send_next

    _connect(siem, start="beginning")
    siem.answer = lambda body: 500
    _age("espera", 39)
    _age("perdida", 41)
    send_next()
    assert _export().last_seq == 2
    assert _purge() == 1
    assert _kept() == {"espera"} and _export().lost_events == 1


def test_retencao_sem_destino_ou_fora_do_comeco_fica_como_antes(
    client: TestClient, siem: Siem
) -> None:
    from app.audit_export import locked, remove_destination

    _age("velha", 11)
    assert _purge() == 1
    # evento anterior ao começo escolhido nunca vai sair: não ganha mais prazo
    _age("antes de ligar", 11)
    _connect(siem, start="now")
    assert _purge() == 1
    with _session() as session:
        export = locked(session)
        assert export is not None
        remove_destination(export)
        session.commit()
    _age("depois de remover", 11)
    assert _purge() == 1
    assert _export().lost_events == 0


# --- destino pela API ---


def test_comeco_escolhido_ao_ligar(client: TestClient, siem: Siem) -> None:
    _record("antiga")
    missing = client.put(PATH, json={"url": siem.url}, headers=_owner())
    assert missing.status_code == 422 and "por onde começar" in missing.json()["detail"]
    saved = client.put(PATH, json={"url": siem.url, "start": "now"}, headers=_owner())
    assert saved.status_code == 200, saved.text
    _send_all()
    # a própria ligação do envio é o primeiro evento
    assert siem.actions() == [f"PUT {PATH}"]

    # trocar a URL continua do cursor
    again = client.put(PATH, json={"url": siem.url, "start": "now"}, headers=_owner())
    assert again.status_code == 422 and "de onde parou" in again.json()["detail"]
    siem.requests.clear()
    moved = client.put(PATH, json={"url": f"{siem.url}/novo"}, headers=_owner()).json()
    assert moved["secret"] != saved.json()["secret"]
    _send_all()
    # sai também a recusa: tentativa negada é informação
    assert [event["status_code"] for event in siem.events()] == [422, 200]
    assert {request["path"] for request in siem.requests} == {"/coleta/novo"}

    # removido e ligado de novo desde o início: tudo sai, cada evento com o mesmo id e número
    before = {event["id"]: event["seq"] for event in siem.events()}
    assert client.delete(PATH, headers=_owner()).status_code == 204
    assert client.get(PATH, headers=_owner()).json() is None
    siem.requests.clear()
    client.put(PATH, json={"url": siem.url, "start": "beginning"}, headers=_owner())
    _send_all()
    assert "antiga" in siem.actions()
    resent = {event["id"]: event["seq"] for event in siem.events()}
    assert before.items() <= resent.items()
    assert len(set(resent.values())) == len(resent) == len(_kept_ids())


def _kept_ids() -> list[Any]:
    from app.models.audit import AuditEvent

    with _session() as session:
        return list(session.scalars(select(AuditEvent.id)))


def test_religar_de_agora_em_diante_nao_manda_o_intervalo(client: TestClient, siem: Siem) -> None:
    from app.audit_export import locked, remove_destination, send_next

    _connect(siem)
    _record("numerada e não enviada")
    siem.answer = lambda body: 500
    send_next()
    with _session() as session:
        export = locked(session)
        assert export is not None
        remove_destination(export)
        session.commit()
    _record("sem destino")
    siem.answer = lambda body: 200
    siem.requests.clear()
    _connect(siem, start="now")
    _record("nova")
    _send_all()
    assert siem.actions() == ["nova"]


def test_troca_de_url_no_meio_do_envio_nao_perde_o_lote(client: TestClient, siem: Siem) -> None:
    from app.audit_export import save_destination, send_next

    _connect(siem)
    _record("a")

    def move(body: bytes) -> int:
        siem.answer = lambda body: 200
        with _session() as session:
            save_destination(session, f"{siem.url}/novo", None)
            session.commit()
        return 200

    siem.answer = move
    # o antigo confirmou, mas quem vale agora é o novo
    assert not send_next()
    assert _export().sent_seq == 0
    assert send_next()
    assert [request["path"] for request in siem.requests] == ["/coleta", "/coleta/novo"]


def test_so_owner_e_na_trilha_sem_segredo_nem_url(client: TestClient, siem: Siem) -> None:
    from app.models.audit import AuditEvent
    from app.models.user import UserRole
    from app.schemas.user import ROLE_SCOPES

    # credencial no usuário, no caminho e nos parâmetros da URL
    port = siem.server.server_port
    url = f"http://coletor:senha-da-url@127.0.0.1:{port}/chave-do-caminho?token=chave-da-query"
    body = {"url": url, "start": "now"}
    for role in (UserRole.editor, UserRole.viewer):
        headers = _h("outra", list(ROLE_SCOPES[role]))
        assert client.get(PATH, headers=headers).status_code == 403
        assert client.put(PATH, json=body, headers=headers).status_code == 403
        assert client.patch(PATH, json={"enabled": False}, headers=headers).status_code == 403
        assert client.post(f"{PATH}/test", headers=headers).status_code == 403
        assert client.delete(PATH, headers=headers).status_code == 403
    for method, path in (("PATCH", PATH), ("POST", f"{PATH}/test"), ("DELETE", PATH)):
        payload = {"enabled": True} if method == "PATCH" else None
        assert client.request(method, path, json=payload, headers=_owner()).status_code == 404

    saved = client.put(PATH, json=body, headers=_owner())
    assert saved.status_code == 200, saved.text
    secret = saved.json()["secret"]
    answers = [client.get(PATH, headers=_owner()).text]
    answers.append(client.patch(PATH, json={"enabled": False}, headers=_owner()).text)
    siem.answer = lambda body: 500
    answers.append(client.post(f"{PATH}/test", headers=_owner()).text)
    client.patch(PATH, json={"enabled": True}, headers=_owner())
    from app.audit_export import send_next

    send_next()
    answers.append(client.get(PATH, headers=_owner()).text)
    answers.append(client.get("/api/v1/instance/health", headers=_owner()).text)
    assert client.delete(PATH, headers=_owner()).status_code == 204

    with _session() as session:
        rows = session.scalars(
            select(AuditEvent)
            .where(AuditEvent.action.contains(PATH), AuditEvent.status_code < 300)
            .order_by(AuditEvent.created_at)
        ).all()
        details = [(row.action.split()[0], row.detail) for row in rows]
        trail = json.dumps([[row.params, row.detail] for row in rows])
        stored = session.execute(text("SELECT string_agg(e::text, '|') FROM audit_export e"))
        database = stored.scalar() or ""
    on = {"host": "127.0.0.1", "enabled": True, "start": "now"}
    paused = {**on, "enabled": False}
    assert details == [
        ("PUT", {"before": None, "after": on, "new_secret": True}),
        ("PATCH", {"before": on, "after": paused}),
        ("POST", None),
        ("PATCH", {"before": paused, "after": on}),
        ("DELETE", {"before": on, "after": None}),
    ]
    sent = b"".join(request["body"] for request in siem.requests).decode()
    for leaked in (secret, "senha-da-url", "chave-do-caminho", "chave-da-query"):
        for place in (*answers, trail, database, sent):
            assert leaked not in place


def test_endereco_interno_ou_sem_https_recusado(client: TestClient) -> None:
    for url in ("https://169.254.169.254/x", "http://coletor.exemplo.com/x", "ftp://x.com/y"):
        refused = client.put(PATH, json={"url": url, "start": "now"}, headers=_owner())
        assert refused.status_code == 422, refused.text
    assert client.get(PATH, headers=_owner()).json() is None


def test_pausa_teste_e_retomada(client: TestClient, siem: Siem) -> None:
    from app.audit_export import send_next

    _connect(siem)
    _record("a")
    client.patch(PATH, json={"enabled": False}, headers=_owner()).raise_for_status()
    assert not send_next()
    tested = client.post(f"{PATH}/test", headers=_owner()).json()
    assert tested == {"status": "HTTP 200", "delivered": True}
    [request] = siem.requests
    assert request["headers"]["x-automata-event"] == "audit.test"
    assert json.loads(request["body"])["test"] is True
    # o teste não mexe no cursor
    assert _export().sent_seq == 0
    siem.requests.clear()
    client.patch(PATH, json={"enabled": True}, headers=_owner()).raise_for_status()
    siem.answer = lambda body: 503
    assert not send_next()
    assert not send_next()
    # destino de volta: o teste aceito adianta a próxima tentativa
    siem.answer = lambda body: 200
    client.post(f"{PATH}/test", headers=_owner()).raise_for_status()
    siem.requests.clear()
    _send_all()
    assert siem.actions()[0] == "a"


def test_segredo_entra_na_rotacao(
    client: TestClient, siem: Siem, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.rotate_secrets import pending, rotate_all

    secret = _connect(siem)
    _record("a")
    monkeypatch.setenv("MCP_SECRETS_PREVIOUS_KEY", os.environ["MCP_SECRETS_KEY"])
    monkeypatch.setenv("MCP_SECRETS_KEY", Fernet.generate_key().decode())
    get_settings.cache_clear()
    status = client.get("/api/v1/key-rotation", headers=_owner()).json()
    assert status["secrets"]["pending"]["audit_export"] == 1 and status["done"] is False
    with _session() as session:
        assert rotate_all(session)["audit_export"] == 1
        session.commit()
        assert pending(session)["audit_export"] == 0
    monkeypatch.delenv("MCP_SECRETS_PREVIOUS_KEY")
    get_settings.cache_clear()
    _send_all()
    from app.evals.webhook import sign

    [request] = siem.requests
    assert request["headers"]["x-automata-signature"] == sign(secret, request["body"])


# --- aviso e saúde ---


def _alert_events(siem: Siem) -> list[str]:
    return [
        request["headers"]["x-automata-event"]
        for request in siem.requests
        if request["path"] == "/avisos"
    ]


def test_aviso_uma_vez_quando_para_e_outro_quando_volta(client: TestClient, siem: Siem) -> None:
    from app.audit_export import FAILING, RECOVERED, check_audit_export, send_next

    url = siem.url.replace("/coleta", "/avisos")
    client.post(
        "/api/v1/alert-destinations",
        json={"name": "ops", "url": url, "events": [FAILING, RECOVERED]},
        headers=_owner(),
    ).raise_for_status()
    _connect(siem)
    _record("a")
    now = datetime.now(UTC)

    def check() -> str | None:
        with _session() as session:
            return check_audit_export(session, now)

    # só a trilha falha; o destino de aviso responde
    siem.answer = lambda body: 503 if b'"seq"' in body else 200
    for attempt in range(1, 8):
        send_next(now)
        assert check() == (FAILING if attempt == 5 else None), attempt
        now = _export().next_attempt_at
    [notice] = [r for r in siem.requests if r["path"] == "/avisos"]
    payload = json.loads(notice["body"])
    assert "HTTP 503" in payload["text"] and "/coleta" not in notice["body"].decode()

    siem.answer = lambda body: 200
    # trocar a URL zera as falhas, mas ainda não é volta
    client.put(PATH, json={"url": siem.url}, headers=_owner()).raise_for_status()
    assert check() is None
    _send_all(now)
    now += timedelta(minutes=1)
    assert check() == RECOVERED
    assert check() is None
    assert _alert_events(siem) == [FAILING, RECOVERED]


def test_aviso_que_ninguem_recebeu_tenta_de_novo(client: TestClient, siem: Siem) -> None:
    from app.audit_export import FAILING, check_audit_export
    from app.models.audit import AuditExport

    _connect(siem)
    with _session() as session:
        session.execute(update(AuditExport).values(failures=5, last_error="HTTP 500"))
        session.commit()
    now = datetime.now(UTC)
    with _session() as session:
        assert check_audit_export(session, now) is None
    client.post(
        "/api/v1/alert-destinations",
        json={"name": "ops", "url": siem.url, "events": [FAILING]},
        headers=_owner(),
    ).raise_for_status()
    siem.answer = lambda body: 500
    with _session() as session:
        # três tentativas do aviso, com espera entre elas, são do envio comum
        assert check_audit_export(session, now) is None
        siem.answer = lambda body: 200
        assert check_audit_export(session, now + timedelta(minutes=59)) is None
        assert check_audit_export(session, now + timedelta(hours=1)) == FAILING


def _part(now: datetime | None = None) -> Any:
    from app.instance_health import read_parts

    with _session() as session:
        return next(part for part in read_parts(session, now) if part.key == "audit_export")


def test_situacao_na_saude(client: TestClient, siem: Siem, monkeypatch: pytest.MonkeyPatch) -> None:
    from app import instance_health
    from app.audit_export import send_next
    from app.models.audit import AuditExport

    assert _part().status == "off"
    _connect(siem)
    _record("a")
    part = _part()
    # o poller está desligado nos testes: destino ligado e ninguém que envie
    assert part.status == "failing" and "poller" in part.message
    monkeypatch.setattr(instance_health, "poller_enabled", lambda: True)
    part = _part()
    assert part.status == "ok" and "1 evento na fila" in part.message
    assert _part(datetime.now(UTC) + timedelta(hours=3)).status == "failing"
    with _session() as session:
        # desde o início, com lote aceito há pouco: a fila antiga está andando
        session.execute(update(AuditExport).values(start_from=None, last_sent_at=datetime.now(UTC)))
        session.execute(text("UPDATE audit_event SET created_at = now() - interval '9 days'"))
        session.commit()
    part = _part()
    assert part.status == "ok" and "há 9 dias" in part.message
    siem.answer = lambda body: 503
    send_next()
    part = _part()
    assert part.status == "attention" and "HTTP 503" in part.message
    siem.answer = lambda body: 200
    _send_all(datetime.now(UTC) + timedelta(minutes=2))
    part = _part()
    assert (part.status, part.message) == ("ok", "Nada na fila.")
    assert part.last_ok_at is not None
    with _session() as session:
        session.execute(update(AuditExport).values(lost_events=3, lost_at=datetime.now(UTC)))
        session.commit()
    part = _part()
    assert part.status == "attention" and "sem o destino receber: 3" in part.message
    client.patch(PATH, json={"enabled": False}, headers=_owner()).raise_for_status()
    assert _part().message.startswith("Pausado.")


def test_poller_envia_sem_esperar_o_destino(client: TestClient, siem: Siem) -> None:
    from app import audit_export

    _connect(siem)
    _record("a")
    release = threading.Event()

    def hold(body: bytes) -> int:
        release.wait(5)
        return 200

    siem.answer = hold
    started = time.monotonic()
    audit_export.wake()
    first_round = audit_export._round
    audit_export.wake()
    assert time.monotonic() - started < 1
    # a rodada em andamento não ganha outra na fila
    assert audit_export._round is first_round and first_round is not None
    release.set()
    first_round.result(5)
    assert siem.actions() == ["a"] and _export().sent_seq == 1
