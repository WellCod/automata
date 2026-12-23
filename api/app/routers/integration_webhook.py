"""Webhook de saída da integração (ADR-0057): só owner, como o resto das integrações."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import outbound
from app.audit import note
from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.evals import webhook
from app.mcp.egress import EgressDenied
from app.models.integration import Integration
from app.routers.integrations import (
    OutboundWebhook,
    locked_integration,
    outbound_webhook,
    refuse_revoked,
)
from app.schemas.alert import AlertTestResult
from app.secrets import SecretsKeyMissing

router = APIRouter(
    prefix="/api/v1/integrations",
    tags=["integrations"],
    dependencies=[Depends(require_scopes(Scope.INTEGRATIONS_WRITE))],
)

OutboundEvent = Literal["run.finished", "run.paused", "conversation.handed_off"]


class OutboundWebhookInput(BaseModel):
    # vazia mantém a atual e o segredo dela; preenchida, mesmo igual, gera outro segredo
    url: str | None = Field(default=None, min_length=8, max_length=2000)
    events: list[OutboundEvent] = Field(min_length=1)


class SavedOutboundWebhook(OutboundWebhook):
    # mostrado uma vez só, quando a URL é gravada
    secret: str | None


def _for_trail(integration: Integration) -> dict[str, object] | None:
    """Webhook na trilha: o host e os eventos, nunca a URL (que pode ter chave) nem o segredo."""
    if integration.webhook_encrypted is None:
        return None
    return {"host": integration.webhook_host, "events": integration.webhook_events}


@router.put("/{integration_id}/webhook", response_model=SavedOutboundWebhook)
def save_webhook(
    integration_id: UUID, body: OutboundWebhookInput, session: SessionDep, request: Request
) -> SavedOutboundWebhook:
    """Grava a URL e os eventos do webhook; o segredo de assinatura é devolvido uma vez."""
    integration = locked_integration(session, integration_id)
    refuse_revoked(integration)
    before = _for_trail(integration)
    secret: str | None = None
    if body.url is not None:
        try:
            encrypted, host, secret = webhook.seal(body.url)
        except (EgressDenied, SecretsKeyMissing) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        integration.webhook_encrypted = encrypted
        integration.webhook_host = host
        integration.webhook_last_status = None
        integration.webhook_last_at = None
    elif integration.webhook_encrypted is None:
        raise HTTPException(status_code=422, detail="Informe a URL do webhook")
    integration.webhook_events = list(dict.fromkeys(body.events))
    note(request, before=before, after=_for_trail(integration), new_secret=secret is not None)
    saved = outbound_webhook(integration)
    session.commit()
    assert saved is not None
    return SavedOutboundWebhook(**saved.model_dump(), secret=secret)


@router.delete("/{integration_id}/webhook", status_code=204)
def delete_webhook(integration_id: UUID, session: SessionDep, request: Request) -> Response:
    """Tira o webhook e descarta as entregas que ainda não saíram."""
    integration = locked_integration(session, integration_id)
    note(request, before=_for_trail(integration), after=None)
    outbound.remove(session, integration)
    session.commit()
    return Response(status_code=204)


@router.post("/{integration_id}/webhook/test", response_model=AlertTestResult)
def test_webhook(integration_id: UUID, session: SessionDep) -> AlertTestResult:
    """Manda um webhook.test, uma tentativa só, e mostra a resposta do destino."""
    integration = session.get(Integration, integration_id)
    if integration is None:
        raise HTTPException(status_code=404, detail="Integração não encontrada")
    if integration.webhook_encrypted is None:
        raise HTTPException(status_code=409, detail="A integração não tem webhook")
    encrypted = integration.webhook_encrypted
    # devolve a conexão ao pool antes de esperar o destino
    session.commit()
    try:
        status = outbound.send_test(encrypted)
    except SecretsKeyMissing as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    outbound.record_result(session, integration_id, status, datetime.now(UTC))
    session.commit()
    return AlertTestResult(status=status, delivered=status.startswith("HTTP 2"))
