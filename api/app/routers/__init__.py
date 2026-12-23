from fastapi import APIRouter

from app.routers.alert_thresholds import router as alert_thresholds_router
from app.routers.alerts import router as alerts_router
from app.routers.approvals import router as approvals_router
from app.routers.audit import router as audit_router
from app.routers.audit_destination import router as audit_destination_router
from app.routers.budget import router as budget_router
from app.routers.caller_budgets import router as caller_budgets_router
from app.routers.canary import router as canary_router
from app.routers.channels import router as channels_router
from app.routers.config_lifecycle import router as config_lifecycle_router
from app.routers.configs import router as configs_router
from app.routers.conversations import router as conversations_router
from app.routers.data_subjects import me_router as my_data_router
from app.routers.data_subjects import router as data_subjects_router
from app.routers.evals import comparisons_router as eval_comparisons_router
from app.routers.evals import router as evals_router
from app.routers.evals import runs_router as eval_runs_router
from app.routers.evals import schedule_router as eval_schedule_router
from app.routers.evals import settings_router as eval_settings_router
from app.routers.evals import status_router as eval_status_router
from app.routers.evals import tools_router as eval_tools_router
from app.routers.feedback import router as feedback_router
from app.routers.guardrail_checks import router as guardrail_checks_router
from app.routers.instance import router as instance_router
from app.routers.instance_guardrails import router as instance_guardrails_router
from app.routers.integration_kit import router as integration_kit_router
from app.routers.integration_webhook import router as integration_webhook_router
from app.routers.integrations import router as integrations_router
from app.routers.job_queue import router as job_queue_router
from app.routers.key_rotation import router as key_rotation_router
from app.routers.knowledge_bases import router as knowledge_bases_router
from app.routers.knowledge_connectors import router as knowledge_connectors_router
from app.routers.knowledge_contents import router as knowledge_contents_router
from app.routers.linter import router as linter_router
from app.routers.mcp_servers import router as mcp_servers_router
from app.routers.memories import me_router as my_memories_router
from app.routers.memories import router as memories_router
from app.routers.metrics import router as metrics_router
from app.routers.models import router as models_router
from app.routers.operations import router as operations_router
from app.routers.results import router as results_router
from app.routers.runs import router as runs_router
from app.routers.sessions import router as sessions_router
from app.routers.share_links import router as share_links_router
from app.routers.templates import router as templates_router
from app.routers.traces import router as traces_router
from app.routers.usage import router as usage_router
from app.routers.users import me_router
from app.routers.users import router as users_router

# Rotas /api/v1 montadas dentro do AgentOS (atrás do JWT). main.py e o export
# do OpenAPI usam a mesma lista para os tipos do painel não divergirem.
PROTECTED_ROUTERS: list[APIRouter] = [
    alerts_router,
    alert_thresholds_router,
    approvals_router,
    audit_router,
    audit_destination_router,
    budget_router,
    canary_router,
    channels_router,
    caller_budgets_router,
    config_lifecycle_router,
    configs_router,
    conversations_router,
    data_subjects_router,
    my_data_router,
    feedback_router,
    guardrail_checks_router,
    instance_guardrails_router,
    instance_router,
    job_queue_router,
    evals_router,
    eval_runs_router,
    eval_schedule_router,
    eval_settings_router,
    eval_status_router,
    eval_tools_router,
    eval_comparisons_router,
    integrations_router,
    integration_kit_router,
    integration_webhook_router,
    key_rotation_router,
    knowledge_bases_router,
    knowledge_connectors_router,
    knowledge_contents_router,
    models_router,
    linter_router,
    mcp_servers_router,
    memories_router,
    my_memories_router,
    metrics_router,
    operations_router,
    results_router,
    runs_router,
    sessions_router,
    share_links_router,
    templates_router,
    traces_router,
    usage_router,
    users_router,
    me_router,
]
