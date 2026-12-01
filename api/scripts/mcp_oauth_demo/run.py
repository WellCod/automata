"""Sobe a demo MCP com PostgreSQL descartável, sem ler configurações da instância."""

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

HERE = Path(__file__).resolve().parent
API = HERE.parents[1]
API_URL = "http://127.0.0.1:8015"
ISSUER_URL = "http://127.0.0.1:9015"
CLIENT_ID = "automata-mcp-local"
AGENTS_FILE = "agents.json"

_SYSTEM_ENV = {
    "APPDATA",
    "COMSPEC",
    "HOME",
    "LANG",
    "LOCALAPPDATA",
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "TMPDIR",
    "USERPROFILE",
    "WINDIR",
}


def wait_for(url: str, process: subprocess.Popen[str] | None = None) -> None:
    client = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"Serviço local encerrou ao iniciar: {url}")
        try:
            with client.open(url, timeout=1):
                return
        except URLError, TimeoutError:
            time.sleep(0.3)
    raise RuntimeError(f"Serviço local não respondeu: {url}")


def seed() -> None:
    from alembic.config import Config
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from alembic import command
    from app.db import get_engine
    from app.models.config import AgentConfig
    from app.seed import seed_demo

    command.upgrade(Config(str(API / "alembic.ini")), "head")
    with Session(get_engine()) as session:
        seed_demo(session)
        agents = [
            {"id": str(agent.id), "name": agent.name}
            for agent in session.scalars(
                select(AgentConfig)
                .where(AgentConfig.kind == "agent", AgentConfig.current_version_id.is_not(None))
                .order_by(AgentConfig.name)
            )
        ]
    Path(AGENTS_FILE).write_text(json.dumps(agents, ensure_ascii=False), encoding="utf-8")


def stop_child(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=6)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def child_env(port: int, password: str) -> dict[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return {
        **{name: value for name, value in os.environ.items() if name.upper() in _SYSTEM_ENV},
        "PYTHONPATH": os.pathsep.join((str(API), str(HERE))),
        "PYTHONIOENCODING": "utf-8",
        "DATABASE_URL": f"postgresql+psycopg://postgres:{password}@127.0.0.1:{port}/postgres",
        "JWT_PRIVATE_KEY": key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode(),
        "JWT_PUBLIC_KEY": key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode(),
        "APP_ENV": "development",
        "APP_NAME": "Automata MCP local",
        "DEMO_REPLAY": "true",
        "TRACING_ENABLED": "false",
        "OTEL_EXPORT_ENABLED": "false",
        "EVAL_SCHEDULER_ENABLED": "false",
        "BACKGROUND_QUEUE_DURABLE": "false",
        "MCP_OAUTH_BASE_URL": API_URL,
        "MCP_OAUTH_ISSUER": ISSUER_URL,
        "MCP_OAUTH_JWKS_URL": f"{ISSUER_URL}/jwks",
        "SEED_OWNER_EMAIL": "owner-mcp@example.com",
        "SEED_OWNER_PASSWORD": secrets.token_urlsafe(24),
    }


def run(*, smoke: bool) -> None:
    import psycopg

    password = secrets.token_urlsafe(24)
    container_name = f"automata-mcp-demo-{secrets.token_hex(6)}"
    with TemporaryDirectory(prefix="automata-mcp-") as directory, ExitStack() as cleanup:
        subprocess.run(
            [
                "docker",
                "run",
                "--detach",
                "--rm",
                "--name",
                container_name,
                "--publish",
                "127.0.0.1::5432",
                "--env",
                "POSTGRES_PASSWORD",
                "pgvector/pgvector:pg17",
            ],
            env={**os.environ, "POSTGRES_PASSWORD": password},
            stdout=subprocess.DEVNULL,
            check=True,
        )
        cleanup.callback(
            subprocess.run,
            ["docker", "stop", container_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        address = subprocess.check_output(["docker", "port", container_name, "5432/tcp"], text=True)
        port = int(address.strip().rsplit(":", 1)[1])
        env = child_env(port, password)
        deadline = time.monotonic() + 40
        while True:
            try:
                with psycopg.connect(
                    host="127.0.0.1",
                    port=port,
                    user="postgres",
                    password=password,
                    connect_timeout=1,
                ) as connection:
                    connection.execute("SELECT 1")
                break
            except psycopg.OperationalError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("PostgreSQL da demo não ficou disponível.") from None
                time.sleep(0.4)

        subprocess.run(
            [sys.executable, str(HERE / "run.py"), "--seed"],
            cwd=directory,
            env=env,
            check=True,
        )
        agent_file = Path(directory) / AGENTS_FILE
        agents = json.loads(agent_file.read_text(encoding="utf-8"))
        env["MCP_OAUTH_CLIENT_SCOPES"] = json.dumps({CLIENT_ID: [f"agents:{agents[0]['id']}:run"]})

        for module, port, check in (
            ("issuer:app", 9015, f"{ISSUER_URL}/.well-known/oauth-authorization-server"),
            ("app.main:app", 8015, f"{API_URL}/health"),
        ):
            child = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    module,
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--no-access-log",
                ],
                cwd=directory,
                env=env,
                text=True,
            )
            cleanup.callback(stop_child, child)
            wait_for(check, child)
        print(f"MCP local em {API_URL}/mcp", flush=True)
        print("Em outro terminal, a partir de api/:", flush=True)
        print(f'uv run python scripts/mcp_oauth_demo/client.py "{agent_file}"', flush=True)
        if smoke:
            subprocess.run(
                [sys.executable, str(HERE / "client.py"), str(agent_file), "--auto"],
                cwd=directory,
                env=env,
                check=True,
            )
            return
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="roda uma verificação e encerra")
    parser.add_argument("--seed", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.seed:
        seed()
    else:
        run(smoke=args.smoke)
