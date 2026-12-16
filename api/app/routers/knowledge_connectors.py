"""Conectores de uma base (ADR-0024): cadastro, teste e sincronização em background."""

import secrets
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.knowledge.connector_sync import selectable, source_of
from app.knowledge.ingest import remove_chunks
from app.knowledge.jobs import submit
from app.knowledge.schedule import next_at
from app.knowledge.sources import (
    CONNECTOR_FAILURE,
    CONNECTOR_FILE_FAILURE,
    ENDPOINT_KEYS,
    SourceError,
    check_connector_endpoint,
)
from app.mcp.egress import EgressDenied, public_mcp_url
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_connector import KnowledgeConnector
from app.models.knowledge_content import KnowledgeContent
from app.privacy import redact_text
from app.schemas.knowledge_connector import (
    SECRET_FIELDS,
    SECRET_REQUIRED,
    SETTINGS_BY_KIND,
    ConnectorInput,
    ConnectorResponse,
    ConnectorTestResult,
    ConnectorWebhook,
)
from app.secrets import SecretsKeyMissing, encrypt_json
from app.settings import get_settings

router = APIRouter(
    prefix="/api/v1/knowledge-bases/{base_id}/connectors",
    tags=["knowledge-bases"],
    dependencies=[Depends(require_scopes(Scope.KNOWLEDGE_READ))],
)

# sincronizar usa a credencial salva: o editor da base pode; cadastrar e trocar, só owner
_SYNC = [Depends(require_scopes(Scope.KNOWLEDGE_WRITE))]
_OWNER = [Depends(require_scopes(Scope.KNOWLEDGE_CONNECTORS_WRITE))]


def _base_or_404(session: Session, base_id: UUID) -> KnowledgeBase:
    base = session.get(KnowledgeBase, base_id)
    if base is None:
        raise HTTPException(status_code=404, detail="Base de conhecimento não encontrada")
    return base


def _connector_or_404(
    session: Session, base_id: UUID, connector_id: UUID, *, lock: bool = False
) -> KnowledgeConnector:
    connector = session.get(KnowledgeConnector, connector_id, with_for_update=lock)
    if connector is None or connector.base_id != base_id:
        raise HTTPException(status_code=404, detail="Conector não encontrado")
    return connector


def _response(session: Session, connector: KnowledgeConnector) -> ConnectorResponse:
    """Conector sem a credencial (só se existe) e com quantos conteúdos trouxe."""
    content_count = session.scalar(
        select(func.count())
        .select_from(KnowledgeContent)
        .where(KnowledgeContent.connector_id == connector.id)
    )
    settings = {
        key: connector.settings[key]
        for key in SETTINGS_BY_KIND[connector.kind].model_fields
        if key in connector.settings
    }
    for key in ENDPOINT_KEYS:
        if isinstance(settings.get(key), str):
            settings[key] = redact_text(public_mcp_url(settings[key]))
    summary = connector.last_summary
    if summary is not None:
        summary = {
            **{key: value for key, value in summary.items() if type(value) in (int, bool)},
            "errors": [CONNECTOR_FILE_FAILURE for _ in (summary.get("errors") or [])],
        }
    return ConnectorResponse(
        id=connector.id,
        base_id=connector.base_id,
        kind=connector.kind,
        name=connector.name,
        settings=settings,
        has_secret=connector.secret_encrypted is not None,
        has_webhook=connector.webhook_secret_encrypted is not None,
        last_status=connector.last_status,
        last_message=CONNECTOR_FAILURE if connector.last_message else None,
        last_summary=summary,
        last_sync_at=connector.last_sync_at,
        sync_every_hours=connector.sync_every_hours,
        next_sync_at=connector.next_sync_at,
        content_count=int(content_count or 0),
        created_by=connector.created_by,
        created_at=connector.created_at,
    )


def _settings(body: ConnectorInput) -> dict[str, Any]:
    """Valida as configurações pelo schema do tipo do conector e confere as URLs."""
    try:
        settings = SETTINGS_BY_KIND[body.kind].model_validate(body.settings)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Configuração de conector inválida") from exc
    validated_settings = settings.model_dump()
    # URL configurável sai pelo mesmo filtro dos servidores MCP
    for key in ENDPOINT_KEYS:
        if validated_settings.get(key):
            try:
                check_connector_endpoint(validated_settings[key])
            except EgressDenied as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
    return validated_settings


def _sealed(kind: str, secret: dict[str, str]) -> str | None:
    """Cifra os campos preenchidos do segredo; None quando nenhum veio preenchido."""
    unknown = sorted(set(secret) - set(SECRET_FIELDS[kind]))
    if unknown:
        raise HTTPException(status_code=422, detail=f"segredo com campo desconhecido: {unknown}")
    filled_fields = {field: value for field, value in secret.items() if value}
    if not filled_fields:
        return None
    try:
        return encrypt_json(filled_fields)
    except SecretsKeyMissing as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _require_secret(kind: str, sealed: str | None) -> None:
    if sealed is None and SECRET_REQUIRED[kind]:
        raise HTTPException(status_code=422, detail=f"conector {kind} precisa de segredo")


@router.get("", response_model=list[ConnectorResponse])
def list_connectors(base_id: UUID, session: SessionDep) -> list[ConnectorResponse]:
    _base_or_404(session, base_id)
    rows = session.scalars(
        select(KnowledgeConnector)
        .where(KnowledgeConnector.base_id == base_id)
        .order_by(KnowledgeConnector.created_at)
    ).all()
    return [_response(session, connector) for connector in rows]


@router.post("", response_model=ConnectorResponse, status_code=201, dependencies=_OWNER)
def create_connector(
    base_id: UUID, body: ConnectorInput, request: Request, session: SessionDep
) -> ConnectorResponse:
    """Cadastra o conector com a credencial cifrada e o próximo horário de sincronização."""
    _base_or_404(session, base_id)
    settings = _settings(body)
    sealed = _sealed(body.kind, body.secret or {})
    _require_secret(body.kind, sealed)
    connector = KnowledgeConnector(
        base_id=base_id,
        kind=body.kind,
        name=body.name,
        settings=settings,
        secret_encrypted=sealed,
        created_by=str(getattr(request.state, "user_id", None) or "panel"),
        sync_every_hours=body.sync_every_hours,
        next_sync_at=next_at(body.sync_every_hours),
    )
    session.add(connector)
    session.commit()
    session.refresh(connector)
    return _response(session, connector)


@router.put("/{connector_id}", response_model=ConnectorResponse, dependencies=_OWNER)
def update_connector(
    base_id: UUID, connector_id: UUID, body: ConnectorInput, session: SessionDep
) -> ConnectorResponse:
    connector = _connector_or_404(session, base_id, connector_id, lock=True)
    if body.kind != connector.kind:
        raise HTTPException(status_code=422, detail="o tipo do conector não muda; crie outro")
    settings = _settings(body)
    destination_keys = {
        "github": ("api_url", "repo"),
        "s3": ("endpoint_url", "bucket", "region"),
        "sharepoint": ("hostname", "site_path", "tenant_id", "client_id"),
        "gdrive": ("folder_id",),
        "gcs": ("bucket",),
    }[body.kind]
    previous = SETTINGS_BY_KIND[body.kind].model_validate(connector.settings).model_dump()
    if (
        connector.secret_encrypted
        and body.secret is None
        and any(previous.get(key) != settings.get(key) for key in destination_keys)
    ):
        raise HTTPException(status_code=422, detail="Informe a credencial para o novo destino")
    # segredo ausente mantém o gravado; presente troca inteiro
    if body.secret is not None:
        sealed = _sealed(body.kind, body.secret)
        _require_secret(body.kind, sealed)
        connector.secret_encrypted = sealed
    connector.name = body.name
    connector.settings = settings
    if body.sync_every_hours != connector.sync_every_hours:
        connector.sync_every_hours = body.sync_every_hours
        connector.next_sync_at = next_at(body.sync_every_hours)
    session.commit()
    session.refresh(connector)
    return _response(session, connector)


@router.delete("/{connector_id}", status_code=204, dependencies=_OWNER)
def delete_connector(base_id: UUID, connector_id: UUID, session: SessionDep) -> Response:
    """Os conteúdos do conector saem com ele, e os trechos antes."""
    base = _base_or_404(session, base_id)
    connector = _connector_or_404(session, base_id, connector_id, lock=True)
    if connector.last_status == "running":
        raise HTTPException(status_code=409, detail="Sincronização em andamento")
    content_ids = session.scalars(
        select(KnowledgeContent.id)
        .where(KnowledgeContent.connector_id == connector_id)
        .order_by(KnowledgeContent.id)
        .with_for_update()
    ).all()
    for content_id in content_ids:
        remove_chunks(base, content_id)
    session.delete(connector)
    session.commit()
    return Response(status_code=204)


@router.post("/{connector_id}/test", response_model=ConnectorTestResult, dependencies=_SYNC)
def test_connector(base_id: UUID, connector_id: UUID, session: SessionDep) -> ConnectorTestResult:
    """Lista a origem sem baixar nada: confere credencial, caminho e o que entraria."""
    connector = _connector_or_404(session, base_id, connector_id)
    try:
        listed = source_of(connector).list_files()
    except SourceError, EgressDenied, SecretsKeyMissing:
        return ConnectorTestResult(ok=False, files=0, sample=[], error=CONNECTOR_FAILURE)
    max_bytes = get_settings().knowledge_max_upload_mb * 1024 * 1024
    files, _ = selectable(listed, max_bytes, connector.settings)
    return ConnectorTestResult(
        ok=True,
        files=len(files),
        sample=[redact_text(file.path, personal=True) for file in files[:5]],
        error=None,
    )


@router.post("/{connector_id}/webhook", response_model=ConnectorWebhook, dependencies=_OWNER)
def create_webhook(base_id: UUID, connector_id: UUID, session: SessionDep) -> ConnectorWebhook:
    """Gera o segredo do webhook da origem; trocar invalida o anterior (ADR-0039)."""
    connector = _connector_or_404(session, base_id, connector_id)
    secret = secrets.token_urlsafe(32)
    try:
        connector.webhook_secret_encrypted = encrypt_json({"secret": secret})
    except SecretsKeyMissing as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    session.commit()
    path = f"/api/v1/knowledge-connectors/{connector.id}/webhook"
    public_base_url = (get_settings().public_base_url or "").rstrip("/")
    return ConnectorWebhook(
        secret=secret, url=f"{public_base_url}{path}" if public_base_url else "", path=path
    )


@router.delete("/{connector_id}/webhook", status_code=204, dependencies=_OWNER)
def delete_webhook(base_id: UUID, connector_id: UUID, session: SessionDep) -> Response:
    """Desliga o webhook da origem: a rota pública passa a responder 404."""
    connector = _connector_or_404(session, base_id, connector_id)
    connector.webhook_secret_encrypted = None
    session.commit()
    return Response(status_code=204)


@router.post(
    "/{connector_id}/sync", response_model=ConnectorResponse, status_code=202, dependencies=_SYNC
)
def sync_connector(
    base_id: UUID, connector_id: UUID, session: SessionDep, background: BackgroundTasks
) -> ConnectorResponse:
    """Marca o conector como em sincronização e dispara a sincronização em background."""
    connector = _connector_or_404(session, base_id, connector_id, lock=True)
    if connector.last_status == "running":
        raise HTTPException(status_code=409, detail="Sincronização em andamento")
    connector.last_status = "running"
    connector.sync_heartbeat_at = datetime.now(UTC)
    connector.last_message = None
    session.commit()
    session.refresh(connector)
    submit(background, "sync", connector.id)
    return _response(session, connector)
