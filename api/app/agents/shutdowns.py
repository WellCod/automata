"""Modelos que o provedor já desligou ou vai desligar (ADR-0068).

O id continua na matriz, para a versão salva abrir no editor e o histórico ter preço. O
painel não oferece o desligado, e a página da instância avisa de quem ainda o usa.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime

from app.agents.extra_models import extra_models


@dataclass(frozen=True)
class Shutdown:
    # último dia informado pelo provedor: a partir dele o run falha
    shutdown_on: date
    # substituto indicado pelo provedor
    successor: str


# https://developers.openai.com/api/docs/deprecations, lida em 2026-12-23
SHUTDOWNS: dict[str, Shutdown] = {
    "o3-mini": Shutdown(date(2026, 10, 23), "gpt-6-luna"),
    "o3": Shutdown(date(2026, 12, 11), "gpt-6.2-sol"),
    "gpt-4o": Shutdown(date(2027, 1, 14), "gpt-6-luna"),
    "gpt-4o-mini": Shutdown(date(2027, 1, 14), "gpt-6-luna"),
}


def shutdown_of(model_id: str) -> Shutdown | None:
    """Data e substituto; o mesmo id no EXTRA_MODELS é outro endpoint, com prazo próprio."""
    return None if model_id in extra_models() else SHUTDOWNS.get(model_id)


def is_retired(model_id: str, today: date | None = None) -> bool:
    shutdown = shutdown_of(model_id)
    return shutdown is not None and shutdown.shutdown_on <= (today or datetime.now(UTC).date())
