"""Origem contábil registrada no momento da chamada, sem URL nem credencial."""

import os
from urllib.parse import urlsplit

BillingCosts = dict[str, list[float | None]]

_LABELS = {
    "OpenAI": "openai",
    "Anthropic": "anthropic",
    "Azure OpenAI": "azure_openai",
    "OpenAI externo": "external_openai",
    "Anthropic externo": "external_anthropic",
    "Demo": "replay",
}


def model_billing_label(
    provider: str, base_url: str | None = None, *, separate_key: bool = False
) -> str:
    """Classifica pelo destino do SDK e pela seleção da credencial padrão."""
    endpoint = base_url or os.environ.get(f"{provider.upper()}_BASE_URL")
    sdk_url = urlsplit(endpoint or f"https://api.{provider}.com")
    hostname = sdk_url.hostname
    if (
        provider == "openai"
        and hostname
        and hostname.endswith(
            (".openai.azure.com", ".cognitiveservices.azure.com", ".services.ai.azure.com")
        )
    ):
        return "Azure OpenAI"
    direct, external = (
        ("OpenAI", "OpenAI externo") if provider == "openai" else ("Anthropic", "Anthropic externo")
    )
    if (
        hostname == f"api.{provider}.com"
        and sdk_url.scheme == "https"
        and sdk_url.port in (None, 443)
        and not separate_key
    ):
        return direct
    return external


def billing_source(label: str) -> str:
    # o Agno acrescenta o nome da API ao rótulo da OpenAI
    return _LABELS.get(label.removesuffix(" Chat").removesuffix(" Responses"), "unknown")


def merge_billing_costs(target: BillingCosts, source: BillingCosts) -> None:
    for provider, costs in source.items():
        target.setdefault(provider, []).extend(costs)
