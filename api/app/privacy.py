"""Redação de credenciais e dados pessoais em superfícies de diagnóstico."""

import json
import os
import re
from collections.abc import Mapping
from functools import lru_cache
from typing import Any
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ValidationError

from app.guardrails.pii import PII_SCAN_MAX_CHARS, find_pii, mask
from app.settings import get_settings

REDACTED = "[redigido]"
EXECUTION_ERROR = "Não foi possível concluir a execução."
_CONFIG_FIELDS = (
    "database_url",
    "redis_url",
    "jwt_private_key",
    "mcp_secrets_key",
    "mcp_secrets_previous_key",
    "oidc_client_secret",
    "voyage_api_key",
)
_ENV_CREDENTIALS = ("API_KEY", "TOKEN", "SECRET", "PASSWORD", "PRIVATE_KEY", "PASSPHRASE")
_ENV_SUFFIXES = tuple(f"_{name}" for name in _ENV_CREDENTIALS)
_SECRET_FIELD = re.compile(
    r"(?:^|[.\[\]:_\-])(?:authorization|cookie|api[-_]?key|access[-_]?token|"
    r"refresh[-_]?token|client[-_]?secret|private[-_]?key|password|passphrase|"
    r"signing[-_]?secret|secret[-_]?access[-_]?key|secrets[-_]?key|"
    r"token|secret|set[-_]?cookie)(?:$|[.\[\]])",
    re.IGNORECASE,
)
_PERSONAL_FIELD = re.compile(
    r"(?:^|[.\[\]:_\-])(?:cpf|cnpj|e[-_]?mail|telefone|phone|"
    r"credit[-_]?card|card[-_]?number)(?:$|[.\[\]])",
    re.IGNORECASE,
)
_CREDENTIALS = (
    re.compile(r"-----BEGIN [\w ]*PRIVATE KEY-----[\s\S]*?-----END [\w ]*PRIVATE KEY-----"),
    re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9+/_.=-]{8,}", re.IGNORECASE),
    re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+\b"),
    re.compile(
        r"\b(?:sk-[\w-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[\w]{20,}|xox[baprs]-[\w-]{16,})\b"
    ),
)
_URL_PASSWORD = re.compile(r"([a-z][a-z0-9+.-]*://[^/\s:@]+:)[^/\s@]+(?=@)", re.I)
# telefone ou id da Meta (ADR-0070)
_WHATSAPP_PHONE = re.compile(
    r"(?<![\w-])(whatsapp:)(?:\+?[0-9]{8,15}|[A-Z]{2}\.(?:ENT\.)?[A-Z0-9]{1,128})(?![\w-])", re.I
)
_INLINE_SECRET = re.compile(
    r"""(?<![\w-])((?:api[-_]?key|access[-_]?token|refresh[-_]?token|client[-_]?secret|"""
    r"""password|passphrase|mcp_secrets_key)["']?\s*[:=]\s*)"""
    r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;}\]]+)""",
    re.I,
)


def _secret_values() -> frozenset[str]:
    values = {
        value
        for key, value in os.environ.items()
        if key in _ENV_CREDENTIALS or key.endswith(_ENV_SUFFIXES)
    }
    try:
        settings = get_settings()
    except ValidationError:
        settings = None
    for field in _CONFIG_FIELDS:
        value = getattr(settings, field, None) or os.environ.get(field.upper(), "")
        if value:
            values.add(value)
        if field in ("database_url", "redis_url"):
            try:
                password = urlsplit(value).password
            except ValueError:
                password = None
            if password:
                values.update((password, unquote(password)))
    return frozenset(value for value in values if len(value) >= 8 and value.strip())


@lru_cache(maxsize=1)
def _literal_pattern(values: frozenset[str]) -> re.Pattern[str] | None:
    forms = values | {json.dumps(value, ensure_ascii=False)[1:-1] for value in values}
    if not forms:
        return None
    return re.compile("|".join(re.escape(value) for value in sorted(forms, key=len, reverse=True)))


def redact_text(text: str, *, personal: bool = False) -> str:
    if not text:
        return text
    # Fora do teto, nenhum trecho arbitrário entra nos canais de diagnóstico.
    if personal and len(text) > PII_SCAN_MAX_CHARS:
        return REDACTED
    credentials = _literal_pattern(_secret_values())
    if credentials is not None:
        text = credentials.sub(REDACTED, text)
    for pattern in _CREDENTIALS:
        text = pattern.sub(REDACTED, text)
    text = _URL_PASSWORD.sub(lambda found: found[1] + REDACTED, text)

    def inline(found: re.Match[str]) -> str:
        quote = found[2][0] if found[2][0] in "\"'" else ""
        return f"{found[1]}{quote}{REDACTED}{quote}"

    text = _INLINE_SECRET.sub(inline, text)
    if not personal:
        return text
    # Nesse contexto, os dígitos são um telefone mesmo sem separadores.
    text = _WHATSAPP_PHONE.sub(r"\1[telefone removido]", text)
    return mask(text, find_pii(text))


def redact_data(
    value: Any,
    *,
    personal: bool = False,
    omit: frozenset[str] = frozenset(),
    personal_fields: frozenset[str] = frozenset(),
    depth: int = 0,
) -> Any:
    """Mantém a estrutura JSON e nunca chama repr em objetos de terceiros."""
    if depth > 32:
        return REDACTED
    if isinstance(value, str):
        return redact_text(value, personal=personal)
    if isinstance(value, Mapping):
        return {
            redact_text(key, personal=personal): REDACTED
            if _SECRET_FIELD.search(key) or (personal and _PERSONAL_FIELD.search(key))
            else redact_data(
                item,
                personal=personal or key in personal_fields,
                omit=omit,
                personal_fields=personal_fields,
                depth=depth + 1,
            )
            for key, item in value.items()
            if isinstance(key, str) and key not in omit
        }
    if isinstance(value, (list, tuple)):
        return [
            redact_data(
                item, personal=personal, omit=omit, personal_fields=personal_fields, depth=depth + 1
            )
            for item in value
        ]
    return value if isinstance(value, (bool, int, float, type(None))) else REDACTED


def protect_run_output(run_output: Any) -> None:
    """Post hook que remove credenciais antes de guardar a resposta na sessão."""
    output = run_output.content
    plain = output.model_dump(mode="json") if isinstance(output, BaseModel) else output
    safe = redact_data(plain)
    if safe != plain:
        run_output.content = safe
    for message in run_output.messages or []:
        if message.role == "assistant":
            message.content = redact_data(message.content)
