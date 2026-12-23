"""Modo observação por regra (ADR-0063).

A regra em observação sai do conjunto aplicado e roda à parte, só para registrar o que
faria. A separação acontece antes da combinação com o piso (ADR-0034): para o piso, regra
em observação é regra que o agente não ligou, então ela nunca afrouxa o que ele exige.
"""

from typing import Any

from app.schemas.config import GuardrailSettings


def split(settings: GuardrailSettings) -> tuple[GuardrailSettings, GuardrailSettings | None]:
    """(o que barra, o que só observa); sem regra em observação, o próprio `settings` e None."""
    if not settings.observe:
        return settings, None
    rules = set(settings.observe)
    off = GuardrailSettings()
    enforced: dict[str, Any] = {}
    observed: dict[str, Any] = {}

    def move(rule: str, *fields: str) -> None:
        """Tira os campos da regra do conjunto aplicado e os põe no observado."""
        if rule in rules:
            for field in fields:
                enforced[field] = getattr(off, field)
                observed[field] = getattr(settings, field)

    move("input_too_long", "max_input_chars")
    move("prompt_injection", "prompt_injection", "injection_extra_terms")
    move("off_topic", "blocked_topics")
    move("classifier", "classifier")
    move("moderation", "moderation", "moderation_on_failure")

    # na resposta, só os termos e o classificador saem: o dado pessoal continua barrando
    enforced_output: dict[str, Any] = {}
    observed_output: dict[str, Any] = {}
    if "output_not_allowed" in rules:
        enforced_output["blocked_terms"] = []
        observed_output["blocked_terms"] = settings.output.blocked_terms
    if "output_classifier" in rules:
        enforced_output["classifier"] = None
        observed_output["classifier"] = settings.output.classifier
    enforced["output"] = settings.output.model_copy(update=enforced_output)
    observed["output"] = off.output.model_copy(update=observed_output)

    return settings.model_copy(update=enforced), off.model_copy(update=observed)


def parts(settings: GuardrailSettings) -> tuple[GuardrailSettings, GuardrailSettings | None]:
    """As duas metades, venham os guardrails já combinados com o piso ou direto da versão."""
    if settings.observed is not None:
        return settings, settings.observed
    return split(settings)
