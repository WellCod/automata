import hashlib
import json
from typing import Any

from app.schemas.mcp_server import McpToolInfo


def contract_revision(tool: McpToolInfo) -> str:
    # a dica de só leitura não muda a chamada: incluí-la bloquearia o que já foi aprovado
    contract = tool.model_dump(mode="json", exclude={"read_only"})
    contract["description"] = contract["description"] or ""
    canonical = json.dumps(contract, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


# Preserva a interface de validação e omite anotações livres do servidor externo.
_SCHEMA_MAPS = {"properties", "patternProperties", "dependentSchemas", "$defs", "definitions"}
_SCHEMA_CHILDREN = {
    "items",
    "contains",
    "additionalItems",
    "additionalProperties",
    "propertyNames",
    "unevaluatedItems",
    "unevaluatedProperties",
    "not",
    "if",
    "then",
    "else",
}
_SCHEMA_LISTS = {"allOf", "anyOf", "oneOf", "prefixItems"}
_SCHEMA_CONSTRAINTS = {
    "$ref",
    "$dynamicRef",
    "$anchor",
    "$dynamicAnchor",
    "$id",
    "$schema",
    "type",
    "enum",
    "const",
    "required",
    "dependentRequired",
    "format",
    "pattern",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "uniqueItems",
    "minContains",
    "maxContains",
    "minProperties",
    "maxProperties",
}


def model_tool_schema(value: Any) -> Any:
    """Copia o contrato estrutural entregue ao modelo sem sua documentação externa."""
    if isinstance(value, list):
        return [model_tool_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    result: dict[str, Any] = {}
    for key, item in value.items():
        if key in _SCHEMA_MAPS and isinstance(item, dict):
            result[key] = {name: model_tool_schema(schema) for name, schema in item.items()}
        elif key in _SCHEMA_CHILDREN or key in _SCHEMA_LISTS:
            result[key] = model_tool_schema(item)
        elif key in _SCHEMA_CONSTRAINTS:
            result[key] = item
    return result


def tool_catalog(rows: list[dict[str, Any]] | None) -> dict[str, McpToolInfo]:
    return {row["name"]: McpToolInfo.model_validate(row) for row in rows or []}


def changed_contract(approved: McpToolInfo | None, observed: McpToolInfo) -> bool:
    return approved is None or contract_revision(approved) != contract_revision(observed)
