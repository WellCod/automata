"""Saída estruturada por JSON Schema (ADR-0027): validação na escrita e conferência da resposta.

O tamanho em bytes não limita o custo de validar: `$ref` em cadeia dentro de `allOf`
dobra o trabalho a cada nível, e um `pattern` com quantificador aninhado é exponencial
no `re`, que segura o GIL (auditoria da Fase 33). Por isso a escrita expande os `$ref`
com orçamento de nós e recusa padrão perigoso, e a suíte confere fora do event loop.
"""

import asyncio
import json
import re
from collections.abc import Iterable
from importlib import import_module
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

MAX_SCHEMA_BYTES = 32 * 1024
# nós do schema com os $ref expandidos: é o que a validação percorre por instância
MAX_EXPANDED_NODES = 2000
MAX_SCHEMA_DEPTH = 32
MAX_PATTERN_CHARS = 200
# resposta maior que isso nem é conferida: falha com o motivo
MAX_VALIDATED_CHARS = 200_000
VALIDATION_TIMEOUT_SECONDS = 5.0

# O parser do CPython 3.14 conserva os grupos e operadores sem executar a regex.
_constants = import_module("re._constants")
_parser = import_module("re._parser")
_REPEATS = frozenset({_constants.MAX_REPEAT, _constants.MIN_REPEAT, _constants.POSSESSIVE_REPEAT})


def _has_nested_repeat(pattern: Iterable[tuple[int, Any]], repeated: bool = False) -> bool:
    """Confere a árvore sintática da regex sem executá-la contra a resposta."""
    for opcode, operand in pattern:
        if opcode in _REPEATS:
            if repeated or _has_nested_repeat(operand[2], repeated=True):
                return True
        elif opcode == _constants.SUBPATTERN:
            if _has_nested_repeat(operand[3], repeated):
                return True
        elif opcode == _constants.BRANCH:
            if repeated or any(_has_nested_repeat(branch) for branch in operand[1]):
                return True
        elif opcode in (_constants.ASSERT, _constants.ASSERT_NOT):
            if _has_nested_repeat(operand[1], repeated):
                return True
        elif opcode == _constants.ATOMIC_GROUP:
            if _has_nested_repeat(operand, repeated):
                return True
        elif opcode == _constants.GROUPREF_EXISTS and (
            repeated
            or any(_has_nested_repeat(branch) for branch in operand[1:] if branch is not None)
        ):
            return True
    return False


class _TooBig(Exception):
    """Schema recusado na expansão; a mensagem é o motivo mostrado na escrita."""


def _pointer(root: Any, ref: str) -> Any:
    """Nó apontado por um `$ref` local (`#/...`), com o escape `~0`/`~1` do JSON Pointer."""
    node = root
    for escaped_segment in ref[2:].split("/") if ref != "#" else []:
        segment = escaped_segment.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and segment in node:
            node = node[segment]
        elif isinstance(node, list) and segment.isdigit() and int(segment) < len(node):
            node = node[int(segment)]
        else:
            raise _TooBig(f"$ref não encontrado: {ref}")
    return node


def _pattern_problem(pattern: Any) -> str | None:
    """Motivo para recusar uma regex do schema: longa demais ou com risco de backtracking."""
    if not isinstance(pattern, str):
        return None
    if len(pattern) > MAX_PATTERN_CHARS:
        return f"pattern com mais de {MAX_PATTERN_CHARS} caracteres"
    try:
        parsed = _parser.parse(pattern, 0)
    except re.PatternError, OverflowError, RecursionError:
        return "pattern inválido"
    if _has_nested_repeat(parsed):
        return "pattern com quantificador aninhado"
    return None


def _expansion_problem(schema: dict[str, Any]) -> str | None:
    """Percorre o schema com os `$ref` expandidos e devolve o primeiro limite estourado.

    Conta cada nó onde ele é usado, não onde é definido: é esse o trabalho que a
    validação faz por resposta.
    """
    visited_nodes = 0

    def visit(node: Any, depth: int, refs_on_path: frozenset[str]) -> None:
        nonlocal visited_nodes
        visited_nodes += 1
        if visited_nodes > MAX_EXPANDED_NODES:
            raise _TooBig(f"schema expandido com mais de {MAX_EXPANDED_NODES} nós")
        if depth > MAX_SCHEMA_DEPTH:
            raise _TooBig(f"schema com mais de {MAX_SCHEMA_DEPTH} níveis")
        if isinstance(node, list):
            for item in node:
                visit(item, depth + 1, refs_on_path)
            return
        if not isinstance(node, dict):
            return
        if "$dynamicRef" in node or "$recursiveRef" in node:
            raise _TooBig("$dynamicRef não é aceito")
        ref = node.get("$ref")
        if ref is not None:
            if not isinstance(ref, str) or not (ref == "#" or ref.startswith("#/")):
                raise _TooBig(f"$ref só para dentro do schema (#/...): {str(ref)[:60]}")
            # o mesmo $ref já aberto no caminho até aqui é recursão: a expansão não acabaria
            if ref in refs_on_path:
                raise _TooBig(f"$ref recursivo: {ref}")
            visit(_pointer(schema, ref), depth + 1, refs_on_path | {ref})
        for key, value in node.items():
            if key in ("$ref", "$defs", "definitions"):
                # as definições contam onde são usadas, pela expansão do $ref
                continue
            if key == "pattern":
                problem = _pattern_problem(value)
                if problem:
                    raise _TooBig(problem)
            if key == "patternProperties" and isinstance(value, dict):
                for pattern in value:
                    problem = _pattern_problem(pattern)
                    if problem:
                        raise _TooBig(problem)
            visit(value, depth + 1, refs_on_path)

    try:
        visit(schema, 0, frozenset())
    except _TooBig as exc:
        return str(exc)
    return None


def schema_problems(schema: dict[str, Any]) -> list[str]:
    """Erros do schema para a escrita; lista vazia quando serve."""
    if len(json.dumps(schema, ensure_ascii=False).encode()) > MAX_SCHEMA_BYTES:
        return [f"schema de saída maior que {MAX_SCHEMA_BYTES // 1024} KB"]
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        return [f"schema de saída inválido: {exc.message}"]
    problem = _expansion_problem(schema)
    if problem:
        return [f"schema de saída: {problem}"]
    # provedores com saída estruturada nativa exigem objeto na raiz
    if schema.get("type") != "object":
        return ["schema de saída precisa ter type object na raiz"]
    return []


def as_json(content: Any) -> Any:
    """A resposta como objeto: o Agno já devolve dict com schema, o replay devolve texto."""
    if isinstance(content, dict | list):
        return content
    if isinstance(content, str):
        try:
            return json.loads(content)
        except ValueError:
            return None
    return None


def schema_verdict(schema: dict[str, Any], content: Any) -> dict[str, Any]:
    """Confere a resposta contra o schema; devolve `passed` e até 5 erros com o caminho."""
    parsed = as_json(content)
    if parsed is None:
        return {"passed": False, "errors": ["a resposta não é JSON"]}
    if len(json.dumps(parsed, ensure_ascii=False)) > MAX_VALIDATED_CHARS:
        return {"passed": False, "errors": ["resposta grande demais para conferir"]}
    errors = sorted(
        Draft202012Validator(schema).iter_errors(parsed),
        key=lambda error: list(error.absolute_path),
    )
    messages = [
        f"{'/'.join(str(part) for part in error.absolute_path) or '(raiz)'}: {error.message}"
        for error in errors[:5]
    ]

    return {"passed": not errors, "errors": messages}


async def aschema_verdict(schema: dict[str, Any], content: Any) -> dict[str, Any]:
    """Conferência fora do event loop e com prazo: schema gravado antes dos limites
    da escrita ainda pode ser caro, e a suíte roda no processo da API."""
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(schema_verdict, schema, content), VALIDATION_TIMEOUT_SECONDS
        )
    except TimeoutError:
        seconds = f"{VALIDATION_TIMEOUT_SECONDS:.0f}"
        return {"passed": False, "errors": [f"a conferência do schema passou de {seconds} s"]}
    except Exception as exc:
        # $ref que não resolve, recursão: o caso falha com o motivo em vez de quebrar a suíte
        return {"passed": False, "errors": [f"schema não conferido: {type(exc).__name__}"]}
