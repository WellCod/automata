import asyncio
import logging
import re
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager, suppress

from agno.agent import Agent
from agno.agent.factory import AgentFactory
from agno.agent.protocol import AgentProtocol
from agno.agent.remote import RemoteAgent
from agno.os.authz import Authorization, ScopeAuthorizationProvider
from agno.os.config import MCPConfig
from agno.team import RemoteTeam, Team
from agno.team.factory import TeamFactory
from agno.workflow import RemoteWorkflow, Workflow
from agno.workflow.factory import WorkflowFactory
from fastapi import FastAPI, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from app.agents.factory import make_agent_factory, make_team_factory
from app.agents.models_map import demo_replay
from app.agents.registry import PublishedAgents
from app.agents.workflow_factory import make_workflow_factory
from app.approvers import ApproverMiddleware
from app.audit import AuditMiddleware
from app.auth import verification_keys
from app.authz import AGENT_OS_ROUTE_SCOPES
from app.background import background_queue
from app.continue_guard import ContinueGuardMiddleware
from app.db import get_engine
from app.evals.runner import fail_stale as fail_stale_evals
from app.evals.scheduler import run_forever as run_scheduled_evals
from app.integrations import RevocationMiddleware, RevokedTokens
from app.knowledge.ingest import fail_stale
from app.logging_config import configure_logging, request_id_var
from app.mcp_auth import JWTMCPAuth, MCPAgentOS, OAuthMCPAuth, OAuthMCPMiddleware
from app.proxy import is_https
from app.rate_limit import make_rate_limiter
from app.routers import PROTECTED_ROUTERS
from app.routers.auth import router as auth_router
from app.routers.channel_hooks import router as channel_hooks_router
from app.routers.connector_webhook import router as connector_webhook_router
from app.routers.health import router as health_router
from app.routers.share_public import router as share_public_router
from app.routers.widget_public import router as widget_public_router
from app.run_limit import RunRateLimitMiddleware
from app.runtime_privacy import RuntimePrivacyMiddleware
from app.session_id import SessionIdMiddleware
from app.settings import get_settings
from app.telemetry import attach_otlp
from app.trace_storage import PrivacyPostgresDb
from app.websocket_guard import NoWebSocketMiddleware

logger = logging.getLogger(__name__)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Cabeçalhos de segurança em toda resposta; HSTS só quando o cliente chegou por HTTPS."""

    async def dispatch(self, request: Request, call_next: object) -> Response:
        response: Response = await call_next(request)  # type: ignore[operator]
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if is_https(request):
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{1,64}")


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Id da request no contexto do log e no cabeçalho da resposta; uma linha de log por request."""

    async def dispatch(self, request: Request, call_next: object) -> Response:
        # o cliente pode mandar o próprio id para correlacionar, mas só num formato curto:
        # ele entra no log e na trilha de auditoria (Fase 49)
        client_request_id = request.headers.get("X-Request-ID", "")
        request_id = (
            client_request_id if _REQUEST_ID.fullmatch(client_request_id) else str(uuid.uuid4())
        )
        request_id_token = request_id_var.set(request_id)
        try:
            response: Response = await call_next(request)  # type: ignore[operator]
            response.headers["X-Request-ID"] = request_id
        finally:
            request_id_var.reset(request_id_token)
        logger.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "request_id": request_id,
            },
        )
        return response


AgentList = list[Agent | RemoteAgent | AgentProtocol | AgentFactory]


_RUNTIME_PREFIXES = ("/agents", "/teams", "/workflows", "/mcp", "/config")


class SyncPublishedAgentsMiddleware(BaseHTTPMiddleware):
    """Registra no AgentOS configs publicados por outros workers antes de rotas do runtime."""

    def __init__(self, app: object, published: PublishedAgents) -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self._published = published

    async def dispatch(self, request: Request, call_next: object) -> Response:
        if request.url.path.startswith(_RUNTIME_PREFIXES) and self._published.is_stale():
            await run_in_threadpool(self._published.sync)
        response: Response = await call_next(request)  # type: ignore[operator]
        return response


def _lifespan_for(protected: FastAPI) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    """Lifespan do app externo: o do AgentOS montado e o laço das suítes agendadas.

    O Starlette não roda o lifespan de um app montado. Sem entrar nele aqui, o
    servidor MCP do AgentOS (/mcp) respondia 500, "Task group is not initialized",
    e os demais lifespans do Agno (banco, fila de background, cliente HTTP) não subiam.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with protected.router.lifespan_context(protected):
            task: asyncio.Task[None] | None = None
            if get_settings().eval_scheduler_enabled and not demo_replay():
                task = asyncio.create_task(run_scheduled_evals())
            try:
                yield
            finally:
                if task is not None:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task

    return lifespan


def _fail_stale_evals() -> None:
    """Marca como falha as suítes interrompidas; banco fora do ar não impede o boot."""
    try:
        failed = fail_stale_evals()
    except Exception as exc:
        logger.warning("falha ao revisar suítes presas", extra={"error": str(exc)})
        return
    if failed:
        logger.warning("suítes interrompidas marcadas como falha", extra={"count": failed})


def _fail_stale_ingestions() -> None:
    """Marca como falha as ingestões que ficaram em processamento quando a API caiu."""
    # com o worker separado (ADR-0039), o conteúdo parado está na fila: o worker cuida
    if get_settings().ingest_worker:
        return
    # banco fora do ar no boot não pode impedir a API de subir (o /health acusa)
    try:
        failed = fail_stale()
    except Exception as exc:
        logger.warning("falha ao revisar ingestões presas", extra={"error": str(exc)})
        return
    if failed:
        logger.warning("ingestões interrompidas marcadas como falha", extra={"count": failed})


def create_app(
    auto_provision_dbs: bool = True,
    enable_auth: bool = True,
    enable_mcp_server: bool = True,
) -> FastAPI:
    """App externo com as rotas públicas e o AgentOS, com as rotas protegidas, montado em `/`."""
    settings = get_settings()
    if settings.mcp_oauth_enabled and enable_mcp_server and not enable_auth:
        raise ValueError("OAuth no MCP exige autenticação ativa")
    oauth_mcp = OAuthMCPAuth(settings) if settings.mcp_oauth_enabled and enable_mcp_server else None
    configure_logging(settings.log_level)
    # o engine da API: um pool só para o Automata e o Agno, dentro do DB_POOL_SIZE (OPS-09)
    agno_db = PrivacyPostgresDb(db_engine=get_engine())

    # Fora de dev o schema e as páginas de docs não são servidos; o export do
    # OpenAPI para o painel usa app.openapi() direto (scripts/export_openapi.py)
    docs_routes: dict[str, str | None] = (
        {} if settings.docs_enabled else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    )
    base = FastAPI(title="automata", **docs_routes)  # type: ignore[arg-type]
    for router in PROTECTED_ROUTERS:
        base.include_router(router)
    base.state.enforce_scopes = enable_auth
    # O JWT do AgentOS inicializa o estado da sessão antes deste middleware.
    base.add_middleware(SessionIdMiddleware)
    # também depende do JWT: confere quem decide antes de a rota do AgentOS exigir o dono
    base.add_middleware(ApproverMiddleware)

    # Mantém a política no JWT do Automata (ADR-0005). O Agno 3.3 habilita o
    # cadastro de papéis no banco e monta /authz quando não há provedor explícito.
    authorization: Authorization | bool = (
        Authorization(
            verification_keys=verification_keys(),
            algorithm="RS256",
            authorization_provider=ScopeAuthorizationProvider(),
        )
        if enable_auth
        else False
    )

    # Lista compartilhada com o AgentOS, que a lê a cada request
    factories: AgentList = []
    teams: list[Team | RemoteTeam | TeamFactory] = []
    # lista mutável: sem ela os.workflows fica None e o registro sem restart não pega
    workflows: list[Workflow | RemoteWorkflow | WorkflowFactory] = []
    published = PublishedAgents(
        factories,
        lambda config_id: make_agent_factory(config_id, agno_db),
        teams=teams,
        make_team_factory=lambda config_id: make_team_factory(config_id, agno_db),
        workflows=workflows,
        make_workflow_factory=lambda config_id: make_workflow_factory(config_id, agno_db),
    )
    published.sync()
    _fail_stale_ingestions()
    _fail_stale_evals()
    base.state.published_agents = published
    base.state.agno_db = agno_db if settings.tracing_enabled else None
    revoked = RevokedTokens()
    base.state.revoked_tokens = revoked

    mcp_auth = oauth_mcp or (JWTMCPAuth() if enable_auth and enable_mcp_server else None)

    protected = MCPAgentOS(
        id="automata",
        db=agno_db,
        agents=factories,
        teams=teams,
        workflows=workflows,
        base_app=base,
        auto_provision_dbs=auto_provision_dbs,
        authorization=authorization,
        # cada usuário só vê as próprias sessões; na v3 a opção saiu do AuthorizationConfig
        user_isolation=enable_auth,
        # sem o server card público da v3 (GET /mcp): nada em /mcp responde sem token
        mcp=MCPConfig(default_tools=True, server_card=False) if enable_mcp_server else False,
        mcp_auth=mcp_auth,
        tracing=settings.tracing_enabled,
        # o lifespan agora roda: sem isto, o boot mandaria telemetria de lançamento ao Agno
        telemetry=False,
        queue=background_queue(settings),
    ).get_app()
    protected.state.scope_mappings.update(AGENT_OS_ROUTE_SCOPES)
    # o AgentOS acabou de montar o provider global; o OTLP entra como segundo destino
    attach_otlp(settings)

    # auth_router fica fora do middleware do Agno: /login precisa ser público
    # (não tem como exigir JWT para obter JWT). O /users tem proteção própria
    # via _require_admin que verifica JWT + scope agent_os:admin.
    outer: FastAPI = FastAPI(title="automata", lifespan=_lifespan_for(protected), **docs_routes)  # type: ignore[arg-type]
    outer.state.rate_limiter = make_rate_limiter(settings.redis_url, limit=5, window=60)
    outer.state.revoked_tokens = revoked
    # as rotas protegidas rodam no app do AgentOS e limitam a busca na base com o mesmo
    protected.state.rate_limiter = outer.state.rate_limiter
    # o "testar agora" do kit passa pela porta de entrada inteira, com os middlewares (ADR-0057)
    protected.state.public_app = outer
    # cada add_middleware põe o novo por fora: o último adicionado é o primeiro a rodar
    outer.add_middleware(SyncPublishedAgentsMiddleware, published=published)
    # runs por minuto por quem chama, depois de saber o sub (LLM-05)
    outer.add_middleware(RunRateLimitMiddleware)
    # aprovação só da tool pendente, com os argumentos mostrados (LLM-03)
    outer.add_middleware(ContinueGuardMiddleware)
    outer.add_middleware(RuntimePrivacyMiddleware)
    if enable_auth:
        outer.add_middleware(RevocationMiddleware, revoked=revoked)
    if oauth_mcp is not None:
        outer.add_middleware(OAuthMCPMiddleware, verifier=oauth_mcp)
    # dentro do RequestID, para a trilha levar o mesmo request_id do log (ADR-0041)
    outer.add_middleware(AuditMiddleware)
    outer.add_middleware(SecurityHeadersMiddleware)
    outer.add_middleware(RequestIDMiddleware)
    # /workflows/ws do AgentOS escapa da revogação e da trilha (Fase 51)
    outer.add_middleware(NoWebSocketMiddleware)
    outer.include_router(auth_router)
    outer.include_router(health_router)
    # webhook da origem dos conectores (ADR-0039): público, protegido pela assinatura
    outer.include_router(connector_webhook_router)
    # webhook dos canais de conversa (ADR-0044): público, protegido pela assinatura
    outer.include_router(channel_hooks_router)
    # visitante do link de teste (ADR-0059): público, com o segredo do link no lugar do JWT
    outer.include_router(share_public_router)
    # chat do site do cliente (ADR-0060): público, com a origem e a credencial do visitante
    outer.include_router(widget_public_router)
    outer.mount("/", protected)
    return outer


app = create_app()
