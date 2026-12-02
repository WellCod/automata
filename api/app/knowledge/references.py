"""Referências públicas de fontes web, separadas do endereço de download."""

from urllib.parse import urlsplit, urlunsplit


def is_web_reference(value: str) -> bool:
    return value.lstrip().lower().startswith(("https://", "http://"))


def public_reference(value: str) -> str:
    """Citações e catálogo publicam só a origem de URLs, pois o caminho pode ser assinado."""
    if not is_web_reference(value):
        return value
    try:
        parts = urlsplit(value)
        if parts.hostname:
            authority = parts.netloc.rsplit("@", 1)[-1]
            return urlunsplit((parts.scheme, authority, "", "", ""))
    except ValueError:
        pass
    return "Fonte web"
