"""Consumo dos membros de um time, somado ao run do time (ADR-0011).

O Agno guarda as métricas de cada membro em `TeamRunOutput.member_responses`, mas não
as soma nas métricas do run do time, só nas da sessão. E no stream a saída final vem da
sessão gravada, que por padrão (`store_member_responses=False`) nem guarda os membros.
Gravando só `output.metrics`, o run do time contava o líder e deixava os membros de fora
do custo, do orçamento e do analytics.

Cada membro anota o próprio consumo aqui num gancho de saída, que o Agno chama com
stream e sem, e o tracking do time soma o que foi anotado ao gravar o run.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from agno.run.agent import RunOutput

from app.billing_source import BillingCosts, merge_billing_costs
from app.pricing import billing_costs, run_cost


@dataclass(frozen=True)
class MemberTotals:
    """Consumo somado dos membros que responderam no run."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    # vazio quando nenhum modelo dos membros tem preço na tabela
    cost: float | None = None
    billing_costs: BillingCosts = field(default_factory=dict)


@dataclass
class MemberUsage:
    """Consumo dos membros de um run do time.

    O time é montado por request, então o coletor é de um run só, como o `BlockLog`.
    Cada run de membro é anotado pelo próprio id: um mesmo membro chamado duas vezes
    conta duas vezes, e o mesmo run não conta em dobro.
    """

    # id do run do membro → (métricas do run, modelo configurado do membro)
    member_runs: dict[str, tuple[Any, str]] = field(default_factory=dict)
    # id do run do membro → (id do config, nome), para mostrar o gasto de cada um
    member_names: dict[str, tuple[str, str]] = field(default_factory=dict)

    def hook(
        self, member_model_id: str, member_id: str = "", member_name: str = ""
    ) -> Callable[[RunOutput], Awaitable[None]]:
        """Gancho de saída para o membro; precisa vir antes dos que podem barrar a saída."""

        # o Agno passa ao gancho os argumentos pelo nome: o parâmetro tem que ser `run_output`
        async def record_member_usage(run_output: RunOutput) -> None:
            if run_output.metrics is not None and run_output.run_id:
                self.member_runs[run_output.run_id] = (run_output.metrics, member_model_id)
                self.member_names[run_output.run_id] = (member_id, member_name)

        return record_member_usage

    def totals(self) -> MemberTotals:
        """Tokens somados e custo de cada membro pelo modelo dele, como no run do agente."""
        input_tokens = output_tokens = total_tokens = 0
        cost: float | None = None
        by_source: BillingCosts = {}
        for metrics, member_model_id in self.member_runs.values():
            input_tokens += int(getattr(metrics, "input_tokens", 0) or 0)
            output_tokens += int(getattr(metrics, "output_tokens", 0) or 0)
            total_tokens += int(getattr(metrics, "total_tokens", 0) or 0)
            member_cost = run_cost(metrics, member_model_id)
            merge_billing_costs(by_source, billing_costs(metrics, member_model_id, member_cost))
            if member_cost is not None:
                cost = (cost or 0.0) + member_cost
        return MemberTotals(input_tokens, output_tokens, total_tokens, cost, by_source)

    def by_member(self) -> list[dict[str, Any]]:
        """Consumo de cada membro, na ordem em que entrou; o membro chamado duas vezes soma."""
        shares: dict[str, dict[str, Any]] = {}
        for run_id, (metrics, member_model_id) in self.member_runs.items():
            member_id, member_name = self.member_names.get(run_id, ("", ""))
            share = shares.setdefault(member_id, empty_share(member_id, member_name))
            share["runs"] += 1
            for name in TOKEN_FIELDS:
                share[name] += int(getattr(metrics, name, 0) or 0)
            share["cost"] = add_costs(share["cost"], run_cost(metrics, member_model_id))
        return list(shares.values())

    def clear(self) -> None:
        self.member_runs.clear()
        self.member_names.clear()


TOKEN_FIELDS = ("input_tokens", "output_tokens", "total_tokens")


def empty_share(member_id: str, member_name: str) -> dict[str, Any]:
    """Consumo zerado de um membro, no formato gravado em `agent_run.member_usage`."""
    return {
        "agent_id": member_id,
        "name": member_name,
        "runs": 0,
        **dict.fromkeys(TOKEN_FIELDS, 0),
        "cost": None,
    }


def merge_shares(
    before: list[dict[str, Any]] | None, after: list[dict[str, Any]] | None
) -> list[dict[str, Any]] | None:
    """Soma por membro o que o run gastou antes da pausa e depois da retomada."""
    merged: dict[str, dict[str, Any]] = {}
    for share in [*(before or []), *(after or [])]:
        total = merged.setdefault(share["agent_id"], empty_share(share["agent_id"], share["name"]))
        total["runs"] += share["runs"]
        for name in TOKEN_FIELDS:
            total[name] += share[name]
        total["cost"] = add_costs(total["cost"], share["cost"])
    return list(merged.values()) or None


def add_costs(leader_cost: float | None, members_cost: float | None) -> float | None:
    """Soma os custos conhecidos; vazio só quando nenhum dos dois tem preço."""
    if leader_cost is None and members_cost is None:
        return None
    return (leader_cost or 0.0) + (members_cost or 0.0)
