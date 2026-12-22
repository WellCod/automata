"""Seção `workflow` do payload (ADR-0014): árvore de etapas sobre agentes e times publicados."""

import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

MAX_STEPS = 30
MAX_DEPTH = 3

RuleKind = Literal["always", "contains", "not_contains", "starts_with", "empty", "not_empty"]
NEEDS_VALUE = {"contains", "not_contains", "starts_with"}


class WorkflowRule(BaseModel):
    """Condição avaliada em código nosso, sem CEL; texto comparado sem maiúsculas."""

    kind: RuleKind = "always"
    # "input": mensagem original do usuário; "previous": saída da etapa anterior
    source: Literal["input", "previous"] = "previous"
    value: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def valor_quando_precisa(self) -> WorkflowRule:
        if self.kind in NEEDS_VALUE and not self.value.strip():
            raise ValueError(f"regra '{self.kind}' precisa de um texto")
        return self


_Name = Annotated[str, Field(min_length=1, max_length=60)]


class StepReview(BaseModel):
    """Pausa humana na etapa (ADR-0023): confirma antes de rodar ou aprova a saída."""

    when: Literal["before", "after"]
    message: str = Field(default="", max_length=300)
    # retry roda a etapa de novo com o motivo da recusa; só faz sentido com a saída pronta
    on_reject: Literal["skip", "cancel", "retry"] = "cancel"
    # vazio = sem prazo; vencido, o workflow é cancelado
    timeout_hours: int | None = Field(default=None, ge=1, le=168)

    @model_validator(mode="after")
    def retry_so_depois(self) -> StepReview:
        if self.on_reject == "retry" and self.when != "after":
            raise ValueError("refazer na recusa só vale na revisão da saída")
        return self


class StepNode(BaseModel):
    type: Literal["step"] = "step"
    name: _Name
    agent_id: UUID | None = None
    team_id: UUID | None = None
    # None segue a versão vigente; preenchido fixa a versão
    version_id: UUID | None = None
    # "stop" para o workflow quando a etapa falha; "continue" passa o erro adiante
    on_error: Literal["stop", "continue"] = "stop"
    max_retries: int = Field(default=0, ge=0, le=3)
    review: StepReview | None = None
    # o que a etapa recebe (ADR-0038): a saída anterior, a mensagem do usuário ou um texto
    # com {entrada}, {anterior} e {etapa:Nome}
    input: Literal["previous", "original", "template"] = "previous"
    template: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def um_executor(self) -> StepNode:
        if (self.agent_id is None) == (self.team_id is None):
            raise ValueError(f"etapa '{self.name}' precisa de um agente ou de um time")
        if self.input == "template" and not (self.template or "").strip():
            raise ValueError(f"etapa '{self.name}' com entrada por texto precisa do texto")
        return self


STEP_REF = re.compile(r"\{etapa:([^{}]{1,60})\}")


def template_refs(template: str | None) -> list[str]:
    """Nomes das etapas citadas como `{etapa:Nome}` no texto de entrada."""
    return [name.strip() for name in STEP_REF.findall(template or "")]


class ParallelNode(BaseModel):
    type: Literal["parallel"] = "parallel"
    name: _Name
    branches: list[StepNode] = Field(min_length=2, max_length=5)


class RouterRoute(BaseModel):
    rule: WorkflowRule
    step: StepNode


class RouterNode(BaseModel):
    """Vários caminhos por regra (ADR-0038): roda o primeiro que casa, ou o padrão."""

    type: Literal["router"] = "router"
    name: _Name
    routes: list[RouterRoute] = Field(min_length=2, max_length=5)
    default: StepNode | None = None


class ConditionNode(BaseModel):
    type: Literal["condition"] = "condition"
    name: _Name
    rule: WorkflowRule
    steps: list[WorkflowNode] = Field(min_length=1)
    else_steps: list[WorkflowNode] = Field(default_factory=list)


class LoopReview(BaseModel):
    """Pausa ao fim de cada volta, menos a última (ADR-0028).

    Aprovar encerra o laço e segue o workflow; recusar pede outra volta com o comentário.
    """

    message: str = Field(default="", max_length=300)
    # vazio = sem prazo; vencido, o workflow é cancelado
    timeout_hours: int | None = Field(default=None, ge=1, le=168)


class LoopNode(BaseModel):
    type: Literal["loop"] = "loop"
    name: _Name
    steps: list[WorkflowNode] = Field(min_length=1)
    max_iterations: int = Field(default=3, ge=1, le=10)
    # avaliada na saída da última etapa de cada volta; None roda até max_iterations
    until: WorkflowRule | None = None
    review: LoopReview | None = None


WorkflowNode = Annotated[
    StepNode | ParallelNode | ConditionNode | LoopNode | RouterNode, Field(discriminator="type")
]


def _children(node: WorkflowNode) -> list[WorkflowNode]:
    """Nós diretamente dentro do contêiner; etapa simples não tem filhos."""
    if isinstance(node, ParallelNode):
        return list(node.branches)
    if isinstance(node, ConditionNode):
        return [*node.steps, *node.else_steps]
    if isinstance(node, LoopNode):
        return list(node.steps)
    if isinstance(node, RouterNode):
        steps: list[WorkflowNode] = [route.step for route in node.routes]
        return [*steps, node.default] if node.default else steps
    return []


def walk(nodes: list[WorkflowNode], depth: int = 1) -> list[tuple[WorkflowNode, int]]:
    """Todos os nós da árvore em pré-ordem, com o nível (1 é o principal)."""
    visited: list[tuple[WorkflowNode, int]] = []
    for node in nodes:
        visited.append((node, depth))
        visited += walk(_children(node), depth + 1)
    return visited


def step_nodes(nodes: list[WorkflowNode]) -> list[StepNode]:
    """Só as etapas que rodam agente ou time, em qualquer nível."""
    return [node for node, _ in walk(nodes) if isinstance(node, StepNode)]


def _reviews_inside_containers(nodes: list[WorkflowNode]) -> list[str]:
    """Etapas com revisão fora do nível principal.

    No Agno 3.1.8 a revisão de etapa dentro de condição não pausa; em paralelo e laço
    a pausa deixaria o contêiner num estado que o painel não mostra (ADR-0023).
    """
    return [
        node.name
        for node, depth in walk(nodes)
        if depth > 1 and isinstance(node, StepNode) and node.review is not None
    ]


def _loop_review_problems(nodes: list[WorkflowNode]) -> list[str]:
    """Laço com revisão por volta: no nível principal e com uma etapa simples por volta.

    A retomada do Agno 3.1.8 supõe uma etapa por volta; com mais, os resultados voltam
    trocados. Fora do nível principal vale a mesma regra das etapas (ADR-0023).
    """
    problems: list[str] = []
    for node, depth in walk(nodes):
        if not isinstance(node, LoopNode) or node.review is None:
            continue
        if depth > 1:
            problems.append(f"laço '{node.name}' com revisão precisa estar no nível principal")
        elif len(node.steps) != 1 or not isinstance(node.steps[0], StepNode):
            problems.append(f"laço '{node.name}' com revisão por volta precisa de uma etapa só")
    return problems


def early_refs(
    nodes: list[WorkflowNode], available: frozenset[str] = frozenset()
) -> list[tuple[str, str]]:
    """Etapas cujo texto cita outra que ainda não rodou naquele ponto: (etapa, citada).

    Conferido só na escrita: versão já publicada com esse defeito continua carregando.
    """
    problems: list[tuple[str, str]] = []
    for node in nodes:
        if isinstance(node, StepNode):
            problems += [
                (node.name, ref) for ref in template_refs(node.template) if ref not in available
            ]
        elif isinstance(node, LoopNode):
            problems += early_refs(node.steps, available)
        elif isinstance(node, ConditionNode):
            problems += early_refs(node.steps, available)
            problems += early_refs(node.else_steps, available)
        else:
            # ramos do paralelo e caminhos do roteador não veem uns aos outros
            for child in _children(node):
                problems += early_refs([child], available)
        available |= {visited.name for visited, _ in walk([node])}
    return problems


class WorkflowSettings(BaseModel):
    """Seção de workflow do payload. Só existe em config de kind=workflow."""

    steps: list[WorkflowNode] = Field(min_length=1)
    # últimos runs do workflow na mesma sessão levados às etapas (ADR-0038); 0 desliga
    history_runs: int = Field(default=0, ge=0, le=5)

    @model_validator(mode="after")
    def estrutura_valida(self) -> WorkflowSettings:
        """Nomes únicos, profundidade e tamanho limitados, revisão onde o Agno pausa e
        referências do texto de entrada a etapas que existem."""
        nodes = walk(self.steps)
        names = [node.name for node, _ in nodes]
        repeated = sorted({name for name in names if names.count(name) > 1})
        if repeated:
            # o Agno indexa saídas e métricas pelo nome da etapa
            raise ValueError(f"nomes de etapa repetidos: {repeated}")
        if max(depth for _, depth in nodes) > MAX_DEPTH:
            raise ValueError(f"aninhamento de no máximo {MAX_DEPTH} níveis")
        if len(step_nodes(self.steps)) > MAX_STEPS:
            raise ValueError(f"no máximo {MAX_STEPS} etapas")
        nested_reviews = sorted(_reviews_inside_containers(self.steps))
        if nested_reviews:
            raise ValueError(
                f"revisão humana só em etapa do nível principal do workflow: {nested_reviews}"
            )
        problems = _loop_review_problems(self.steps)
        if problems:
            raise ValueError("; ".join(problems))
        known = set(names)
        unknown_refs = sorted(
            {ref for step in step_nodes(self.steps) for ref in template_refs(step.template)} - known
        )
        if unknown_refs:
            raise ValueError(f"o texto de entrada cita etapas que não existem: {unknown_refs}")
        if isinstance(self.steps[-1], ParallelNode):
            # a saída final seria só a do último ramo
            raise ValueError("o workflow não pode terminar num paralelo: adicione uma etapa depois")
        return self


ConditionNode.model_rebuild()
LoopNode.model_rebuild()
WorkflowSettings.model_rebuild()
