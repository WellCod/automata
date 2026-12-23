"""Células dos CSV que o painel exporta."""


def safe_cell(value: object) -> str:
    """Texto da célula neutralizado: começando com = + - @, viraria fórmula no Excel."""
    text = "" if value is None else str(value)
    return "'" + text if text.lstrip()[:1] in ("=", "+", "-", "@") else text
