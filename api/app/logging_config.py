import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime

from agno.utils.log import configure_agno_logging

from app.privacy import redact_data

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

# atributos que todo LogRecord tem; o que sobra veio do `extra` de quem logou e vai para o JSON
_RESERVED: frozenset[str] = frozenset(
    {
        "name",
        "msg",
        "args",
        "created",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "exc_info",
        "exc_text",
        "taskName",
    }
)
_RAW_DIAGNOSTICS = {"error", "reason", "exception", "traceback", "stacktrace"}


class JsonFormatter(logging.Formatter):
    """Uma linha JSON por registro, com o request_id da request em curso e os campos do `extra`."""

    def format(self, record: logging.LogRecord) -> str:
        record.message = record.getMessage()
        log_data: dict[str, object] = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.message,
            "request_id": request_id_var.get(),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED | _RAW_DIAGNOSTICS and not key.startswith("_"):
                log_data[key] = value
        if record.exc_info:
            exception_type = record.exc_info[0]
            if exception_type is not None:
                log_data["error_type"] = exception_type.__name__
        return json.dumps(redact_data(log_data, personal=True), ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
    configure_agno_logging(
        custom_default_logger=logging.getLogger("app.sdk.agno"),
        custom_agent_logger=logging.getLogger("app.sdk.agno.agent"),
        custom_team_logger=logging.getLogger("app.sdk.agno.team"),
        custom_workflow_logger=logging.getLogger("app.sdk.agno.workflow"),
        enable_log_tracebacks=False,
    )
    # Logs de diagnóstico dos clientes HTTP podem conter URLs privadas.
    for name in ("httpx", "httpcore", "httpx2", "httpcore2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    # Uvicorn também configura handlers próprios. Passe erros do servidor pelo filtro
    # e use só o middleware da aplicação para registrar acessos.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        sdk_logger = logging.getLogger(name)
        sdk_logger.handlers.clear()
        sdk_logger.propagate = name != "uvicorn.access"
