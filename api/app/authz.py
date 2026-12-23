"""Autorização por scope nas rotas próprias (/api/v1).

O middleware JWT do AgentOS valida assinatura e popula request.state.scopes,
mas só exige scope nas rotas do mapa padrão dele. As rotas próprias declaram
o scope exigido com estas dependências.
"""

import re
from collections.abc import Callable

from agno.os.scopes import has_required_scopes
from fastapi import HTTPException, Request


class Scope:
    CONFIGS_READ = "configs:read"
    CONFIGS_WRITE = "configs:write"
    CONFIGS_PUBLISH = "configs:publish"
    METRICS_READ = "metrics:read"
    MCP_SERVERS_READ = "mcp_servers:read"
    # Define para onde a API conecta e com qual credencial: nenhum papel além do
    # owner (agent_os:admin) recebe este scope
    MCP_SERVERS_WRITE = "mcp_servers:write"
    # Bases de conhecimento (ADR-0012): editor cria e alimenta, viewer consulta
    KNOWLEDGE_READ = "knowledge_bases:read"
    KNOWLEDGE_WRITE = "knowledge_bases:write"
    # credencial de conector define com que conta a API sai (ADR-0024): só owner
    KNOWLEDGE_CONNECTORS_WRITE = "knowledge_connectors:write"
    # memórias de usuários finais (ADR-0025): dado pessoal, só owner
    MEMORIES_ADMIN = "memories:admin"
    # Suíte de testes por agente e time (ADR-0015): editor escreve e roda, viewer vê
    EVALS_READ = "evals:read"
    EVALS_WRITE = "evals:write"
    EVALS_RUN = "evals:run"
    # Gestão de usuários: só owner
    USERS_ADMIN = "users:admin"
    # Emitir token para terceiros: também só owner
    INTEGRATIONS_WRITE = "integrations:write"
    # estado da rotação das chaves da instância (ADR-0026): só owner
    KEYS_ADMIN = "keys:admin"
    # orçamento por quem chama (ADR-0031): só owner
    BUDGETS_ADMIN = "budgets:admin"
    # dados de um titular (ADR-0032): só owner
    DATA_SUBJECTS_ADMIN = "data_subjects:admin"
    # token de integração que pede pelo titular (ADR-0036): vê só os pedidos dele
    DATA_SUBJECTS_REQUEST = "data_subjects:request"
    # piso de guardrails da instância (ADR-0034): só owner
    GUARDRAILS_ADMIN = "guardrails:admin"
    # fila durável dos runs em background (ADR-0037): só owner
    QUEUE_ADMIN = "queue:admin"
    # saúde, checklist e teto de custo da instância (ADR-0053): só owner
    INSTANCE_ADMIN = "instance:admin"
    # trilha de auditoria (ADR-0041): só owner
    AUDIT_READ = "audit:read"
    # destino externo da trilha (ADR-0062): define para onde ela sai, só owner
    AUDIT_ADMIN = "audit:admin"
    # canais de conversa (ADR-0044): a credencial fala pela empresa, só owner
    CHANNELS_ADMIN = "channels:admin"
    # quem atende as conversas passadas pelo agente (ADR-0044): owner e editor
    CONVERSATIONS_HANDLE = "conversations:handle"


def scopes_enforced(request: Request) -> bool:
    """Scope conferido salvo quando o app desliga de propósito (`create_app(enable_auth=False)`).

    O padrão era o contrário: app sem a flag liberava tudo, e uma rota montada em outro app
    ficaria aberta a qualquer token (ARQ-03).
    """
    return bool(getattr(request.app.state, "enforce_scopes", True))


def require_resource_scope(resource: str, action: str) -> Callable[[Request], None]:
    """Escopo global (`evals:run`) ou do recurso do path (`evals:<config_id>:run`).

    O recurso vem do `config_id` da rota. Tokens de integração recebem só o
    escopo por recurso; os papéis do painel, o global.
    """

    def dependency(request: Request) -> None:
        if not scopes_enforced(request):
            return
        user_scopes: list[str] = getattr(request.state, "scopes", None) or []
        admin_scope: str | None = getattr(request.state, "admin_scope", None)
        resource_id = str(request.path_params.get("config_id", "")) or None
        allowed = has_required_scopes(
            user_scopes,
            [f"{resource}:{action}"],
            resource_type=resource,
            resource_id=resource_id,
            admin_scope=admin_scope,
        )
        if not allowed:
            raise HTTPException(status_code=403, detail="Permissão insuficiente")

    return dependency


def can_run(request: Request, kind: str, config_id: str) -> bool:
    """Pode rodar aquele agente, time ou workflow, pelo papel ou pelo token do recurso."""
    if not scopes_enforced(request):
        return True
    return has_required_scopes(
        getattr(request.state, "scopes", None) or [],
        [f"{kind}s:run"],
        resource_type=f"{kind}s",
        resource_id=config_id,
        admin_scope=getattr(request.state, "admin_scope", None),
    )


_RUN_SCOPE = re.compile(r"^(agents|teams|workflows)(:[^:]+)?:run$")


def require_any_run(request: Request) -> None:
    """Exige poder rodar alguma coisa; a rota confere o recurso com `can_run`.

    Serve às rotas em que o config só é conhecido depois de ler o run: a resposta sobre um
    run de outro recurso precisa ser igual à de um run que não existe.
    """
    if sees_everyone(request):
        return
    if not any(_RUN_SCOPE.match(scope) for scope in getattr(request.state, "scopes", None) or []):
        raise HTTPException(status_code=403, detail="Permissão insuficiente")


def sees_everyone(request: Request) -> bool:
    """Owner (admin) ou app sem autenticação: enxerga dados de conversa de todos os usuários."""
    if not scopes_enforced(request):
        return True
    admin = getattr(request.state, "admin_scope", None) or "agent_os:admin"
    return admin in (getattr(request.state, "scopes", None) or [])


def sees_conversation(request: Request, user_id: str | None) -> bool:
    """Owner ou quem teve a conversa: a mesma regra do trace e da sugestão de caso."""
    return sees_everyone(request) or (
        user_id is not None and user_id == getattr(request.state, "user_id", None)
    )


def require_scopes(*required: str) -> Callable[[Request], None]:
    """Dependência que exige os scopes globais dados, conferidos pelo `has_required_scopes`."""

    def dependency(request: Request) -> None:
        # Sem auth (testes e create_app(enable_auth=False)) o app não marca a flag
        if not scopes_enforced(request):
            return
        user_scopes: list[str] = getattr(request.state, "scopes", None) or []
        admin_scope: str | None = getattr(request.state, "admin_scope", None)
        if not has_required_scopes(user_scopes, list(required), admin_scope=admin_scope):
            raise HTTPException(status_code=403, detail="Permissão insuficiente")

    return dependency


# Rotas montadas pelo SDK que ainda não têm regra no mapa padrão.
AGENT_OS_ROUTE_SCOPES: dict[str, list[str]] = {
    "POST /agents/{agent_id}/runs/{run_id}/resume": ["agents:run"],
    "POST /teams/{team_id}/runs/{run_id}/resume": ["teams:run"],
    "POST /workflows/{workflow_id}/runs/{run_id}/resume": ["workflows:run"],
    "POST /agents/{agent_id}/sessions/{session_id}/fork": ["sessions:write"],
    "POST /agents/{agent_id}/sessions/{session_id}/compact": ["sessions:write"],
    "POST /teams/{team_id}/sessions/{session_id}/fork": ["sessions:write"],
    "POST /teams/{team_id}/sessions/{session_id}/compact": ["sessions:write"],
    "GET /queue/jobs": ["agent_os:admin"],
    "GET /queue/jobs/{job_id}": ["agent_os:admin"],
    "POST /queue/jobs/{job_id}/requeue": ["agent_os:admin"],
    "GET /queue/stats": ["agent_os:admin"],
}
