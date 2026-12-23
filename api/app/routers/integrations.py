"""Integrações: sistemas consumidores que chamam agentes, times e workflows via REST ou /mcp.

O cadastro guarda nome e acesso; cada token é uma credencial dele, renovável sem trocar a
identidade `integration:<id>` (ADR-0052).
"""

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import outbound
from app.audit import note
from app.auth import current_kid, issue_token
from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.integration_expiry import notice_already_due
from app.integrations import (
    INTEGRATION_PREFIX,
    MAX_DAYS,
    RevokedTokens,
    active_credentials,
    integration_scopes,
)
from app.models.caller_budget import CallerBudget
from app.models.config import AgentConfig, AgentConfigVersion
from app.models.integration import Integration, IntegrationToken
from app.repositories.config import ConfigRepository
from app.schemas.budget import PersonLimit, person_limit
from app.schemas.config import ConfigKind
from app.schemas.names import ResourceName
from app.services.config import confirmation_in_steps
from app.settings import get_settings

router = APIRouter(
    prefix="/api/v1/integrations",
    tags=["integrations"],
    # emitir token é dar acesso a terceiros: só owner
    dependencies=[Depends(require_scopes(Scope.INTEGRATIONS_WRITE))],
)
logger = logging.getLogger(__name__)


# a atual e a anterior, durante a sobreposição da renovação (ADR-0052)
MAX_ACTIVE_CREDENTIALS = 2
DEFAULT_OVERLAP_DAYS = 7
_DATA_SUBJECTS_SCOPE = Scope.DATA_SUBJECTS_REQUEST


class IntegrationUpdate(BaseModel):
    name: ResourceName = Field(min_length=1)
    agent_ids: list[UUID] = Field(default_factory=list)
    team_ids: list[UUID] = Field(default_factory=list)
    workflow_ids: list[UUID] = Field(default_factory=list)
    # agentes, times e workflows cuja suíte de testes o token pode rodar e consultar
    eval_ids: list[UUID] = Field(default_factory=list)
    # pedidos de exportação e exclusão do próprio titular, integration:<id> (ADR-0036)
    data_subjects: bool = False
    # teto mensal em dólar de cada usuário final; ausente no PUT mantém o atual, null remove
    person_monthly_usd: PersonLimit = None


class IntegrationInput(IntegrationUpdate):
    expires_in_days: int = Field(default=30, ge=1, le=MAX_DAYS)


class CredentialRenewal(BaseModel):
    expires_in_days: int = Field(default=30, ge=1, le=MAX_DAYS)
    # quanto a credencial anterior ainda vale; zero revoga na hora
    overlap_days: int = Field(default=DEFAULT_OVERLAP_DAYS, ge=0, le=MAX_DAYS)


# overlap: já renovada, vale até o fim da sobreposição
CredentialStatus = Literal["active", "overlap", "expired", "revoked"]


class CredentialResponse(BaseModel):
    id: UUID
    status: CredentialStatus
    created_by: str
    created_at: datetime
    # quando deixa de valer: o vencimento ou o fim da sobreposição, o que vier antes
    expires_at: datetime
    revoked_at: datetime | None
    # falso enquanto depende da chave anterior ou é de antes do kid (ADR-0026)
    on_current_key: bool


class OutboundWebhook(BaseModel):
    host: str
    events: list[str]
    # resultado do último envio: "HTTP 200" ou o motivo da falha
    last_status: str | None
    last_at: datetime | None


class IntegrationResponse(BaseModel):
    id: UUID
    name: str
    agent_ids: list[UUID]
    team_ids: list[UUID]
    workflow_ids: list[UUID]
    eval_ids: list[UUID]
    data_subjects: bool = False
    person_monthly_usd: float | None = None
    created_by: str
    created_at: datetime
    # da credencial mais nova
    expires_at: datetime
    revoked_at: datetime | None
    # falso enquanto alguma credencial ativa depende da chave anterior (ADR-0026)
    on_current_key: bool
    # da mais nova para a mais antiga
    credentials: list[CredentialResponse]
    webhook: OutboundWebhook | None = None


class IssuedResource(BaseModel):
    id: UUID
    name: str
    description: str


class IssuedIntegration(IntegrationResponse):
    """Integração com o token da credencial recém-emitida."""

    # mostrado uma vez só: a API não guarda o token
    token: str
    mcp_url: str | None
    resources: list[IssuedResource]


def _credential_status(credential: IntegrationToken, now: datetime) -> CredentialStatus:
    if credential.revoked_at is not None:
        return "revoked"
    if credential.expires_at <= now:
        return "expired"
    if credential.overlap_ends_at is None:
        return "active"
    return "overlap" if credential.overlap_ends_at > now else "revoked"


def _credential_response(
    credential: IntegrationToken, now: datetime, kid: str | None
) -> CredentialResponse:
    overlap_end = credential.overlap_ends_at
    return CredentialResponse(
        id=credential.id,
        status=_credential_status(credential, now),
        created_by=credential.created_by,
        created_at=credential.created_at,
        expires_at=min(credential.expires_at, overlap_end or credential.expires_at),
        revoked_at=credential.revoked_at,
        on_current_key=credential.signing_kid is not None and credential.signing_kid == kid,
    )


def _credentials(
    session: Session, integration_ids: list[UUID]
) -> dict[UUID, list[IntegrationToken]]:
    """Credenciais por integração, da mais nova para a mais antiga."""
    by_integration: dict[UUID, list[IntegrationToken]] = {item: [] for item in integration_ids}
    for credential in session.scalars(
        select(IntegrationToken)
        .where(
            IntegrationToken.integration_id.in_(integration_ids),
            # a de teste não é credencial do consumidor (ADR-0057)
            IntegrationToken.test_config_id.is_(None),
        )
        .order_by(IntegrationToken.created_at.desc())
    ):
        by_integration[credential.integration_id].append(credential)
    return by_integration


def _response_fields(
    integration: Integration, credentials: list[IntegrationToken]
) -> IntegrationResponse:
    """Integração com o estado das credenciais, sem nenhum token."""
    now = datetime.now(UTC)
    kid = current_kid()
    items = [_credential_response(credential, now, kid) for credential in credentials]
    in_use = [item for item in items if item.status in ("active", "overlap")]
    return IntegrationResponse(
        id=integration.id,
        name=integration.name,
        agent_ids=[UUID(i) for i in integration.agent_ids],
        team_ids=[UUID(i) for i in integration.team_ids],
        workflow_ids=[UUID(i) for i in integration.workflow_ids],
        eval_ids=[UUID(i) for i in integration.eval_ids],
        data_subjects=_DATA_SUBJECTS_SCOPE in integration.scopes,
        person_monthly_usd=_person_limit_usd(integration),
        created_by=integration.created_by,
        created_at=integration.created_at,
        expires_at=items[0].expires_at,
        revoked_at=integration.revoked_at,
        on_current_key=all(item.on_current_key for item in in_use or items[:1]),
        credentials=items,
        webhook=outbound_webhook(integration),
    )


def outbound_webhook(integration: Integration) -> OutboundWebhook | None:
    """Webhook de saída sem a URL e sem o segredo (ADR-0057); None quando não há."""
    if integration.webhook_encrypted is None:
        return None
    return OutboundWebhook(
        host=integration.webhook_host or "",
        events=integration.webhook_events,
        last_status=integration.webhook_last_status,
        last_at=integration.webhook_last_at,
    )


def _to_response(session: Session, integration: Integration) -> IntegrationResponse:
    return _response_fields(integration, _credentials(session, [integration.id])[integration.id])


def _check_resources(
    session: SessionDep, config_ids: list[UUID], kind: ConfigKind
) -> list[IssuedResource]:
    """Recusa id que não existe, de outro tipo ou ainda sem versão publicada."""
    config_repo = ConfigRepository(session)
    resources = []
    for config_id in dict.fromkeys(config_ids):
        config = config_repo.get_config_to_link(config_id)
        if config is None or config.kind != kind.value:
            raise HTTPException(status_code=400, detail=f"{kind.value} {config_id} não existe")
        if config.archived_at is not None:
            raise HTTPException(status_code=400, detail=f"'{config.name}' está arquivado")
        current = config.current_version
        if current is None:
            raise HTTPException(status_code=400, detail=f"'{config.name}' não está publicado")
        _refuse_confirmation_in_steps(session, config, current)
        resources.append(
            IssuedResource(id=config_id, name=current.name, description=current.description)
        )
    return resources


def _refuse_confirmation_in_steps(
    session: Session, config: AgentConfig, version: AgentConfigVersion
) -> None:
    """Workflow com ferramenta sob confirmação não vai para fora: ninguém teria onde aprovar.

    A publicação já confere, mas o agente de uma etapa pode ter ganhado a confirmação depois.
    """
    if config.kind != ConfigKind.workflow.value:
        return
    problem = confirmation_in_steps(session, version)
    if problem is not None:
        raise HTTPException(status_code=400, detail=f"'{config.name}': {problem}")


def _check_suites(session: SessionDep, config_ids: list[UUID]) -> None:
    # a suíte pode rodar no rascunho: não exige versão publicada
    config_repo = ConfigRepository(session)
    for config_id in config_ids:
        config = config_repo.get_config_to_link(config_id)
        if config is None:
            raise HTTPException(status_code=400, detail=f"suíte de {config_id} não existe")
        if config.archived_at is not None:
            raise HTTPException(status_code=400, detail=f"'{config.name}' está arquivado")


def locked_integration(session: Session, integration_id: UUID) -> Integration:
    """Trava a integração: renovar, revogar e mudar o acesso não correm entre si."""
    integration = session.scalar(
        select(Integration).where(Integration.id == integration_id).with_for_update()
    )
    if integration is None:
        raise HTTPException(status_code=404, detail="Integração não encontrada")
    return integration


def refuse_revoked(integration: Integration) -> None:
    if integration.revoked_at is not None:
        raise HTTPException(status_code=409, detail="Integração revogada: crie outra")


def _refuse_empty_access(body: IntegrationUpdate) -> None:
    released = body.agent_ids or body.team_ids or body.workflow_ids or body.eval_ids
    if not (released or body.data_subjects):
        raise HTTPException(
            status_code=400,
            detail="Escolha ao menos um agente, time, workflow, suíte de testes ou pedidos do "
            "titular",
        )


def _person_limit_usd(integration: Integration) -> float | None:
    limit_usd = integration.person_monthly_usd
    return float(limit_usd) if limit_usd is not None else None


def _apply_access(integration: Integration, body: IntegrationUpdate) -> None:
    integration.name = body.name
    if "person_monthly_usd" in body.model_fields_set:
        # script que ainda não conhece o campo não apaga o teto sem querer
        integration.person_monthly_usd = person_limit(body.person_monthly_usd)
    integration.agent_ids = [str(i) for i in body.agent_ids]
    integration.team_ids = [str(i) for i in body.team_ids]
    integration.workflow_ids = [str(i) for i in body.workflow_ids]
    integration.eval_ids = [str(i) for i in body.eval_ids]
    integration.scopes = integration_scopes(
        body.agent_ids,
        body.team_ids,
        body.eval_ids,
        body.data_subjects,
        workflow_ids=body.workflow_ids,
    )


def _added(requested: list[UUID], current: list[str]) -> list[UUID]:
    return [config_id for config_id in requested if str(config_id) not in current]


def _access_snapshot(integration: Integration) -> dict[str, object]:
    """Nome e acesso como vão para a trilha de auditoria."""
    return {
        "name": integration.name,
        "agent_ids": integration.agent_ids,
        "team_ids": integration.team_ids,
        "workflow_ids": integration.workflow_ids,
        "eval_ids": integration.eval_ids,
        "data_subjects": _DATA_SUBJECTS_SCOPE in integration.scopes,
        "person_monthly_usd": _person_limit_usd(integration),
    }


def actor_of(request: Request) -> str:
    return str(getattr(request.state, "user_id", None) or "panel")


def revoked_tokens_of(request: Request) -> RevokedTokens | None:
    """Cache deste processo, que passa a valer na hora; os outros releem no TTL."""
    return getattr(request.app.state, "revoked_tokens", None)


def _new_credential(
    session: Session, integration: Integration, expires_in_days: int, actor: str
) -> tuple[IntegrationToken, str]:
    """Grava a credencial e assina o token dela, com o `sub` da integração."""
    expires_in = timedelta(days=expires_in_days)
    jti = uuid4().hex
    credential = IntegrationToken(
        id=uuid4(),
        integration_id=integration.id,
        jti=jti,
        scopes=integration.scopes,
        created_by=actor,
        # relógio da API também na criação: a ordem entre credenciais decide qual é a atual
        created_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + expires_in,
        signing_kid=current_kid(),
        expiry_notice_days=notice_already_due(expires_in_days),
    )
    session.add(credential)
    token = issue_token(
        f"{INTEGRATION_PREFIX}{integration.id}",
        integration.scopes,
        expires_in=int(expires_in.total_seconds()),
        jti=jti,
    )
    return credential, token


def _issued(
    session: Session, integration: Integration, token: str, resources: list[IssuedResource]
) -> IssuedIntegration:
    settings = get_settings()
    public_base_url = None if settings.mcp_oauth_enabled else settings.public_base_url
    return IssuedIntegration(
        **_to_response(session, integration).model_dump(),
        token=token,
        resources=resources,
        mcp_url=f"{public_base_url.rstrip('/')}/mcp" if public_base_url else None,
    )


@router.get("", response_model=list[IntegrationResponse])
def list_integrations(session: SessionDep) -> list[IntegrationResponse]:
    integrations = session.scalars(
        select(Integration).order_by(Integration.created_at.desc())
    ).all()
    credentials = _credentials(session, [integration.id for integration in integrations])
    return [
        _response_fields(integration, credentials[integration.id]) for integration in integrations
    ]


@router.post("", response_model=IssuedIntegration, status_code=201)
def issue(body: IntegrationInput, session: SessionDep, request: Request) -> IssuedIntegration:
    """Cria a integração com o acesso escolhido e a primeira credencial, mostrada uma vez."""
    _refuse_empty_access(body)
    resources = [
        *_check_resources(session, body.agent_ids, ConfigKind.agent),
        *_check_resources(session, body.team_ids, ConfigKind.team),
        *_check_resources(session, body.workflow_ids, ConfigKind.workflow),
    ]
    _check_suites(session, body.eval_ids)

    actor = actor_of(request)
    integration = Integration(id=uuid4(), created_by=actor)
    _apply_access(integration, body)
    session.add(integration)
    session.flush()
    _, token = _new_credential(session, integration, body.expires_in_days, actor)
    default_budget = get_settings().default_integration_budget_usd
    if default_budget > 0:
        # integração nova já nasce com teto: token vazado não vira proxy de LLM sem limite (LLM-05)
        session.add(
            CallerBudget(
                subject=f"{INTEGRATION_PREFIX}{integration.id}",
                monthly_usd=Decimal(str(default_budget)),
                warn_percent=80,
                hard_stop=True,
                updated_by=actor,
            )
        )
    session.commit()
    logger.info("integração criada", extra={"integration_id": str(integration.id)})
    return _issued(session, integration, token, resources)


@router.put("/{integration_id}", response_model=IntegrationResponse)
def update_access(
    integration_id: UUID, body: IntegrationUpdate, session: SessionDep, request: Request
) -> IntegrationResponse:
    """Muda nome e acesso da integração; vale para as credenciais já emitidas."""
    _refuse_empty_access(body)
    integration = locked_integration(session, integration_id)
    refuse_revoked(integration)
    # só o que entra agora é conferido: um config já liberado que foi removido depois não
    # pode impedir o owner de mudar o resto
    _check_resources(session, _added(body.agent_ids, integration.agent_ids), ConfigKind.agent)
    _check_resources(session, _added(body.team_ids, integration.team_ids), ConfigKind.team)
    _check_resources(
        session, _added(body.workflow_ids, integration.workflow_ids), ConfigKind.workflow
    )
    _check_suites(session, _added(body.eval_ids, integration.eval_ids))
    before = _access_snapshot(integration)
    _apply_access(integration, body)
    scopes = list(integration.scopes)
    note(request, before=before, after=_access_snapshot(integration))
    session.commit()
    revoked_tokens = revoked_tokens_of(request)
    if revoked_tokens is not None:
        revoked_tokens.set_scopes(f"{INTEGRATION_PREFIX}{integration_id}", scopes)
    logger.info("acesso da integração alterado", extra={"integration_id": str(integration_id)})
    return _to_response(session, integration)


@router.post("/{integration_id}/credentials", response_model=IssuedIntegration, status_code=201)
def renew(
    integration_id: UUID, body: CredentialRenewal, session: SessionDep, request: Request
) -> IssuedIntegration:
    """Emite outra credencial da mesma integração; a anterior vale até o fim da sobreposição."""
    integration = locked_integration(session, integration_id)
    refuse_revoked(integration)
    now = datetime.now(UTC)
    active = list(
        session.scalars(
            select(IntegrationToken).where(
                IntegrationToken.integration_id == integration_id, active_credentials(now)
            )
        )
    )
    if len(active) >= MAX_ACTIVE_CREDENTIALS:
        raise HTTPException(
            status_code=409,
            detail="A integração já tem duas credenciais ativas: revogue uma antes de renovar",
        )
    overlap_end = now + timedelta(days=body.overlap_days)
    for previous in active:
        if body.overlap_days == 0:
            previous.revoked_at = now
        else:
            # a que sobrou de uma renovação anterior não ganha prazo novo
            previous.overlap_ends_at = min(previous.overlap_ends_at or overlap_end, overlap_end)
    replaced = [(previous.jti, previous.overlap_ends_at) for previous in active]
    credential, token = _new_credential(
        session, integration, body.expires_in_days, actor_of(request)
    )
    note(request, credential_id=str(credential.id), overlap_days=body.overlap_days)
    session.commit()
    revoked_tokens = revoked_tokens_of(request)
    if revoked_tokens is not None:
        for jti, ends_at in replaced:
            if body.overlap_days == 0 or ends_at is None:
                revoked_tokens.revoke_now(jti)
            else:
                revoked_tokens.retire_at(jti, ends_at.timestamp())
    logger.info("credencial de integração renovada", extra={"integration_id": str(integration_id)})
    return _issued(session, integration, token, _released_resources(session, integration))


def _released_resources(session: Session, integration: Integration) -> list[IssuedResource]:
    """Agentes, times e workflows liberados que seguem publicados, para a tela do token emitido."""
    config_repo = ConfigRepository(session)
    resources = []
    for config_id in [
        *integration.agent_ids,
        *integration.team_ids,
        *integration.workflow_ids,
    ]:
        config = config_repo.get_config(UUID(config_id))
        if config is not None and config.current_version is not None:
            current = config.current_version
            resources.append(
                IssuedResource(id=config.id, name=current.name, description=current.description)
            )
    return resources


@router.delete("/{integration_id}/credentials/{credential_id}", response_model=IntegrationResponse)
def revoke_credential(
    integration_id: UUID, credential_id: UUID, session: SessionDep, request: Request
) -> IntegrationResponse:
    """Revoga uma credencial só; a integração continua e pode ser renovada."""
    integration = locked_integration(session, integration_id)
    credential = session.get(IntegrationToken, credential_id)
    if credential is None or credential.integration_id != integration_id:
        raise HTTPException(status_code=404, detail="Credencial não encontrada")
    _revoke(session, [credential], request)
    return _to_response(session, integration)


@router.delete("/{integration_id}", response_model=IntegrationResponse)
def revoke(integration_id: UUID, session: SessionDep, request: Request) -> IntegrationResponse:
    """Revoga a integração e todas as credenciais; revogar de novo não muda nada."""
    integration = locked_integration(session, integration_id)
    if integration.revoked_at is None:
        integration.revoked_at = datetime.now(UTC)
        # as de teste em uso também caem, e nada mais sai pelo webhook
        credentials = list(
            session.scalars(
                select(IntegrationToken).where(IntegrationToken.integration_id == integration_id)
            )
        )
        outbound.remove(session, integration)
        _revoke(session, credentials, request)
        logger.info("integração revogada", extra={"integration_id": str(integration_id)})
    return _to_response(session, integration)


def _revoke(session: Session, credentials: list[IntegrationToken], request: Request) -> None:
    """Revoga e grava; este processo recusa na hora, os outros na próxima recarga do cache."""
    now = datetime.now(UTC)
    revoked_jtis = []
    for credential in credentials:
        if credential.revoked_at is None:
            credential.revoked_at = now
            revoked_jtis.append(credential.jti)
    session.commit()
    revoked_tokens = revoked_tokens_of(request)
    if revoked_tokens is not None:
        for jti in revoked_jtis:
            revoked_tokens.revoke_now(jti)
