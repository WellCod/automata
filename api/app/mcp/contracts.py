import hashlib
import json
from typing import Any

from app.schemas.mcp_server import McpToolInfo


def contract_revision(tool: McpToolInfo) -> str:
    contract = tool.model_dump(mode="json")
    contract["description"] = contract["description"] or ""
    canonical = json.dumps(contract, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def tool_catalog(rows: list[dict[str, Any]] | None) -> dict[str, McpToolInfo]:
    return {row["name"]: McpToolInfo.model_validate(row) for row in rows or []}


def changed_contract(approved: McpToolInfo | None, observed: McpToolInfo) -> bool:
    return approved is not None and contract_revision(approved) != contract_revision(observed)
