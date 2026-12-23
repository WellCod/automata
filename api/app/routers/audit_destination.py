"""Destino externo da trilha de auditoria (ADR-0062), só owner."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import audit_export
from app.audit import note
from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.mcp.egress import EgressDenied
from app.models.audit import AuditExport
from app.schemas.alert import AlertTestResult
from app.secrets import SecretsKeyMissing

router = APIRouter(
    prefix="/api/v1/audit/destination",
    tags=["audit"],
    dependencies=[Depends(require_scopes(Scope.AUDIT_ADMIN))],
)


class AuditDestinationInput(BaseModel):
    # grava a URL e gera outro segredo, mesmo com a URL igual
    url: str = Field(min_length=8, max_length=2000)
    # obrigatório no destino novo, recusado na troca de URL, que continua de onde parou
    start: audit_export.Start | None = None


class AuditDestinationStatus(BaseModel):
    enabled: bool


class AuditDestination(BaseModel):
    # só o host sai da API: a URL pode carregar chave
    host: str
    enabled: bool
    start: audit_export.Start
    start_from: datetime | None
    last_sent_at: datetime | None
    last_sent_seq: int
    # para em 10001, que a tela mostra como "mais de 10 mil"
    pending_events: int
    oldest_pending_at: datetime | None
    failures: int
    last_error: str | None
    last_error_at: datetime | None
    next_attempt_at: datetime | None
    # apagados pela retenção sem o destino receber
    lost_events: int
    lost_at: datetime | None


class AuditDestinationSaved(AuditDestination):
    # mostrado uma vez só: confere a assinatura X-Automata-Signature
    secret: str


def _for_trail(export: AuditExport | None) -> dict[str, object] | None:
    """Destino na trilha: host, pausa e começo; nunca a URL nem o segredo."""
    if export is None or export.webhook_encrypted is None:
        return None
    return {
        "host": export.webhook_host,
        "enabled": export.enabled,
        "start": "beginning" if export.start_from is None else "now",
    }


def _read(session: SessionDep) -> AuditDestination | None:
    state = audit_export.read_state(session)
    if state is None:
        return None
    return AuditDestination(
        host=state.host,
        enabled=state.enabled,
        start="beginning" if state.start_from is None else "now",
        start_from=state.start_from,
        last_sent_at=state.last_sent_at,
        last_sent_seq=state.sent_seq,
        pending_events=state.backlog.count,
        oldest_pending_at=state.backlog.oldest_at,
        failures=state.failures,
        last_error=state.last_error,
        last_error_at=state.last_error_at,
        next_attempt_at=state.next_attempt_at,
        lost_events=state.lost_events,
        lost_at=state.lost_at,
    )


def _locked_or_404(session: SessionDep) -> AuditExport:
    export = audit_export.locked(session)
    if export is None or export.webhook_encrypted is None:
        raise HTTPException(status_code=404, detail="A trilha não tem destino")
    return export


@router.get("", response_model=AuditDestination | None)
def read_destination(session: SessionDep) -> AuditDestination | None:
    """Destino, atraso e última falha; nulo quando não há destino."""
    return _read(session)


@router.put("", response_model=AuditDestinationSaved)
def save_destination(
    body: AuditDestinationInput, session: SessionDep, request: Request
) -> AuditDestinationSaved:
    """Liga o envio ou troca a URL; o segredo de assinatura é devolvido uma vez."""
    before = _for_trail(audit_export.locked(session))
    try:
        export, secret = audit_export.save_destination(session, body.url, body.start)
    except (EgressDenied, SecretsKeyMissing, audit_export.StartNeeded) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    note(request, before=before, after=_for_trail(export), new_secret=True)
    session.commit()
    saved = _read(session)
    if saved is None:
        # outro owner removeu o destino logo depois: o segredo já não serve
        raise HTTPException(status_code=409, detail="O destino foi removido por outra pessoa")
    return AuditDestinationSaved(**saved.model_dump(), secret=secret)


@router.patch("", response_model=AuditDestination)
def set_destination_status(
    body: AuditDestinationStatus, session: SessionDep, request: Request
) -> AuditDestination | None:
    """Pausa ou retoma o envio, sem perder o ponto em que parou."""
    export = _locked_or_404(session)
    before = _for_trail(export)
    audit_export.set_enabled(export, body.enabled)
    note(request, before=before, after=_for_trail(export))
    updated = _read(session)
    session.commit()
    return updated


@router.delete("", status_code=204)
def delete_destination(session: SessionDep, request: Request) -> Response:
    """Tira o destino; a trilha fica, e a retenção volta ao prazo normal."""
    export = _locked_or_404(session)
    note(request, before=_for_trail(export), after=None)
    audit_export.remove_destination(export)
    session.commit()
    return Response(status_code=204)


@router.post("/test", response_model=AlertTestResult)
def test_destination(session: SessionDep) -> AlertTestResult:
    """Manda uma linha de teste e mostra a resposta; aceita, adianta a próxima tentativa."""
    encrypted = _locked_or_404(session).webhook_encrypted
    assert encrypted is not None
    # solta a trava e a conexão antes de esperar o destino
    session.commit()
    status = audit_export.send_test(encrypted)
    return AlertTestResult(status=status, delivered=status.startswith("HTTP 2"))
