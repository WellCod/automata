from collections.abc import Generator, Sequence
from functools import lru_cache
from typing import Annotated, Any

from agno.db.postgres import PostgresDb
from fastapi import Depends
from sqlalchemy import ColumnElement, Engine, cast, create_engine, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.settings import get_settings


def get_db() -> PostgresDb:
    # o engine da API: com db_url cada chamada abria um pool novo, nunca descartado (Fase 44)
    return PostgresDb(db_engine=get_engine())


@lru_cache(maxsize=1)
def _build_engine(db_url: str) -> Engine:
    settings = get_settings()
    # o padrão (5 + 10) era menor que os executores que usam o banco (Fase 44)
    return create_engine(
        db_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
    )


def one_of(
    column: ColumnElement[Any] | InstrumentedAttribute[Any], values: Sequence[Any]
) -> ColumnElement[bool]:
    """Coluna com um dos valores, para lista sem teto.

    O `in_` gasta um parâmetro por valor, e o Postgres recusa o comando acima de 65535. Aqui
    a lista inteira vai como um array só.
    """
    return column == func.any(cast(list(values), ARRAY(column.type)))


def get_engine() -> Engine:
    return _build_engine(get_settings().database_url)


def get_session() -> Generator[Session]:
    with Session(get_engine()) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
