"""Kit do integrador (ADR-0057): endereço da API e "testar agora" com credencial de minutos."""

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.audit import note
from app.auth import current_kid, issue_token
from app.authz import Scope, require_scopes
from app.db import SessionDep, get_engine
from app.integrations import INTEGRATION_PREFIX, SCOPE_CEILING_CLAIM, integration_scopes
from app.models.config import AgentConfig
from app.models.integration import IntegrationToken
from app.routers.integrations import (
    actor_of,
    locked_integration,
    refuse_revoked,
    revoked_tokens_of,
)
from app.settings import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/integrations",
    tags=["integrations"],
    dependencies=[Depends(require_scopes(Scope.INTEGRATIONS_WRITE))],
)

TEST_TTL = timedelta(minutes=5)
# menor que a validade da credencial: o run não sobrevive a ela
TEST_TIMEOUT_S = 240
# separa a conversa e a memória do teste das dos usuários finais de verdade
TEST_END_USER = "teste-do-painel"
HEALTH_TIMEOUT_S = 5.0

_RUN_STATUS = {
    "COMPLETED": "success",
    "PAUSED": "paused",
    "CANCELLED": "cancelled",
    "ERROR": "error",
}


class ApiAddress(BaseModel):
    # endereço público da API, sem barra no fim; nulo sem API_DOMAIN nem PUBLIC_BASE_URL
    base_url: str | None
    # unreachable: a própria API não conseguiu chegar nele
    status: Literal["ok", "unreachable", "not_configured"]


class TestCallInput(BaseModel):
    config_id: UUID
    message: str = Field(min_length=1, max_length=4000)


class TestCallResult(BaseModel):
    # refused: a API recusou a chamada, e `content` traz o motivo
    status: Literal["success", "paused", "cancelled", "error", "refused"]
    http_status: int
    content: str
    run_id: str | None
    session_id: str | None


@router.get("/kit/address", response_model=ApiAddress)
def api_address() -> ApiAddress:
    """Endereço que o integrador chama e se a API responde nele.

    A conferência sai do próprio servidor: rede que não deixa a máquina chamar o próprio
    endereço público aparece como `unreachable` mesmo funcionando de fora.
    """
    configured = get_settings().public_base_url
    if not configured:
        return ApiAddress(base_url=None, status="not_configured")
    base_url = configured.rstrip("/")
    return ApiAddress(base_url=base_url, status="ok" if _answers(base_url) else "unreachable")


def _answers(base_url: str) -> bool:
    """Se quem responde no endereço é uma API do Automata; o painel e a página 404 não são.

    O endereço é configuração de quem opera a instância, não entrada de usuário: pode ser
    interno, e por isso não passa pelo filtro de saída.
    """
    try:
        response = httpx.get(f"{base_url}/health", timeout=HEALTH_TIMEOUT_S)
        body = response.json()
    except httpx.HTTPError, httpx.InvalidURL, ValueError:
        return False
    return isinstance(body, dict) and "revision" in body and "status" in body


@dataclass(frozen=True)
class _TestCredential:
    """Credencial emitida para uma chamada; o token não sai deste processo."""

    credential_id: UUID
    jti: str
    token: str
    path: str


def _issue(
    session: Session, integration_id: UUID, config_id: UUID, request: Request
) -> _TestCredential:
    """Credencial de 5 minutos que só alcança o config escolhido, com o `sub` da integração."""
    integration = locked_integration(session, integration_id)
    refuse_revoked(integration)
    released = {
        "agent": integration.agent_ids,
        "team": integration.team_ids,
        "workflow": integration.workflow_ids,
    }
    kind = session.scalar(select(AgentConfig.kind).where(AgentConfig.id == config_id))
    if kind is None or str(config_id) not in released[kind]:
        raise HTTPException(status_code=400, detail="A integração não tem acesso a este recurso")
    ids = {f"{kind}_ids": [config_id]}
    scopes = integration_scopes(
        ids.get("agent_ids", []), ids.get("team_ids", []), workflow_ids=ids.get("workflow_ids")
    )
    now = datetime.now(UTC)
    # a trilha guarda quem testou; a credencial vencida não serve a mais nada
    session.execute(
        delete(IntegrationToken).where(
            IntegrationToken.integration_id == integration_id,
            IntegrationToken.test_config_id.is_not(None),
            IntegrationToken.expires_at < now,
        )
    )
    credential = IntegrationToken(
        id=uuid4(),
        integration_id=integration.id,
        jti=uuid4().hex,
        scopes=scopes,
        created_by=actor_of(request),
        expires_at=now + TEST_TTL,
        signing_kid=current_kid(),
        test_config_id=config_id,
    )
    session.add(credential)
    token = issue_token(
        f"{INTEGRATION_PREFIX}{integration.id}",
        scopes,
        expires_in=int(TEST_TTL.total_seconds()),
        jti=credential.jti,
        # os scopes atuais da integração não podem alargar esta credencial
        extra={SCOPE_CEILING_CLAIM: True},
    )
    issued = _TestCredential(credential.id, credential.jti, token, f"/{kind}s/{config_id}/runs")
    note(
        request,
        credential_id=str(credential.id),
        config_id=str(config_id),
        expires_at=credential.expires_at,
    )
    session.commit()
    return issued


def _discard(credential_id: UUID) -> None:
    with Session(get_engine()) as session:
        credential = session.get(IntegrationToken, credential_id)
        if credential is not None and credential.revoked_at is None:
            credential.revoked_at = datetime.now(UTC)
            session.commit()


async def _call(app: Any, credential: _TestCredential, message: str) -> httpx.Response:
    """Chama a rota pública inteira, com os middlewares, sem sair do processo."""
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://automata") as client:
        return await client.post(
            credential.path,
            headers={"Authorization": f"Bearer {credential.token}"},
            data={
                "message": message,
                "stream": "false",
                "factory_input": json.dumps({"end_user": TEST_END_USER}),
            },
        )


def _result(response: httpx.Response) -> TestCallResult:
    """Resposta da rota de run no formato da tela."""
    try:
        body = response.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    if response.status_code != 200:
        detail = body.get("detail")
        return TestCallResult(
            status="refused",
            http_status=response.status_code,
            content=detail if isinstance(detail, str) else "A API recusou a chamada.",
            run_id=None,
            session_id=None,
        )
    content = body.get("content")
    return TestCallResult(
        status=_RUN_STATUS.get(str(body.get("status")), "error"),
        http_status=response.status_code,
        # saída estruturada chega como objeto
        content=content
        if isinstance(content, str)
        else json.dumps(content, ensure_ascii=False)
        if content is not None
        else "",
        run_id=body.get("run_id"),
        session_id=body.get("session_id"),
    )


@router.post("/{integration_id}/test", response_model=TestCallResult)
async def test_call(
    integration_id: UUID, body: TestCallInput, session: SessionDep, request: Request
) -> TestCallResult:
    """Chama o recurso escolhido como o integrador chamaria, com uma credencial de 5 minutos.

    A credencial nasce, é usada e é revogada aqui dentro: nem a resposta nem o navegador a
    veem. O run é de verdade: conta no consumo e no orçamento da integração.
    """
    credential = await run_in_threadpool(_issue, session, integration_id, body.config_id, request)
    # tarefa própria: quem chama e o id da requisição de dentro não vazam para esta
    call = asyncio.create_task(_call(request.app.state.public_app, credential, body.message))
    try:
        response = await asyncio.wait_for(call, TEST_TIMEOUT_S)
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="O teste passou de 4 minutos") from exc
    finally:
        revoked_tokens = revoked_tokens_of(request)
        if revoked_tokens is not None:
            revoked_tokens.revoke_now(credential.jti)
        await run_in_threadpool(_discard, credential.credential_id)
    return _result(response)
