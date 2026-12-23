"""Avisos sobre a delegação do time: o líder escolhe o membro pelo nome e pela descrição.

As regras são fixas e só olham os textos: o mesmo time dá sempre os mesmos avisos.
"""

import re
from dataclasses import dataclass
from itertools import combinations

from app.guardrails.input import normalize
from app.linter.prompt import LintWarning, instruction_sections
from app.schemas.config import ConfigPayload

# palavras em comum sobre o total das duas descrições: abaixo disso há diferença para o líder
SIMILAR_RATIO = 0.7
# descrição de poucas palavras fica parecida com qualquer outra sem que seja a mesma tarefa
MIN_WORDS = 4
# artigos e preposições não dizem o que o membro faz
MIN_WORD_LENGTH = 4


@dataclass(frozen=True)
class MemberText:
    """Nome e descrição da versão que o time usa, como o líder os lê."""

    name: str
    description: str


def lint_delegation(payload: ConfigPayload, members: list[MemberText]) -> list[LintWarning]:
    """Avisos de membro que o líder não tem como escolher bem."""
    return [
        *_without_description(members),
        *_repeated_names(members),
        *_overlapping_descriptions(members),
        *_not_mentioned(payload, members),
    ]


def _warning(code: str, message: str) -> LintWarning:
    return LintWarning(section="team", code=code, message=message)


def _says_nothing(member: MemberText) -> bool:
    """Descrição vazia ou que só repete o nome."""
    description = normalize(member.description).strip(" .")
    return not description or description == normalize(member.name)


def _without_description(members: list[MemberText]) -> list[LintWarning]:
    return [
        _warning(
            "member-without-description",
            f"membro '{member.name}' está sem descrição que diga o que ele faz: é por ela que o"
            " líder decide a quem delegar",
        )
        for member in members
        if _says_nothing(member)
    ]


def _repeated_names(members: list[MemberText]) -> list[LintWarning]:
    names = [normalize(member.name) for member in members]
    return [
        _warning(
            "member-repeated-name",
            f"há mais de um membro com o nome '{member.name}': o líder não tem como distinguir",
        )
        for position, member in enumerate(members)
        # um aviso por nome, no primeiro que aparece
        if names.count(names[position]) > 1 and names.index(names[position]) == position
    ]


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"\w+", normalize(text)) if len(word) >= MIN_WORD_LENGTH}


def _overlapping_descriptions(members: list[MemberText]) -> list[LintWarning]:
    """Dois membros com a mesma descrição ou quase as mesmas palavras."""
    warnings = []
    for first, second in combinations([m for m in members if not _says_nothing(m)], 2):
        pair = f"'{first.name}' e '{second.name}'"
        if normalize(first.description) == normalize(second.description):
            warnings.append(
                _warning(
                    "member-same-description",
                    f"membros {pair} têm a mesma descrição: diga o que cabe a cada um",
                )
            )
            continue
        first_words, second_words = _words(first.description), _words(second.description)
        if min(len(first_words), len(second_words)) < MIN_WORDS:
            continue
        ratio = len(first_words & second_words) / len(first_words | second_words)
        if ratio >= SIMILAR_RATIO:
            warnings.append(
                _warning(
                    "member-similar-description",
                    f"membros {pair} têm descrições muito parecidas: diga o que só cada um faz",
                )
            )
    return warnings


def _not_mentioned(payload: ConfigPayload, members: list[MemberText]) -> list[LintWarning]:
    """Membro fora das instruções do líder quando elas citam outros pelo nome.

    Sem citar ninguém, o líder decide só pelas descrições, e isso é uma escolha válida.
    """
    instructions = normalize(" ".join(instruction_sections(payload).values()))
    mentioned = {
        member.name
        for member in members
        if re.search(rf"(?<!\w){re.escape(normalize(member.name))}(?!\w)", instructions)
    }
    if not mentioned:
        return []
    return [
        _warning(
            "member-not-mentioned",
            f"as instruções do líder citam outros membros, mas não '{member.name}': ele tende a"
            " ficar sem uso",
        )
        for member in members
        if member.name not in mentioned
    ]
