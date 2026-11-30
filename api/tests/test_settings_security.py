import pytest
from pydantic import ValidationError

from app.settings import Settings


def test_configuracao_nao_mostra_segredos_ao_ser_formatada() -> None:
    marker = "valor-sintetico-de-teste"
    settings = Settings(
        _env_file=None,
        database_url=marker,
        jwt_public_key="chave-pública",
        jwt_private_key=marker,
        redis_url=marker,
        mcp_secrets_key=marker,
        mcp_secrets_previous_key=marker,
        oidc_client_secret=marker,
        voyage_api_key=marker,
    )
    assert settings.jwt_private_key == marker
    assert all(marker not in formatted for formatted in (str(settings), repr(settings)))


def test_erro_de_configuracao_nao_mostra_o_valor_recebido() -> None:
    marker = "valor-inválido-sintético"
    with pytest.raises(ValidationError) as exc:
        Settings(
            _env_file=None,
            database_url="postgresql://test",
            jwt_private_key="privada-de-teste",
            jwt_public_key="pública-de-teste",
            db_pool_size=marker,
        )
    assert "db_pool_size" in str(exc.value)
    assert marker not in str(exc.value)
