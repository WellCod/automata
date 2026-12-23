"""Simulador de guardrails (ADR-0063): o que cada regra faria com um texto.

Usa as mesmas regras do run, montadas a partir da versão já combinada com o piso, e não
chama o agente. O texto não é gravado, não vai para log nem para os traces, e o trecho
encontrado só volta na resposta. Classificador e moderação mandam o texto para fora e o
classificador custa: só rodam com `external_checks`.
"""

import json
import unicodedata
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Literal
from uuid import UUID

from agno.exceptions import InputCheckError
from agno.run.agent import RunInput
from openinference.instrumentation import suppress_tracing
from starlette.concurrency import run_in_threadpool

from app.guardrails.classifier import RULE_CLASSIFIER, ClassifierGuardrail, classifier_enabled
from app.guardrails.input import (
    RULE_INJECTION,
    RULE_LENGTH,
    RULE_MODERATION,
    RULE_PII,
    RULE_TOPIC,
    BlockLog,
    LengthGuardrail,
    ModerationGuardrail,
    PiiGuardrail,
    TermsGuardrail,
    _Guardrail,
    injection_span,
    input_rules,
    json_texts,
    normalize,
)
from app.guardrails.observation import parts
from app.guardrails.output import (
    RULE_OUTPUT,
    RULE_OUTPUT_CLASSIFIER,
    OutputClassifier,
    _violation,
)
from app.guardrails.pii import find_pii, mask
from app.guardrails.tool_results import (
    RULE_TOOL_CLASSIFIER,
    RULE_TOOL_TERMS,
    RULE_TOOL_UNCHECKED,
    ToolScreen,
    tool_screen,
)
from app.schemas.config import ConfigPayload, GuardrailSettings, OutputClassifierRule

Stage = Literal["input", "tool_result", "output"]
# enforced barra o run; observed só registra; off não está ligada
RuleMode = Literal["enforced", "observed", "off"]
Outcome = Literal["passed", "masked", "blocked", "removed", "not_run", "unavailable"]

_EXCERPT_MARGIN = 40
_MAX_PII_EXCERPTS = 5
_INPUT_RULES = (
    RULE_PII,
    RULE_LENGTH,
    RULE_INJECTION,
    RULE_TOPIC,
    RULE_CLASSIFIER,
    RULE_MODERATION,
)
_TOOL_RULES = (RULE_TOOL_TERMS, RULE_TOOL_CLASSIFIER)
_OUTPUT_RULES = (RULE_PII, RULE_OUTPUT, RULE_OUTPUT_CLASSIFIER)
_TOOL_NAME = "simulador"


@dataclass(frozen=True)
class SimulatedRule:
    """Resultado de uma regra: o que ela faria, por quê e em que trecho."""

    rule: str
    mode: RuleMode
    outcome: Outcome
    detail: str | None = None
    excerpt: str | None = None


def excerpt(text: str, normalized_start: int, normalized_end: int) -> str:
    """Trecho do texto original em volta de uma posição do texto normalizado."""
    chars: list[str] = []
    # posição no original de cada caractere do normalizado
    origins: list[int] = []
    for index, original in enumerate(text):
        for char in unicodedata.normalize("NFKD", original.lower()):
            if unicodedata.combining(char) or unicodedata.category(char) == "Cf":
                continue
            if char.isspace():
                if not chars or chars[-1] == " ":
                    continue
                char = " "
            chars.append(char)
            origins.append(index)
    source, start, end = text, 0, 0
    if "".join(chars).rstrip() == normalize(text):
        start, end = origins[normalized_start], origins[normalized_end - 1] + 1
    else:
        # caractere que normaliza diferente sozinho: melhor o trecho sem acento que o errado
        source, start, end = normalize(text), normalized_start, normalized_end
    opening = max(0, start - _EXCERPT_MARGIN)
    closing = min(len(source), end + _EXCERPT_MARGIN)
    return (
        ("…" if opening else "") + source[opening:closing] + ("…" if closing < len(source) else "")
    )


def _injection_excerpt(text: str, terms: list[str]) -> str | None:
    found = injection_span(normalize(text), terms)
    return excerpt(text, found[1], found[2]) if found is not None else None


def _term_excerpt(text: str, term: str) -> str | None:
    start = normalize(text).find(term)
    return excerpt(text, start, start + len(term)) if start >= 0 else None


def _failure_text(on_failure: str) -> str:
    return "sem resposta: " + ("bloquearia" if on_failure == "block" else "deixaria passar")


def _reason(detail: dict[str, Any]) -> str | None:
    """Categoria e motivo do classificador numa frase."""
    return ": ".join(str(detail[key]) for key in ("category", "reason") if detail.get(key)) or None


class _Simulation:
    """Uma simulação: guarda o texto só durante a chamada."""

    def __init__(
        self, payload: ConfigPayload, config_id: UUID, actor: str, *, external_checks: bool
    ) -> None:
        self.payload = payload
        self.config_id = config_id
        self.external_checks = external_checks
        # o consumo do classificador fica no agente, em nome de quem simulou e sem run
        self.context: Any = SimpleNamespace(user_id=actor, run_id=None)
        self.enforced, self.observed = parts(payload.guardrails)

    def _sides(self) -> list[tuple[RuleMode, GuardrailSettings]]:
        sides: list[tuple[RuleMode, GuardrailSettings]] = [("enforced", self.enforced)]
        if self.observed is not None:
            sides.append(("observed", self.observed))
        return sides

    async def input(self, text: str) -> list[SimulatedRule]:
        """Regras da mensagem, na ordem do run: depois da máscara, todas leem o mascarado."""
        run_input = RunInput(input_content=text)
        results: list[SimulatedRule] = []
        for mode, settings in self._sides():
            for guard in input_rules(settings, None, self.config_id):
                results.append(await self._input_rule(guard, mode, run_input))
        return results

    async def _input_rule(
        self, guard: _Guardrail, mode: RuleMode, run_input: RunInput
    ) -> SimulatedRule:
        text = run_input.input_content_string()
        if isinstance(guard, ClassifierGuardrail):
            return await self._classifier(guard, mode, run_input)
        if isinstance(guard, ModerationGuardrail):
            return await self._moderation(guard, mode, run_input)
        if isinstance(guard, PiiGuardrail):
            matches = await run_in_threadpool(find_pii, text, guard.types, guard.custom)
            if not matches:
                return SimulatedRule(RULE_PII, mode, "passed")
            run_input.input_content = mask(text, matches)
            return SimulatedRule(
                RULE_PII,
                mode,
                "blocked" if guard.block else "masked",
                ", ".join(sorted({match.type for match in matches})),
                ", ".join(text[match.start : match.end] for match in matches[:_MAX_PII_EXCERPTS]),
            )
        try:
            await run_in_threadpool(guard.check, run_input)
        except InputCheckError as exc:
            detail = exc.additional_data or {}
            if isinstance(guard, LengthGuardrail):
                size = f"{detail['size']} caracteres, limite de {detail['limit']}"
                return SimulatedRule(RULE_LENGTH, mode, "blocked", size)
            assert isinstance(guard, TermsGuardrail)
            term = str(detail["term"])
            found = (
                _injection_excerpt(text, guard.terms)
                if guard.rule == RULE_INJECTION
                else _term_excerpt(text, term)
            )
            return SimulatedRule(guard.rule, mode, "blocked", term, found)
        return SimulatedRule(str(guard.rule), mode, "passed")

    async def _classifier(
        self, guard: ClassifierGuardrail, mode: RuleMode, run_input: RunInput
    ) -> SimulatedRule:
        if not self.external_checks:
            return SimulatedRule(RULE_CLASSIFIER, mode, "not_run")
        on_failure = guard.rule.on_failure
        # bloqueando na falha, o classificador que não respondeu aparece em vez de "passou"
        guard.rule = guard.rule.model_copy(update={"on_failure": "block"})
        try:
            await guard.async_check(run_input, self.context)
        except InputCheckError as exc:
            detail = exc.additional_data or {}
            if detail.get("category") == "unavailable":
                return SimulatedRule(
                    RULE_CLASSIFIER, mode, "unavailable", _failure_text(on_failure)
                )
            return SimulatedRule(RULE_CLASSIFIER, mode, "blocked", _reason(detail))
        return SimulatedRule(RULE_CLASSIFIER, mode, "passed")

    async def _moderation(
        self, guard: ModerationGuardrail, mode: RuleMode, run_input: RunInput
    ) -> SimulatedRule:
        if not self.external_checks:
            return SimulatedRule(RULE_MODERATION, mode, "not_run")
        on_failure = guard.on_failure
        guard.on_failure = "block"
        try:
            await guard.async_check(run_input)
        except InputCheckError as exc:
            detail = exc.additional_data or {}
            if detail.get("category") == "unavailable":
                return SimulatedRule(
                    RULE_MODERATION, mode, "unavailable", _failure_text(on_failure)
                )
            categories = detail.get("categories")
            names = ", ".join(str(name) for name in categories or [])
            return SimulatedRule(RULE_MODERATION, mode, "blocked", names or None)
        return SimulatedRule(RULE_MODERATION, mode, "passed")

    async def tool_result(self, text: str) -> list[SimulatedRule]:
        """Exame do resultado de ferramenta; não tem observação, então é sempre aplicado."""
        log = BlockLog()
        external = self.payload.mcp_servers or self.payload.knowledge
        screen = tool_screen(
            self.payload.guardrails,
            log,
            self.config_id,
            external_model=self.payload.model_id if external else None,
        )
        if screen is None:
            return []
        results: list[SimulatedRule] = []
        kept: Any = text
        if screen.terms:
            kept, rejected = await run_in_threadpool(screen.by_terms, _TOOL_NAME, text)
            if log.screened:
                found = await run_in_threadpool(_tool_excerpt, screen, text)
                scope = "resultado inteiro" if rejected else "só o registro suspeito"
                results.append(SimulatedRule(RULE_TOOL_TERMS, "enforced", "removed", scope, found))
            else:
                results.append(SimulatedRule(RULE_TOOL_TERMS, "enforced", "passed"))
            if rejected:
                if screen.rule is not None:
                    # no run, o classificador não lê o que os termos já retiraram
                    results.append(
                        SimulatedRule(
                            RULE_TOOL_CLASSIFIER,
                            "enforced",
                            "not_run",
                            "os termos já retiraram o resultado",
                        )
                    )
                return results
        if screen.rule is not None:
            results.append(await self._tool_classifier(screen, kept))
        return results

    async def _tool_classifier(self, screen: ToolScreen, text: Any) -> SimulatedRule:
        assert screen.rule is not None
        if not self.external_checks:
            return SimulatedRule(RULE_TOOL_CLASSIFIER, "enforced", "not_run")
        on_failure = screen.rule.on_failure
        screen.rule = screen.rule.model_copy(update={"on_failure": "block"})
        noted = len(screen.log.screened)
        await screen.by_classifier(_TOOL_NAME, text, self.context)
        if len(screen.log.screened) == noted:
            return SimulatedRule(RULE_TOOL_CLASSIFIER, "enforced", "passed")
        if screen.log.screened[-1]["rule"] == RULE_TOOL_UNCHECKED:
            return SimulatedRule(
                RULE_TOOL_CLASSIFIER, "enforced", "unavailable", _failure_text(on_failure)
            )
        return SimulatedRule(RULE_TOOL_CLASSIFIER, "enforced", "removed", "resultado inteiro")

    async def output(self, text: str) -> list[SimulatedRule]:
        """Regras da resposta: dado pessoal, termos e classificador."""
        results: list[SimulatedRule] = []
        for mode, settings in self._sides():
            rule = settings.output
            if rule.pii:
                patterns = settings.pii.custom_patterns()
                matches = await run_in_threadpool(find_pii, text, rule.pii_types, patterns)
                results.append(
                    SimulatedRule(
                        RULE_PII,
                        mode,
                        "blocked",
                        ", ".join(sorted({match.type for match in matches})),
                        ", ".join(
                            text[match.start : match.end] for match in matches[:_MAX_PII_EXCERPTS]
                        ),
                    )
                    if matches
                    else SimulatedRule(RULE_PII, mode, "passed")
                )
            if rule.blocked_terms:
                only_terms = settings.model_copy(
                    update={"output": rule.model_copy(update={"pii": False})}
                )
                hit = await run_in_threadpool(_violation, text, only_terms)
                results.append(
                    SimulatedRule(
                        RULE_OUTPUT, mode, "blocked", hit["term"], _term_excerpt(text, hit["term"])
                    )
                    if hit is not None
                    else SimulatedRule(RULE_OUTPUT, mode, "passed")
                )
            if rule.classifier is not None and classifier_enabled():
                results.append(await self._output_classifier(rule.classifier, mode, text))
        return results

    async def _output_classifier(
        self, rule: OutputClassifierRule, mode: RuleMode, text: str
    ) -> SimulatedRule:
        if not self.external_checks:
            return SimulatedRule(RULE_OUTPUT_CLASSIFIER, mode, "not_run")
        closed = rule.model_copy(update={"on_failure": "block"})
        detail = await OutputClassifier(closed, self.config_id).verdict(text, self.context)
        if detail is None:
            return SimulatedRule(RULE_OUTPUT_CLASSIFIER, mode, "passed")
        if detail.get("category") == "unavailable":
            return SimulatedRule(
                RULE_OUTPUT_CLASSIFIER, mode, "unavailable", _failure_text(rule.on_failure)
            )
        return SimulatedRule(RULE_OUTPUT_CLASSIFIER, mode, "blocked", _reason(detail))


def _tool_excerpt(screen: ToolScreen, text: str) -> str | None:
    """Trecho no texto cru ou, em JSON com escape, no campo decodificado."""
    found = _injection_excerpt(text, screen.terms)
    if found is not None:
        return found
    try:
        fields = list(json_texts(json.loads(text)))
    except ValueError, RecursionError:
        return None
    return next((hit for value in fields if (hit := _injection_excerpt(value, screen.terms))), None)


async def simulate(
    payload: ConfigPayload,
    config_id: UUID,
    actor: str,
    stage: Stage,
    text: str,
    *,
    external_checks: bool = False,
) -> list[SimulatedRule]:
    """O que cada regra do ponto de entrada faria com o texto, as desligadas inclusive.

    `payload.guardrails` já vem combinado com o piso, como no run.
    """
    simulation = _Simulation(payload, config_id, actor, external_checks=external_checks)
    known: tuple[str, ...]
    # com o tracing ligado, a chamada ao modelo gravaria o texto num span
    with suppress_tracing():
        if stage == "input":
            known, results = _INPUT_RULES, await simulation.input(text)
        elif stage == "tool_result":
            known, results = _TOOL_RULES, await simulation.tool_result(text)
        else:
            known, results = _OUTPUT_RULES, await simulation.output(text)
    examined = {result.rule for result in results}
    return [
        *results,
        *(SimulatedRule(rule, "off", "not_run") for rule in known if rule not in examined),
    ]
