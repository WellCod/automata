import os
from collections.abc import Iterator

import pytest

# O tracing do Agno instala um TracerProvider global, uma vez por processo, preso
# ao banco do primeiro app criado; depois disso os spans dos testes seguintes vão
# para um container já derrubado. Na suíte fica desligado: o teste real de spans
# roda num subprocesso (tests/test_traces.py).
os.environ.setdefault("TRACING_ENABLED", "false")
# O laço das suítes agendadas sobe junto com o app; os testes chamam o poll_once direto
os.environ.setdefault("EVAL_SCHEDULER_ENABLED", "false")


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.settings import get_settings

    for name in ("DATABASE_URL", "JWT_PRIVATE_KEY", "JWT_PUBLIC_KEY"):
        if name not in os.environ:
            monkeypatch.setenv(name, "fixture")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def revocation_db_available(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simula as consultas de revogação em testes isolados de assinatura e escopo."""
    from app import integrations

    monkeypatch.setattr(integrations, "_load_revoked", set)
    monkeypatch.setattr(integrations, "_load_cutoffs", dict)
    monkeypatch.setattr(integrations, "_load_users", set)
    monkeypatch.setattr(integrations, "_load_integration_access", integrations.IntegrationAccess)


@pytest.fixture
def subject_lock_free(monkeypatch: pytest.MonkeyPatch) -> None:
    """Trava do titular sempre livre, para rodar um agente sem banco.

    A trava de verdade é exercitada em `test_titular_auditoria.py`.
    """
    from app import run_guard

    monkeypatch.setattr(run_guard, "_enter", lambda _subjects: True)
    monkeypatch.setattr(run_guard._locks, "release", lambda _subjects: None)
