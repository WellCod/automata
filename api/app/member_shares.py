"""Parte de cada membro no consumo de um run de time, gravada em `agent_run.member_usage`.

Fora de `app.agents` porque o repositório de runs também usa, e os agentes importam o
repositório: dentro do pacote, a importação dava a volta.
"""

from typing import Any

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
