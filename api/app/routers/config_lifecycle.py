"""Duplicar, arquivar, exportar e importar configs (ADR-0055)."""

import logging
import re
import unicodedata
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.audit import note
from app.authz import Scope, require_scopes
from app.db import SessionDep
from app.models.config import AgentConfig
from app.repositories.config import ConfigRepository
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.mcp_server import McpServerRepository
from app.routers.configs import _to_response, require_mcp_confirmation_policy
from app.schemas.config import AgentConfigResponse, ConfigPayload
from app.schemas.config_portability import ConfigPackage, ImportResult
from app.services.config import ConfigService, PlanLimitError
from app.services.config_lifecycle import archive, archive_blockers, duplicate
from app.services.config_portability import Importer, PortabilityError, export_config

router = APIRouter(prefix="/api/v1/configs", tags=["configs"])
logger = logging.getLogger(__name__)


def _config_or_404(session: Session, config_id: UUID, *, lock: bool = False) -> AgentConfig:
    config = session.get(AgentConfig, config_id, with_for_update=lock or None)
    if config is None:
        raise HTTPException(status_code=404, detail="Config não encontrada")
    return config


@router.post(
    "/{config_id}/duplicate",
    response_model=AgentConfigResponse,
    status_code=201,
    dependencies=[Depends(require_scopes(Scope.CONFIGS_WRITE))],
)
def duplicate_config(config_id: UUID, session: SessionDep, request: Request) -> AgentConfigResponse:
    """Cria um config novo com o rascunho deste, ou a versão vigente, como rascunho."""
    source = _config_or_404(session, config_id)
    repo = ConfigRepository(session)
    service = ConfigService(repo, McpServerRepository(session), KnowledgeBaseRepository(session))
    try:
        created, payload = duplicate(repo, service, source, author="panel")
    except PlanLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if payload is not None:
        # a cópia não é atalho para levar uma dispensa de confirmação do owner
        require_mcp_confirmation_policy(request, created, payload, session)
    response = _to_response(created)
    session.commit()
    request.app.state.published_agents.sync()
    note(request, created_config_id=created.id)
    return response


@router.post(
    "/{config_id}/archive",
    response_model=AgentConfigResponse,
    dependencies=[Depends(require_scopes(Scope.CONFIGS_PUBLISH))],
)
def archive_config(config_id: UUID, session: SessionDep, request: Request) -> AgentConfigResponse:
    """Tira de circulação. Recusado enquanto um time, workflow, canal ou token depender dele."""
    # quem cria vínculo prende a mesma linha (get_config_to_link), e um dos dois espera
    config = _config_or_404(session, config_id, lock=True)
    if config.archived_at is None:
        blockers = archive_blockers(session, config)
        if blockers:
            raise HTTPException(status_code=409, detail=f"Ainda em uso por: {', '.join(blockers)}.")
        archive(session, config)
    response = _to_response(config)
    session.commit()
    request.app.state.published_agents.sync()
    logger.info("config arquivada", extra={"config_id": str(config_id)})
    return response


@router.delete(
    "/{config_id}/archive",
    response_model=AgentConfigResponse,
    dependencies=[Depends(require_scopes(Scope.CONFIGS_PUBLISH))],
)
def unarchive_config(config_id: UUID, session: SessionDep, request: Request) -> AgentConfigResponse:
    """Volta a circular, se o plano tem lugar e o que a versão vigente cita ainda serve."""
    config = _config_or_404(session, config_id, lock=True)
    if config.archived_at is not None:
        repo = ConfigRepository(session)
        service = ConfigService(repo, McpServerRepository(session))
        current = repo.get_version(config.current_version_id) if config.current_version_id else None
        try:
            service.check_plan_limit()
            if current is not None:
                # enquanto esteve fora, quem ele cita pôde ser arquivado ou mudar
                service.check_activation(config, ConfigPayload.model_validate(current.payload))
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        config.archived_at = None
        session.flush()
    response = _to_response(config)
    session.commit()
    request.app.state.published_agents.sync()
    return response


def _file_name(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60] or "config"


@router.get(
    "/{config_id}/export",
    response_model=ConfigPackage,
    # o arquivo leva as instruções: quem só lê a lista não baixa
    dependencies=[Depends(require_scopes(Scope.CONFIGS_WRITE))],
)
def export(config_id: UUID, session: SessionDep, response: Response) -> ConfigPackage:
    """Arquivo com a versão vigente e o que ela cita, sem segredo, URL nem conteúdo de base."""
    config = _config_or_404(session, config_id)
    try:
        package = export_config(session, config)
    except PortabilityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    response.headers["Content-Disposition"] = (
        f'attachment; filename="{_file_name(config.name)}.automata.json"'
    )
    return package


def _import(package: ConfigPackage, session: Session, request: Request) -> ImportResult:
    def check_write(config: AgentConfig, payload: ConfigPayload) -> None:
        # como no salvamento: vínculo sem a lista de confirmação ganha todas
        require_mcp_confirmation_policy(request, config, payload, session, draft_input=True)

    return Importer(session, author="panel", check_write=check_write).run(package)


@router.post(
    "/import/preview",
    response_model=ImportResult,
    dependencies=[Depends(require_scopes(Scope.CONFIGS_WRITE))],
)
def preview_import(body: ConfigPackage, session: SessionDep, request: Request) -> ImportResult:
    """Faz a importação inteira e desfaz: mostra o que cria, o que aproveita e o que falta."""
    try:
        result = _import(body, session, request)
    except (PortabilityError, PlanLimitError) as exc:
        return ImportResult(configs=[], warnings=[], errors=[str(exc)])
    except HTTPException as exc:
        return ImportResult(configs=[], warnings=[], errors=[str(exc.detail)])
    finally:
        session.rollback()
    for imported in result.configs:
        if imported.created:
            # o id nasceu numa transação desfeita
            imported.id = None
    return result


@router.post(
    "/import",
    response_model=ImportResult,
    status_code=201,
    dependencies=[Depends(require_scopes(Scope.CONFIGS_WRITE))],
)
def import_config(body: ConfigPackage, session: SessionDep, request: Request) -> ImportResult:
    """Grava os rascunhos numa transação só: ou entra tudo, ou nada."""
    try:
        result = _import(body, session, request)
    except PlanLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PortabilityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.commit()
    request.app.state.published_agents.sync()
    note(
        request, created_config_ids=[imported.id for imported in result.configs if imported.created]
    )
    return result
