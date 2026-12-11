"""Cenário de tracing executado em processo próprio por tests/test_traces.py.

Liga o tracing (provider global do OpenTelemetry), publica um agente com tool
MCP e um time, roda o time e imprime a árvore de `/api/v1/runs/{id}/trace` em
JSON. Uso: python -m tests.trace_scenario <database_url>
"""

import json
import os
import sys
from typing import Any
from unittest.mock import patch

# CPF de teste com dígitos verificadores e telefone com DDD inexistente.
TEST_CPF = "123.456.789-09"
TEST_PHONE = "5500000000000"
TEST_USER_ID = f"whatsapp:{TEST_PHONE}"


def main(database_url: str) -> None:
    from agno.api.api import Api
    from cryptography.fernet import Fernet

    os.environ.update(
        {
            "DATABASE_URL": database_url,
            "JWT_PRIVATE_KEY": "x",
            "JWT_PUBLIC_KEY": "x",
            "TRACING_ENABLED": "true",
            "OTEL_EXPORT_ENABLED": "false",
            "AGNO_TELEMETRY": "true",
            "MCP_SECRETS_KEY": Fernet.generate_key().decode(),
            "MCP_ALLOWED_HOSTS": "127.0.0.1",
        }
    )
    # Intercepta tanto envios síncronos quanto assíncronos antes da fila de rede.
    with patch.object(Api, "post_in_background", autospec=True) as telemetry:
        payload = run_scenario()
    payload["agno_telemetry_attempts"] = telemetry.call_count
    print("TRACE_JSON=" + json.dumps(payload))


def run_scenario() -> dict[str, Any]:
    from fastapi.testclient import TestClient

    import app.agents.factory as factory
    from app.db import get_db
    from app.main import create_app
    from tests.fake_models import DelegatingModel, tool_args
    from tests.mcp_fake_server import TOKEN, running_server

    model = DelegatingModel(id="claude-haiku-4-5")
    factory.resolve_model = lambda *a, **k: model  # type: ignore[assignment]

    with running_server() as mcp_url:
        app = create_app(auto_provision_dbs=True, enable_auth=False, enable_mcp_server=False)
        with TestClient(app) as client:
            server = client.post(
                "/api/v1/mcp-servers",
                json={
                    "name": "crm",
                    "slug": "crm",
                    "url": mcp_url,
                    "headers": {"Authorization": f"Bearer {TOKEN}"},
                },
            ).json()
            from tests.mcp_fake_server import discover_and_approve

            discover_and_approve(client, f"/api/v1/mcp-servers/{server['id']}")

            def publish(kind: str, name: str, payload: dict[str, object]) -> str:
                body = {"name": name, "description": f"Use para {name}"}
                config_id = client.post("/api/v1/configs", json={**body, "kind": kind}).json()["id"]
                client.put(
                    f"/api/v1/configs/{config_id}/draft", json={**body, "payload": payload}
                ).raise_for_status()
                client.post(f"/api/v1/configs/{config_id}/publish").raise_for_status()
                return str(config_id)

            membro = publish(
                "agent",
                "consulta",
                {
                    "model_id": "claude-haiku-4-5",
                    "mcp_servers": [
                        {
                            "server_id": server["id"],
                            "tools": ["buscar_cliente"],
                            "require_confirmation": [],
                        }
                    ],
                },
            )
            model.member_id = membro
            model.member_tool = "crm_buscar_cliente"
            model.member_tool_args = tool_args(cliente_id="42")
            run_data = {"message": "consulte o cliente", "stream": "false"}
            agent = client.post(f"/agents/{membro}/runs", data=run_data)
            agent.raise_for_status()
            workflow_id = publish(
                "workflow",
                "consulta em etapas",
                {"workflow": {"steps": [{"type": "step", "name": "consulta", "agent_id": membro}]}},
            )
            workflow = client.post(f"/workflows/{workflow_id}/runs", data=run_data)
            workflow.raise_for_status()
            time = publish(
                "team",
                "atendimento",
                {"model_id": "claude-haiku-4-5", "team": {"members": [{"agent_id": membro}]}},
            )
            run = client.post(
                f"/teams/{time}/runs",
                data={
                    "message": f"Entrada de teste: CPF {TEST_CPF}, contato {TEST_USER_ID}.",
                    "user_id": TEST_USER_ID,
                    "stream": "false",
                },
            )
            run.raise_for_status()
            trace = client.get(f"/api/v1/runs/{run.json()['run_id']}/trace")
            trace.raise_for_status()
            payload = trace.json()
            trace_id = payload["trace_id"]
            db = get_db()
            stored = json.dumps([span.to_dict() for span in db.get_spans(trace_id=trace_id)])
            owner = db.get_trace(trace_id=trace_id).user_id
            native = client.get(f"/traces/{trace_id}")
            native.raise_for_status()
            return {
                "body": payload,
                "run_statuses": [
                    agent.json()["status"],
                    run.json()["status"],
                    workflow.json()["status"],
                ],
                "privacy": {
                    "stored": {
                        **privacy_checks(stored),
                        "cpf_mask_in_context": "CPF [CPF removido]" in stored,
                        "phone_mask_in_context": "whatsapp:[telefone removido]" in stored,
                    },
                    "panel_api": privacy_checks(trace.text),
                    "native_api": {
                        **privacy_checks(native.text),
                        "owner_masked": native.json().get("user_id")
                        == "whatsapp:[telefone removido]",
                    },
                    "kept_owner_for_authorization": owner == TEST_USER_ID,
                },
            }


def privacy_checks(raw: str) -> dict[str, bool]:
    return {
        "cpf_hidden": TEST_CPF not in raw,
        "phone_hidden": TEST_PHONE not in raw,
    }


if __name__ == "__main__":
    main(sys.argv[1])
