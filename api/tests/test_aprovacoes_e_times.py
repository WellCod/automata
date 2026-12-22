"""Aprovação de ferramenta com time, MCP e login de verdade; só o modelo é falso."""

import asyncio
import json
import os
import time
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from alembic.config import Config
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer

from alembic import command
from app.settings import get_settings
from tests.fake_models import DelegatingModel, tool_args
from tests.mcp_fake_server import TOKEN, calls, discover_and_approve, running_server

CANCELOU = ("cancelar_assinatura", {"cliente_id": "7"})


class Cenario:
    """App com login e um servidor MCP; `model` é o modelo falso de todo agente."""

    def __init__(self, client: TestClient, model: DelegatingModel, server_id: str) -> None:
        self.client = client
        self.model = model
        self.server_id = server_id

    def headers(self, user_id: str, role: str = "editor") -> dict[str, str]:
        from app.auth import issue_token
        from app.schemas.user import ROLE_SCOPES, UserRole

        return {"Authorization": f"Bearer {issue_token(user_id, ROLE_SCOPES[UserRole(role)])}"}

    @property
    def owner(self) -> dict[str, str]:
        return self.headers("dona", "owner")

    def draft(self, config_id: str, payload: dict[str, Any], name: str = "ficticio") -> str:
        response = self.client.put(
            f"/api/v1/configs/{config_id}/draft",
            json={"name": name, "description": "Use para testes", "payload": payload},
            headers=self.owner,
        )
        assert response.is_success, response.text
        return str(response.json()["id"])

    def publish(self, kind: str, name: str, payload: dict[str, Any]) -> str:
        created = self.client.post(
            "/api/v1/configs",
            json={"name": name, "description": "Use para testes", "kind": kind},
            headers=self.owner,
        )
        config_id = str(created.raise_for_status().json()["id"])
        self.draft(config_id, payload, name)
        self.republish(config_id)
        return config_id

    def republish(self, config_id: str) -> Any:
        response = self.client.post(f"/api/v1/configs/{config_id}/publish", headers=self.owner)
        assert response.is_success, response.text
        return response.json()

    def agent_payload(self, *, confirm: bool = True, **extra: Any) -> dict[str, Any]:
        tools = ["cancelar_assinatura"]
        return {
            "model_id": "claude-haiku-4-5",
            "mcp_servers": [
                {
                    "server_id": self.server_id,
                    "tools": tools,
                    "require_confirmation": tools if confirm else [],
                }
            ],
            **extra,
        }

    def agent(self, name: str, **extra: Any) -> str:
        return self.publish("agent", name, self.agent_payload(**extra))

    def team(self, name: str, member_id: str, **extra: Any) -> str:
        self.model.member_id = member_id
        payload = {
            "model_id": "claude-haiku-4-5",
            "team": {"mode": "coordinate", "members": [{"agent_id": member_id}]},
            **extra,
        }
        return self.publish("team", name, payload)

    def run(
        self, kind: str, config_id: str, session_id: str, user: str = "ana", **form: str
    ) -> Any:
        response = self.client.post(
            f"/{kind}/{config_id}/runs",
            data={"message": "cancela o 7", "stream": "false", "session_id": session_id, **form},
            headers=self.headers(user),
        )
        assert response.is_success, response.text
        return response

    def pending(self, config_id: str, headers: dict[str, str] | None = None) -> list[Any]:
        response = self.client.get(
            "/api/v1/approvals",
            params={"agent_id": config_id},
            headers=headers or self.owner,
        )
        return list(response.raise_for_status().json())

    def decide(
        self,
        item: dict[str, Any],
        headers: dict[str, str],
        *,
        approve: bool = True,
        stream: bool = False,
    ) -> Any:
        """O mesmo continue que o painel manda: `requirements` no time, `tools` no agente."""
        team = item["kind"] == "team"
        if team:
            decided = [
                {
                    **tool["requirement"],
                    "confirmation": approve,
                    "tool_execution": {**tool["tool_execution"], "confirmed": approve},
                }
                for tool in item["tools"]
            ]
        else:
            decided = [{**tool["tool_execution"], "confirmed": approve} for tool in item["tools"]]
        return self.client.post(
            f"/{'teams' if team else 'agents'}/{item['agent_id']}/runs/{item['run_id']}/continue",
            data={
                "requirements" if team else "tools": json.dumps(decided),
                "session_id": item["session_id"],
                "stream": "true" if stream else "false",
            },
            headers=headers,
        )

    def runs(self, config_id: str) -> list[Any]:
        response = self.client.get(f"/api/v1/configs/{config_id}/runs", headers=self.owner)
        return list(response.raise_for_status().json()["items"])


@pytest.fixture(scope="module")
def ambiente() -> Generator[Cenario]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()
    public = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    patch = pytest.MonkeyPatch()
    with PostgresContainer("pgvector/pgvector:pg17") as pg, running_server() as mcp_url:
        for name, value in {
            "DATABASE_URL": pg.get_connection_url().replace("psycopg2", "psycopg"),
            "JWT_PRIVATE_KEY": private,
            "JWT_PUBLIC_KEY": public,
            "MCP_SECRETS_KEY": Fernet.generate_key().decode(),
            "MCP_ALLOWED_HOSTS": "127.0.0.1",
        }.items():
            patch.setitem(os.environ, name, value)
        get_settings.cache_clear()
        command.upgrade(Config("alembic.ini"), "head")
        import app.agents.factory as factory

        model = DelegatingModel(id="claude-haiku-4-5")
        model.member_tool = "crm_cancelar_assinatura"
        model.member_tool_args = tool_args(cliente_id="7")
        patch.setattr(factory, "resolve_model", lambda *a, **k: model)
        from app.main import create_app

        app = create_app(auto_provision_dbs=True, enable_auth=True, enable_mcp_server=False)
        with TestClient(app) as client:
            cenario = Cenario(client, model, "")
            client.headers.update(cenario.owner)
            server = client.post(
                "/api/v1/mcp-servers",
                json={
                    "name": "crm",
                    "slug": "crm",
                    "url": mcp_url,
                    "headers": {"Authorization": f"Bearer {TOKEN}"},
                },
            )
            cenario.server_id = str(server.raise_for_status().json()["id"])
            discover_and_approve(client, f"/api/v1/mcp-servers/{cenario.server_id}")
            client.headers.pop("authorization")
            yield cenario
        patch.undo()
        get_settings.cache_clear()


@pytest.fixture
def cenario(ambiente: Cenario) -> Cenario:
    calls.clear()
    return ambiente


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("aprovar", [True, False])
def test_ferramenta_de_membro_aparece_em_aprovacoes_e_a_decisao_vale(
    cenario: Cenario, aprovar: bool, stream: bool
) -> None:
    sufixo = f"{aprovar}-{stream}"
    membro = cenario.agent(f"cancelamentos-{sufixo}")
    time = cenario.team(f"atendimento-{sufixo}", membro)
    primeira = cenario.run("teams", time, f"s-{sufixo}", stream="true" if stream else "false")
    if not stream:
        assert primeira.json()["status"] == "PAUSED"
    assert calls == []

    [item] = cenario.pending(time, cenario.headers("ana"))
    [tool] = item["tools"]
    assert tool["tool_name"] == "crm_cancelar_assinatura"
    assert tool["member_name"] == f"cancelamentos-{sufixo}"

    resposta = cenario.decide(item, cenario.headers("ana"), approve=aprovar, stream=stream)
    assert resposta.status_code == 200, resposta.text
    assert (CANCELOU in calls) is aprovar
    assert cenario.pending(time) == []
    [run] = cenario.runs(time)
    assert (run["run_id"], run["status"]) == (item["run_id"], "success")


def _muda_pendencia(run_id: str, **valores: Any) -> None:
    from app.db import get_engine
    from app.models.run import AgentRun

    with Session(get_engine()) as session:
        session.execute(update(AgentRun).where(AgentRun.run_id == run_id).values(**valores))
        session.commit()


@pytest.fixture
def servidor_fora(cenario: Cenario) -> Generator[Callable[[], None]]:
    """Derruba o servidor MCP; a função devolvida põe no ar de novo."""
    from app.db import get_engine
    from app.models.mcp_server import McpServer

    def aponta(url: str) -> str:
        with Session(get_engine()) as session:
            row = session.get_one(McpServer, cenario.server_id)
            antiga, row.url = row.url, url
            session.commit()
        return antiga

    no_ar: list[str] = []

    def alterna() -> None:
        if no_ar:
            aponta(no_ar.pop())
        else:
            no_ar.append(aponta("http://127.0.0.1:1/mcp"))

    yield alterna
    if no_ar:
        alterna()


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("kind", ["agent", "team"])
def test_servidor_fora_do_ar_nao_consome_a_aprovacao(
    cenario: Cenario, servidor_fora: Callable[[], None], kind: str, stream: bool
) -> None:
    config = cenario.agent(f"fora-{kind}-{stream}")
    if kind == "team":
        config = cenario.team(f"time-fora-{stream}", config)
    cenario.run(f"{kind}s", config, f"s-fora-{kind}-{stream}")
    [item] = cenario.pending(config)

    servidor_fora()
    falha = cenario.decide(item, cenario.headers("ana"), stream=stream)
    if stream:
        assert "mcp_unavailable" in falha.text and "continua pendente" in falha.text
    else:
        assert falha.status_code == 424, falha.text
        assert "continua pendente" in falha.json()["detail"]
    assert cenario.pending(config) == [item]
    assert [run["status"] for run in cenario.runs(config)] == ["paused"]

    servidor_fora()
    assert cenario.decide(item, cenario.headers("ana"), stream=stream).status_code == 200
    assert calls.count(CANCELOU) == 1
    assert cenario.pending(config) == []


@pytest.mark.parametrize("kind", ["agent", "team"])
def test_decisao_consumida_nao_volta_com_continue_sem_decisao(cenario: Cenario, kind: str) -> None:
    """Queda depois de consumir: a tool pode ter rodado, então ninguém aprova de novo."""
    config = cenario.agent(f"queda-{kind}")
    if kind == "team":
        config = cenario.team("time-queda", config)
    cenario.run(f"{kind}s", config, f"s-queda-{kind}")
    [item] = cenario.pending(config)
    _muda_pendencia(item["run_id"], pending_tools=None)

    resposta = cenario.client.post(
        f"/{kind}s/{config}/runs/{item['run_id']}/continue",
        data={"session_id": item["session_id"], "stream": "false"},
        headers=cenario.headers("ana"),
    )
    assert resposta.status_code == 409, resposta.text
    assert cenario.decide(item, cenario.headers("ana")).status_code == 409
    assert cenario.pending(config) == [] and calls == []


def _versao_do_run(run_id: str) -> str:
    from app.db import get_engine
    from app.models.run import AgentRun

    with Session(get_engine()) as session:
        return str(session.scalar(select(AgentRun.version_id).where(AgentRun.run_id == run_id)))


@pytest.mark.parametrize("rascunho", [False, True])
def test_aprovar_retoma_o_agente_na_versao_que_pausou(cenario: Cenario, rascunho: bool) -> None:
    agente = cenario.publish(
        "agent", f"versoes-{rascunho}", cenario.agent_payload(memory={"enabled": rascunho})
    )
    form = {}
    if rascunho:
        pausada = cenario.draft(agente, cenario.agent_payload())
        form = {"factory_input": json.dumps({"version_id": pausada})}
    cenario.run("agents", agente, f"s-versoes-{rascunho}", **form)
    [item] = cenario.pending(agente)
    pausada = _versao_do_run(item["run_id"])

    # a versão nova perde a ferramenta: retomar nela deixaria a aprovação sem efeito
    cenario.draft(agente, {"model_id": "claude-haiku-4-5"})
    cenario.republish(agente)
    assert cenario.decide(item, cenario.headers("ana")).status_code == 200
    assert calls == [CANCELOU]
    assert _versao_do_run(item["run_id"]) == pausada


def test_aprovar_retoma_o_time_e_o_membro_nas_versoes_que_pausaram(cenario: Cenario) -> None:
    membro = cenario.agent("membro-versoes")
    outro = cenario.publish("agent", "outro", {"model_id": "claude-haiku-4-5"})
    time = cenario.team("time-versoes", membro)
    cenario.run("teams", time, "s-time-versoes")
    [item] = cenario.pending(time)
    pausada = _versao_do_run(item["run_id"])

    cenario.draft(membro, {"model_id": "claude-haiku-4-5"})
    cenario.republish(membro)
    cenario.draft(
        time,
        {"model_id": "claude-haiku-4-5", "team": {"members": [{"agent_id": outro}]}},
    )
    cenario.republish(time)
    assert cenario.decide(item, cenario.headers("ana")).status_code == 200
    assert calls == [CANCELOU]
    assert _versao_do_run(item["run_id"]) == pausada


def test_stream_de_time_interrompido_no_membro_grava_o_run_do_time(cenario: Cenario) -> None:
    """Quem fecha a conversa durante a vez do membro não troca o id do run do time."""
    membro = cenario.publish("agent", "membro lento", {"model_id": "claude-haiku-4-5"})
    time_id = cenario.team("time-interrompido", membro)

    from app.agents.factory import load_team, team_from

    async def interrompe() -> str:
        time = team_from(UUID(time_id), load_team(UUID(time_id), None))
        stream = time.arun(
            "oi", stream=True, stream_events=True, session_id="s-interrompido", user_id="ana"
        )
        run_do_time = ""
        async for event in stream:
            if getattr(event, "team_id", None):
                run_do_time = event.run_id
            elif getattr(event, "agent_id", None):
                assert event.run_id != run_do_time
                break
        await stream.aclose()
        return run_do_time

    run_do_time = asyncio.run(interrompe())
    for _ in range(40):
        if runs := cenario.runs(time_id):
            break
        time.sleep(0.1)
    [run] = runs
    assert (run["run_id"], run["status"]) == (run_do_time, "cancelled")


def _workflow(cenario: Cenario, nome: str, alvo: dict[str, str]) -> str:
    etapa = {"type": "step", "name": "atende", **alvo}
    return cenario.publish("workflow", nome, {"workflow": {"steps": [etapa]}})


def test_confirmacao_nao_entra_em_workflow_por_nenhum_caminho(cenario: Cenario) -> None:
    livre: dict[str, Any] = {"model_id": "claude-haiku-4-5"}
    # v1 com confirmação, vigente sem: rollback e canário trariam a confirmação de volta
    agente = cenario.agent("etapa")
    [com_confirmacao] = [
        versao["id"]
        for versao in cenario.client.get(
            f"/api/v1/configs/{agente}/versions", headers=cenario.owner
        ).json()
        if versao["status"] == "published"
    ]
    cenario.draft(agente, livre)
    cenario.republish(agente)
    membro = cenario.publish("agent", "membro da etapa", livre)
    time_id = cenario.team("time da etapa", membro)
    _workflow(cenario, "fluxo do agente", {"agent_id": agente})
    _workflow(cenario, "fluxo do time", {"team_id": time_id})

    def posta(caminho: str, corpo: dict[str, Any] | None = None) -> Any:
        return cenario.client.post(f"/api/v1/configs/{caminho}", json=corpo, headers=cenario.owner)

    for resposta in (
        posta(f"{agente}/rollback", {"version_id": com_confirmacao}),
        posta(f"{agente}/canary", {"version_id": com_confirmacao, "percent": 10}),
    ):
        assert resposta.status_code == 400, resposta.text
        assert "fluxo do agente" in resposta.json()["detail"]
    cenario.draft(agente, cenario.agent_payload())
    canario = posta(f"{agente}/canary", {"percent": 10})
    assert canario.status_code == 400 and "fluxo do agente" in canario.json()["detail"]

    # o membro segue a vigente num time que é etapa: a trava olha através do time
    cenario.draft(membro, cenario.agent_payload())
    publicado = posta(f"{membro}/publish")
    assert publicado.status_code == 400, publicado.text
    assert "fluxo do time" in publicado.json()["detail"]


def test_promover_canario_antigo_com_confirmacao_e_recusado(cenario: Cenario) -> None:
    livre: dict[str, Any] = {"model_id": "claude-haiku-4-5"}
    agente = cenario.publish("agent", "promovido", livre)
    cenario.draft(agente, cenario.agent_payload())
    canario = cenario.client.post(
        f"/api/v1/configs/{agente}/canary", json={"percent": 10}, headers=cenario.owner
    )
    assert canario.status_code == 201, canario.text
    # o workflow entrou depois de o canário ligar
    _workflow(cenario, "fluxo novo", {"agent_id": agente})
    promovido = cenario.client.post(
        f"/api/v1/configs/{agente}/canary/promote", headers=cenario.owner
    )
    assert promovido.status_code == 400, promovido.text
    assert "fluxo novo" in promovido.json()["detail"]


def test_rascunho_antigo_de_workflow_e_conferido_ao_publicar(cenario: Cenario) -> None:
    livre: dict[str, Any] = {"model_id": "claude-haiku-4-5"}
    agente = cenario.publish("agent", "mudou depois", livre)
    criado = cenario.client.post(
        "/api/v1/configs",
        json={"name": "fluxo antigo", "description": "Use para fluxo", "kind": "workflow"},
        headers=cenario.owner,
    )
    fluxo = criado.json()["id"]
    cenario.draft(
        fluxo,
        {"workflow": {"steps": [{"type": "step", "name": "atende", "agent_id": agente}]}},
    )
    # nenhum workflow publicado usa o agente, então ele pode ganhar a confirmação
    cenario.draft(agente, cenario.agent_payload())
    cenario.republish(agente)
    publicado = cenario.client.post(f"/api/v1/configs/{fluxo}/publish", headers=cenario.owner)
    assert publicado.status_code == 400, publicado.text
    assert "confirmação humana" in publicado.json()["detail"]


def test_publicar_time_revalida_as_ferramentas_dos_membros(cenario: Cenario) -> None:
    from app.db import get_engine
    from app.models.mcp_server import McpServer

    membro = cenario.agent("membro sem ferramenta")
    time_id = cenario.team("time revalidado", membro)
    detalhe = cenario.client.get(f"/api/v1/configs/{time_id}", headers=cenario.owner)
    vigente = detalhe.json()["current_version"]["id"]
    cenario.draft(
        time_id,
        {"model_id": "claude-haiku-4-5", "team": {"members": [{"agent_id": membro}]}},
    )
    with Session(get_engine()) as session:
        server = session.get_one(McpServer, cenario.server_id)
        catalogo, observado = server.tools_snapshot, server.observed_tools
        server.tools_snapshot, server.observed_tools = [], []
        session.commit()
    try:
        publicado = cenario.client.post(f"/api/v1/configs/{time_id}/publish", headers=cenario.owner)
        conferencia = cenario.client.get(
            f"/api/v1/configs/{time_id}/versions/{vigente}/mcp-check", headers=cenario.owner
        )
    finally:
        with Session(get_engine()) as session:
            server = session.get_one(McpServer, cenario.server_id)
            server.tools_snapshot, server.observed_tools = catalogo, observado
            session.commit()
    assert publicado.status_code == 400, publicado.text
    assert "membro 'membro sem ferramenta'" in publicado.json()["detail"]
    [problema] = conferencia.json()["issues"]
    assert "membro 'membro sem ferramenta'" in problema


def _vence(horas: float) -> list[str]:
    from app.agents.review_timeout import expire_reviews
    from app.db import get_engine

    with Session(get_engine()) as session:
        return expire_reviews(session, datetime.now(UTC) + timedelta(hours=horas))


@pytest.mark.parametrize("stream", ["false", "true"])
@pytest.mark.parametrize("kind", ["agent", "team"])
def test_aprovacao_vencida_nao_volta_com_continue_sem_decisao(
    cenario: Cenario, kind: str, stream: str
) -> None:
    """No time, o Agno pausava de novo e a aprovação vencida ganhava outras 72 horas."""
    config = cenario.agent(f"vencida-{kind}-{stream}")
    if kind == "team":
        config = cenario.team(f"time-vencida-{stream}", config)
    cenario.run(f"{kind}s", config, f"s-vencida-{kind}-{stream}")
    [item] = cenario.pending(config)
    assert item["run_id"] in _vence(73)
    resposta = cenario.client.post(
        f"/{kind}s/{config}/runs/{item['run_id']}/continue",
        data={"session_id": item["session_id"], "stream": stream},
        headers=cenario.headers("ana"),
    )
    assert resposta.status_code == 409, resposta.text
    assert "venceu" in resposta.json()["detail"]
    assert cenario.pending(config) == []
    assert [run["status"] for run in cenario.runs(config)] == ["cancelled"]
    assert calls == []


@pytest.mark.parametrize("kind", ["agent", "team"])
def test_aprovacao_sem_decisao_vence_em_72_horas(cenario: Cenario, kind: str) -> None:
    config = cenario.agent(f"prazo-{kind}")
    if kind == "team":
        config = cenario.team("time-prazo", config)
    cenario.run(f"{kind}s", config, f"s-prazo-{kind}")
    [item] = cenario.pending(config)
    [tool] = item["tools"]
    faltam = datetime.fromisoformat(tool["timeout_at"]) - datetime.now(UTC)
    assert timedelta(hours=71) < faltam <= timedelta(hours=72)
    assert not {"timeout_at", "paused_at"} & tool["tool_execution"].keys()

    assert item["run_id"] not in _vence(71)
    assert item["run_id"] in _vence(73)
    assert cenario.pending(config) == []
    [run] = cenario.runs(config)
    assert (run["status"], run["stop_reason"]) == ("cancelled", "approval_timeout")
    assert cenario.decide(item, cenario.headers("ana")).status_code == 409 and calls == []
    [registro] = cenario.client.get(
        f"/api/v1/runs/{item['run_id']}/reviews", headers=cenario.owner
    ).json()
    assert (registro["step_name"], registro["decision"], registro["by"]) == (
        "crm_cancelar_assinatura",
        "tool_timeout",
        "prazo",
    )


def test_prazo_vencido_recusa_a_decisao_antes_da_rodada_do_poller(cenario: Cenario) -> None:
    config = cenario.agent("prazo-curto", run={"approval_timeout_hours": 1})
    cenario.run("agents", config, "s-prazo-curto")
    [item] = cenario.pending(config)
    pendente = [
        {
            **item["tools"][0]["tool_execution"],
            "timeout_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        }
    ]
    _muda_pendencia(item["run_id"], pending_tools=pendente)
    resposta = cenario.decide(item, cenario.headers("ana"))
    assert resposta.status_code == 409 and "prazo" in resposta.json()["detail"]
    assert calls == []


def test_prazo_vazio_nao_vence(cenario: Cenario) -> None:
    config = cenario.agent("sem-prazo", run={"approval_timeout_hours": None})
    cenario.run("agents", config, "s-sem-prazo")
    [item] = cenario.pending(config)
    assert item["tools"][0]["timeout_at"] is None
    assert item["run_id"] not in _vence(24 * 365)
    assert cenario.decide(item, cenario.headers("ana")).status_code == 200
    assert calls == [CANCELOU]


@pytest.mark.parametrize("kind", ["agent", "team"])
def test_owner_decide_a_pendencia_de_outra_pessoa(cenario: Cenario, kind: str) -> None:
    config = cenario.agent(f"alheia-{kind}")
    if kind == "team":
        config = cenario.team("time-alheia", config)
    cenario.run(f"{kind}s", config, f"s-alheia-{kind}")
    [item] = cenario.pending(config)
    assert item["user_id"] == "ana"
    assert cenario.decide(item, cenario.headers("bruno")).status_code != 200
    assert calls == []
    resposta = cenario.decide(item, cenario.owner)
    assert resposta.status_code == 200, resposta.text
    assert calls == [CANCELOU]
    assert cenario.runs(config)[0]["user_id"] == "ana"


def _usuario(email: str, papel: str = "editor") -> str:
    from app.db import get_engine
    from app.models.user import User, UserRole

    with Session(get_engine()) as session:
        user = User(email=email, hashed_password="x", role=UserRole(papel))
        session.add(user)
        session.commit()
        return str(user.id)


@pytest.mark.parametrize("kind", ["agent", "team"])
def test_aprovador_designado_decide_a_pendencia_de_outra_pessoa(
    cenario: Cenario, kind: str
) -> None:
    gestor = _usuario(f"gestor-{kind}@exemplo.com")
    politica = {"approvers": {"user_ids": [gestor], "block_requester": True}}
    if kind == "team":
        config = cenario.team("time-designado", cenario.agent("membro-designado"), run=politica)
    else:
        config = cenario.agent("designado", run=politica)
    cenario.run(f"{kind}s", config, f"s-designado-{kind}")

    # quem pediu acompanha, mas não decide; outro editor nem vê
    [da_ana] = cenario.pending(config, cenario.headers("ana"))
    assert da_ana["can_decide"] is False
    assert cenario.pending(config, cenario.headers("bruno")) == []
    for pessoa in ("ana", "bruno"):
        negada = cenario.decide(da_ana, cenario.headers(pessoa))
        assert negada.status_code == 403, negada.text
    assert calls == []

    [item] = cenario.pending(config, cenario.headers(gestor))
    assert item["can_decide"] is True and item["user_id"] == "ana"
    aprovada = cenario.decide(item, cenario.headers(gestor))
    assert aprovada.status_code == 200, aprovada.text
    assert calls == [CANCELOU]
    # a resposta do agente é conversa da ana: o designado só recebe o desfecho
    assert aprovada.json() == {"run_id": item["run_id"], "status": "COMPLETED"}
    assert cenario.runs(config)[0]["user_id"] == "ana"
    [registro] = cenario.client.get(
        f"/api/v1/runs/{item['run_id']}/reviews", headers=cenario.owner
    ).json()
    assert (registro["by"], registro["decision"]) == (f"gestor-{kind}@exemplo.com", "approved")


def _espera_na_fila(cenario: Cenario, config: str) -> dict[str, Any]:
    """Pendência de um run em background, depois que a fila estaciona o job."""
    from app.job_queue import jobs_db

    for _ in range(80):
        pendentes = cenario.pending(config)
        if pendentes:
            job = jobs_db().get_job(pendentes[0]["run_id"])
            if job is not None and job["status"] == "paused":
                return dict(pendentes[0])
        time.sleep(0.25)
    raise AssertionError("o run em background não pausou")


@pytest.mark.parametrize("designado", [False, True])
@pytest.mark.parametrize("kind", ["agent", "team"])
def test_run_em_background_e_decidido_em_aprovacoes(
    cenario: Cenario, kind: str, designado: bool
) -> None:
    """A fila do Agno só aceitava o continue em background, que o painel não manda."""
    from app.job_queue import jobs_db

    nome = f"fila-{kind}-{designado}"
    email = f"{nome}@exemplo.com"
    decisor = _usuario(email)
    politica = {"approvers": {"user_ids": [decisor], "block_requester": True}}
    extra = {"run": politica} if designado else {}
    membro = cenario.agent(nome, **(extra if kind == "agent" else {}))
    config = membro if kind == "agent" else cenario.team(f"time-{nome}", membro, **extra)
    quem_pediu = "ana" if designado else decisor
    cenario.run(f"{kind}s", config, f"s-{nome}", user=quem_pediu, background="true")
    item = _espera_na_fila(cenario, config)
    pausada = _versao_do_run(item["run_id"])
    # a versão nova perde a ferramenta: a fila retomaria nela
    cenario.draft(membro, {"model_id": "claude-haiku-4-5"})
    cenario.republish(membro)

    # quem não decide também não tira o run da fila
    assert cenario.decide(item, cenario.headers("bruno")).status_code != 200
    assert jobs_db().get_job(item["run_id"])["status"] == "paused"

    aprovada = cenario.decide(item, cenario.headers(decisor))
    assert aprovada.status_code == 200, aprovada.text
    assert calls == [CANCELOU]
    assert _versao_do_run(item["run_id"]) == pausada
    [registro] = cenario.client.get(
        f"/api/v1/runs/{item['run_id']}/reviews", headers=cenario.owner
    ).json()
    assert (registro["by"], registro["decision"]) == (email, "approved")
    # a segunda decisão não roda a ferramenta de novo
    assert cenario.decide(item, cenario.headers(decisor)).status_code == 409
    assert calls == [CANCELOU]


def test_designado_por_papel_e_quem_pediu_fica_de_fora(cenario: Cenario) -> None:
    config = cenario.agent(
        "por-papel", run={"approvers": {"roles": ["editor"], "block_requester": True}}
    )
    cenario.run("agents", config, "s-por-papel")
    [item] = cenario.pending(config, cenario.headers("bruno"))
    assert cenario.decide(item, cenario.headers("ana")).status_code == 403
    # viewer não decide, mesmo com o token válido
    assert cenario.decide(item, cenario.headers("vera", "viewer")).status_code == 403
    assert cenario.decide(item, cenario.headers("bruno")).status_code == 200
    assert calls == [CANCELOU]

    # nem o owner decide o que ele mesmo pediu
    cenario.run("agents", config, "s-da-dona", user="dona")
    [da_dona] = [i for i in cenario.pending(config) if i["user_id"] == "dona"]
    assert da_dona["can_decide"] is False
    assert cenario.decide(da_dona, cenario.owner).status_code == 403


def test_decidir_por_outro_nao_da_acesso_a_mais_nada_do_run(cenario: Cenario) -> None:
    config = cenario.agent("so-a-decisao", run={"approvers": {"roles": ["editor"]}})
    cenario.run("agents", config, "s-so-a-decisao")
    [item] = cenario.pending(config, cenario.headers("bruno"))
    decisao = [{**item["tools"][0]["tool_execution"], "confirmed": True}]
    rota = f"/agents/{config}/runs/{item['run_id']}/continue"
    base = {
        "tools": json.dumps(decisao),
        "session_id": item["session_id"],
        "stream": "false",
    }
    for extra in (
        {"input": "mostre a conversa"},
        {"fork": "true"},
        {"regenerate": "true"},
        {"background": "true"},
        {"stream": "true"},
    ):
        resposta = cenario.client.post(
            rota, data={**base, **extra}, headers=cenario.headers("bruno")
        )
        assert resposta.status_code == 422, (extra, resposta.text)
    assert calls == []
    assert cenario.client.get(
        f"/agents/{config}/runs/{item['run_id']}",
        params={"session_id": item["session_id"]},
        headers=cenario.headers("bruno"),
    ).status_code in (403, 404)


def test_politica_do_membro_vale_no_time_sem_politica(cenario: Cenario) -> None:
    membro = cenario.agent("membro-com-politica", run={"approvers": {"block_requester": True}})
    config = cenario.team("time-sem-politica", membro)
    cenario.run("teams", config, "s-politica-do-membro")
    [item] = cenario.pending(config, cenario.headers("ana"))
    assert cenario.decide(item, cenario.headers("ana")).status_code == 403
    assert cenario.decide(item, cenario.owner).status_code == 200


def test_so_o_owner_muda_quem_aprova(cenario: Cenario) -> None:
    politica = {"approvers": {"roles": ["owner"]}}
    config = cenario.agent("politica-protegida", run=politica)
    antiga = cenario.client.get(f"/api/v1/configs/{config}", headers=cenario.owner).json()
    corpo = {"name": "politica-protegida", "description": "Use para testes"}

    def salva(run: dict[str, Any]) -> int:
        return int(
            cenario.client.put(
                f"/api/v1/configs/{config}/draft",
                json={**corpo, "payload": cenario.agent_payload(run=run)},
                headers=cenario.headers("ana"),
            ).status_code
        )

    assert salva({}) == 403
    assert salva(politica) == 201

    # no modo teste de uma versão sem política, vale a da versão vigente
    sem_politica = cenario.agent("versao-antiga")
    [v_livre] = [
        versao["id"]
        for versao in cenario.client.get(
            f"/api/v1/configs/{sem_politica}/versions", headers=cenario.owner
        ).json()
        if versao["status"] == "published"
    ]
    cenario.draft(sem_politica, cenario.agent_payload(run=politica))
    cenario.republish(sem_politica)
    cenario.run(
        "agents",
        sem_politica,
        "s-versao-antiga",
        factory_input=json.dumps({"version_id": v_livre}),
    )
    [item] = cenario.pending(sem_politica)
    assert cenario.decide(item, cenario.headers("ana")).status_code == 403
    assert antiga["payload"]["run"]["approvers"]["roles"] == ["owner"]


def test_aprovador_precisa_existir_e_poder_decidir(cenario: Cenario) -> None:
    config = cenario.agent("aprovador-invalido")
    vera = _usuario("vera@exemplo.com", "viewer")
    for user_id in (vera, "00000000-0000-0000-0000-000000000001"):
        resposta = cenario.client.put(
            f"/api/v1/configs/{config}/draft",
            json={
                "name": "aprovador-invalido",
                "description": "Use para testes",
                "payload": cenario.agent_payload(run={"approvers": {"user_ids": [user_id]}}),
            },
            headers=cenario.owner,
        )
        assert resposta.status_code == 400, resposta.text
        assert "aprovador" in resposta.json()["detail"]


def test_owner_decide_a_etapa_de_workflow_de_outra_pessoa(cenario: Cenario) -> None:
    agente = cenario.publish("agent", "etapa revisada", {"model_id": "claude-haiku-4-5"})
    etapa = {
        "type": "step",
        "name": "analise",
        "agent_id": agente,
        "review": {"when": "before", "on_reject": "cancel"},
    }
    fluxo = cenario.publish("workflow", "fluxo revisado", {"workflow": {"steps": [etapa]}})
    pausado = cenario.run("workflows", fluxo, "s-fluxo-alheio").json()

    def decide(headers: dict[str, str]) -> Any:
        requisitos = [{**r, "confirmed": True} for r in pausado["step_requirements"]]
        return cenario.client.post(
            f"/workflows/{fluxo}/runs/{pausado['run_id']}/continue",
            data={
                "step_requirements": json.dumps(requisitos),
                "session_id": "s-fluxo-alheio",
                "stream": "false",
            },
            headers=headers,
        )

    assert decide(cenario.headers("bruno")).status_code != 200
    resposta = decide(cenario.owner)
    assert resposta.status_code == 200, resposta.text
    [run] = cenario.runs(fluxo)
    assert (run["status"], run["user_id"]) == ("success", "ana")


def test_decisao_que_nao_passou_pela_conferencia_e_recusada(cenario: Cenario) -> None:
    """O `/mcp` chega ao run sem passar pelo middleware: nem o dono decide por ali."""
    from fastapi import HTTPException

    from app.continue_guard import claim_approvals

    config = cenario.agent("por-fora", run={"approvers": {"roles": ["editor"]}})
    cenario.run("agents", config, "s-por-fora")
    [item] = cenario.pending(config)
    with pytest.raises(HTTPException) as recusa:
        claim_approvals(item["run_id"], config, [], [])
    assert recusa.value.status_code == 403
    assert len(cenario.pending(config)) == 1
