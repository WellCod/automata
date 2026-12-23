from dataclasses import asdict
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from app.agents.capabilities import all_capabilities
from app.agents.shutdowns import is_retired, shutdown_of
from app.authz import Scope, require_scopes
from app.channels.audio import TRANSCRIPTION_PRICES
from app.db import SessionDep
from app.instance_budget import models_in_use
from app.knowledge.rerank import CROSS_ENCODER_PRICES
from app.pricing import missing_prices, price_source, prices

router = APIRouter(
    prefix="/api/v1/models",
    tags=["models"],
    dependencies=[Depends(require_scopes(Scope.CONFIGS_READ))],
)


@router.get("/prices")
def list_prices(response: Response) -> dict[str, dict[str, float]]:
    """Dólar por milhão de tokens, com os ajustes de MODEL_PRICES (ADR-0021)."""
    response.headers["Cache-Control"] = "private, max-age=300"
    return {
        model_id: {"input": price.input, "output": price.output}
        for model_id, price in prices().items()
    }


class ModelShutdown(BaseModel):
    shutdown_on: date
    successor: str
    # já passou da data: o provedor recusa a chamada
    retired: bool


@router.get("/shutdowns", response_model=dict[str, ModelShutdown])
def list_shutdowns() -> dict[str, ModelShutdown]:
    """Modelos com data de desligamento no provedor, e o substituto que ele indica (ADR-0068)."""
    return {
        model_id: ModelShutdown(
            shutdown_on=shutdown.shutdown_on,
            successor=shutdown.successor,
            retired=is_retired(model_id),
        )
        for model_id in all_capabilities()
        if (shutdown := shutdown_of(model_id)) is not None
    }


class ModelPriceRow(BaseModel):
    model_id: str
    # dólar por milhão de tokens; vazio sem preço
    input: float | None
    output: float | None
    source: Literal["table", "extra_models", "model_prices"] | None
    # sem preço válido, o custo do run fica vazio e o orçamento com bloqueio recusa o modelo
    priced: bool
    # publicado em algum agente ou time, ou com consumo neste mês
    in_use: bool


@router.get("/price-table", response_model=list[ModelPriceRow])
def list_price_table(session: SessionDep) -> list[ModelPriceRow]:
    """Preço que o custo estimado usa em cada modelo, com os que estão em uso sem preço."""
    table = prices()
    # cobrados por minuto ou por busca: têm preço próprio, e aqui pareceriam sem preço
    in_use = models_in_use(session) - {*TRANSCRIPTION_PRICES, *CROSS_ENCODER_PRICES}
    model_ids = sorted({*all_capabilities(), *table, *in_use})
    unpriced = set(missing_prices(tuple(model_ids)))
    return [
        ModelPriceRow(
            model_id=model_id,
            input=table[model_id].input if model_id not in unpriced else None,
            output=table[model_id].output if model_id not in unpriced else None,
            source=price_source(model_id),
            priced=model_id not in unpriced,
            in_use=model_id in in_use,
        )
        for model_id in model_ids
    ]


@router.get("/capabilities")
def list_capabilities(response: Response) -> dict[str, dict[str, bool]]:
    """O que cada modelo aceita; muda só com deploy, por isso o cache longo e público."""
    response.headers["Cache-Control"] = "public, max-age=86400"
    return {model_id: asdict(capabilities) for model_id, capabilities in all_capabilities().items()}


@router.get("/availability")
def list_availability() -> dict[str, bool]:
    """Modelo com a chave do provedor no ambiente (UX-03): sem ela o run falha na hora."""
    from app.agents.models_map import has_provider_key

    return {model_id: has_provider_key(model_id) for model_id in all_capabilities()}
