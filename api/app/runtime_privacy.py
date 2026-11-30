"""Filtro final das respostas HTTP do runtime, inclusive streams em replay."""

import json
import re
from collections.abc import AsyncIterable, AsyncIterator
from typing import Any, cast

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from app.agents.run_cost import COST_LIMIT_MESSAGE
from app.privacy import EXECUTION_ERROR, redact_data

_ROUTES = {"agents", "teams", "workflows", "sessions", "traces", "spans"}
_TRACE_ROUTES = {"traces", "spans"}
_FRAME_END = re.compile(rb"\r?\n\r?\n")
_MAX_FRAME = 16 * 1024 * 1024
_COMPLETED = {"RunCompleted": "RunContent", "TeamRunCompleted": "TeamRunContent"}
_UNFINISHED = {
    "RunError",
    "TeamRunError",
    "WorkflowError",
    "RunCancelled",
    "TeamRunCancelled",
    "WorkflowCancelled",
    "RunPaused",
    "TeamRunPaused",
    "WorkflowPaused",
}
_CONTINUED = {"RunContinued", "TeamRunContinued", "WorkflowContinued", "StepContinued"}
_DELTAS = {
    *_COMPLETED.values(),
    "IntermediateRunContent",
    "TeamIntermediateRunContent",
    "StepOutput",
}
_INTERNAL_FIELDS = frozenset(
    {
        "reasoning_content",
        "reasoning_steps",
        "reasoning_messages",
        "model_provider_data",
        "additional_input",
    }
)
_DIAGNOSTIC_FIELDS = frozenset({"tool", "tools", "error", "additional_data", "metadata"})
_TRACE_DIAGNOSTICS = frozenset({"status_message", "exception.message", "exception.stacktrace"})
_RUN_EVENTS = (
    "RunStarted",
    "RunCompleted",
    "RunPaused",
    "RunContinued",
    "RunError",
    "RunCancelled",
    "ToolCallStarted",
    "ToolCallCompleted",
    "ToolCallError",
)
_EVENTS = {
    *_RUN_EVENTS,
    *(f"Team{name}" for name in _RUN_EVENTS),
    *_DELTAS,
    "WorkflowStarted",
    "WorkflowCompleted",
    "WorkflowCancelled",
    "WorkflowContinued",
    "WorkflowError",
    "WorkflowPaused",
    "StepStarted",
    "StepCompleted",
    "StepError",
    "StepPaused",
    "StepContinued",
    "StepOutputReview",
    "StepExecutorPaused",
    "StepExecutorContinued",
    "RouterPaused",
    "ConditionPaused",
    "LoopPaused",
    "LoopIterationStarted",
    "ParallelExecutionStarted",
    "ParallelExecutionCompleted",
    "ConditionExecutionStarted",
    "ConditionExecutionCompleted",
    "LoopExecutionStarted",
    "LoopExecutionCompleted",
    "RouterExecutionStarted",
    "RouterExecutionCompleted",
    "replay",
    "subscribed",
    "catch_up",
    "error",
}
# Tipos que o painel apresenta como bloqueio legítimo de um guardrail.
_CHECK_ERRORS = {
    "InputCheckError",
    "OutputCheckError",
    "input_check_error",
    "output_check_error",
    "INPUT_NOT_ALLOWED",
    "OUTPUT_NOT_ALLOWED",
}


def _public_payload(value: Any, *, personal: bool = False) -> Any:
    if isinstance(value, dict):
        status = value.get("status")
        if isinstance(status, str) and status.lower() in ("cancelled", "paused"):
            value = {key: item for key, item in value.items() if key != "content"}
    return redact_data(
        value,
        personal=personal,
        omit=_INTERNAL_FIELDS | _TRACE_DIAGNOSTICS if personal else _INTERNAL_FIELDS,
        personal_fields=_DIAGNOSTIC_FIELDS,
    )


def _sse(event: str, data: dict[str, Any]) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode()


def _public_frame(frame: bytes, unfinished: set[tuple[str, str, str]]) -> bytes:
    """Conserva o protocolo SSE, descartando deltas que antecedem o guardrail."""
    try:
        lines = frame.decode("utf-8").splitlines()
        explicit = next((line[6:].strip() for line in lines if line.startswith("event:")), "")
        data = json.loads(
            "\n".join(line[5:].lstrip() for line in lines if line.startswith("data:"))
        )
    except UnicodeError, ValueError:
        return b""
    if not isinstance(data, dict):
        return b""
    name = explicit or data.get("event", "")
    if not isinstance(name, str) or name not in _EVENTS:
        return b""
    identity = (
        str(data.get("run_id", "")),
        str(data.get("agent_id", "")),
        str(data.get("team_id", "")),
    )
    if name in _UNFINISHED:
        unfinished.add(identity)
    elif name in _CONTINUED:
        unfinished.discard(identity)
    if (name in _COMPLETED or name == "WorkflowCompleted") and identity in unfinished:
        return b""
    if name in _DELTAS and data.get("content") != COST_LIMIT_MESSAGE:
        return b""
    if name.endswith(("Paused", "Cancelled")):
        data.pop("content", None)
    if name.endswith("Error") or name == "error":
        kind = data.get("error_type")
        if not isinstance(kind, str) or kind not in _CHECK_ERRORS | {"mcp_unavailable"}:
            for field in ("error", "message", "content", "details"):
                if field in data or field == "content":
                    data[field] = EXECUTION_ERROR
        extra = data.get("additional_data")
        if isinstance(extra, dict):
            data["additional_data"] = {key: extra[key] for key in ("rule", "types") if key in extra}
    safe = _public_payload(data)
    output = _sse(name, safe)
    # O painel consome RunContent, depois o evento terminal com métricas e status.
    content_event = _COMPLETED.get(name)
    if content_event and isinstance(safe.get("content"), str) and safe["content"]:
        content_data = {
            key: safe[key]
            for key in ("run_id", "session_id", "agent_id", "team_id", "step_name", "content")
            if key in safe
        }
        return _sse(content_event, {**content_data, "event": content_event}) + output
    return output


async def _public_stream(body: AsyncIterable[bytes | str | memoryview]) -> AsyncIterator[bytes]:
    pending = bytearray()
    unfinished: set[tuple[str, str, str]] = set()
    async for chunk in body:
        pending.extend(chunk.encode() if isinstance(chunk, str) else chunk)
        while (boundary := _FRAME_END.search(pending)) is not None:
            if boundary.start() <= _MAX_FRAME and (
                frame := _public_frame(bytes(pending[: boundary.start()]), unfinished)
            ):
                yield frame
            del pending[: boundary.end()]
        if len(pending) > _MAX_FRAME:
            yield _sse("error", {"message": EXECUTION_ERROR})
            return


class RuntimePrivacyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        family = request.url.path.lstrip("/").partition("/")[0]
        if family not in _ROUTES or response.status_code in (204, 304):
            return response
        mime = response.headers.get("content-type", "").partition(";")[0]
        if mime not in {"text/event-stream", "application/json"}:
            return response
        # call_next exposes the ASGI body as an iterator, including for JSONResponse.
        streaming = cast(StreamingResponse, response)
        if mime == "text/event-stream":
            del response.headers["content-length"]
            streaming.body_iterator = _public_stream(streaming.body_iterator)
            return response
        if response.status_code >= 500:
            return JSONResponse({"detail": EXECUTION_ERROR}, status_code=response.status_code)
        body = bytearray()
        async for chunk in streaming.body_iterator:
            body.extend(chunk.encode() if isinstance(chunk, str) else chunk)
            if len(body) > _MAX_FRAME:
                return JSONResponse({"detail": EXECUTION_ERROR}, status_code=502)
        try:
            data = _public_payload(json.loads(body), personal=family in _TRACE_ROUTES)
        except UnicodeError, ValueError:
            return JSONResponse({"detail": EXECUTION_ERROR}, status_code=502)
        del response.headers["content-length"]
        return JSONResponse(data, status_code=response.status_code, headers=response.headers)
