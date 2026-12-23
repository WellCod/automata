"""Linter de delegação: o que atrapalha o líder a escolher o membro certo."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.linter.delegation import MemberText, lint_delegation
from app.schemas.config import ConfigPayload
from tests.test_alerts import _agent, client, db_url  # noqa: F401

BILLING = MemberText("Cobrança", "Consulta boletos vencidos e negocia o pagamento")
SHIPPING = MemberText("Entrega", "Acompanha o pedido despachado até a casa do cliente")


def _codes(members: list[MemberText], objective: str = "") -> list[str]:
    payload = ConfigPayload.model_validate(
        {
            "model_id": "gpt-4o",
            "instructions": {"objective": objective},
            "team": {"members": [{"agent_id": str(uuid4())}]},
        }
    )
    return [warning.code for warning in lint_delegation(payload, members)]


def test_time_bem_descrito_nao_tem_aviso() -> None:
    assert _codes([BILLING, SHIPPING]) == []
    assert _codes([BILLING, SHIPPING], "Boleto vai para cobranca e pedido para ENTREGA.") == []


@pytest.mark.parametrize("description", ["", "  ", "Cobrança", "cobranca."])
def test_membro_sem_descricao_util(description: str) -> None:
    assert _codes([MemberText("Cobrança", description), SHIPPING]) == ["member-without-description"]


def test_dois_sem_descricao_nao_contam_como_iguais() -> None:
    members = [MemberText("A", ""), MemberText("B", "")]
    assert _codes(members) == ["member-without-description"] * 2


def test_descricao_igual_e_parecida() -> None:
    same = MemberText("Financeiro", "consulta  boletos vencidos e negocia o PAGAMENTO")
    assert _codes([BILLING, same]) == ["member-same-description"]
    similar = MemberText("Financeiro", "Negocia o pagamento e consulta boletos vencidos hoje")
    assert _codes([BILLING, similar]) == ["member-similar-description"]
    # assunto em comum não basta
    other = MemberText("Fiscal", "Emite nota fiscal e consulta impostos de boletos pagos")
    assert _codes([BILLING, other]) == []
    # poucas palavras não dizem o bastante para comparar
    assert _codes([MemberText("A", "Atende vendas"), MemberText("B", "Atende vendas B2B")]) == []


def test_nome_repetido() -> None:
    assert _codes([BILLING, MemberText("cobranca", SHIPPING.description)]) == [
        "member-repeated-name"
    ]


def test_membro_fora_das_instrucoes_so_quando_outro_e_citado() -> None:
    assert _codes([BILLING, SHIPPING], "Atenda bem o cliente.") == []
    assert _codes([BILLING, SHIPPING], "Boleto vai para Cobrança.") == ["member-not-mentioned"]
    # nome dentro de outra palavra não é citação
    assert _codes([BILLING, SHIPPING], "Boleto vai para Cobrança; entregas atrasam.") == [
        "member-not-mentioned"
    ]


def test_rota_le_nome_e_descricao_da_versao_dos_membros(client: TestClient) -> None:  # noqa: F811
    # os dois com a mesma descrição, "x"
    members = [_agent(client, "Cobrança"), _agent(client, "Entrega")]
    warnings = client.post(
        "/api/v1/linter",
        json={
            "model_id": "gpt-4o",
            "instructions": {"objective": "Boleto vai para Cobrança."},
            # membro que não existe não derruba o linter
            "team": {"members": [{"agent_id": agent} for agent in (*members, str(uuid4()))]},
        },
    )
    found = warnings.raise_for_status().json()
    assert [warning["code"] for warning in found] == [
        "member-same-description",
        "member-not-mentioned",
    ]
    assert "'Entrega'" in found[1]["message"]
    assert {warning["section"] for warning in found} == {"team"}
