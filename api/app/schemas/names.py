"""Nome dos cadastros: a coluna tem 255 posições, e passar disso virava erro interno."""

from typing import Annotated

from pydantic import AfterValidator, Field
from pydantic_core import PydanticCustomError

MAX_NAME_LENGTH = 255
NAME_TOO_LONG = "O nome pode ter no máximo 255 caracteres."


def _check_length(name: str) -> str:
    if len(name) > MAX_NAME_LENGTH:
        # o `max_length` do pydantic responderia em inglês, e o painel mostra a mensagem
        raise PydanticCustomError("name_too_long", NAME_TOO_LONG)
    return name


ResourceName = Annotated[
    str, AfterValidator(_check_length), Field(json_schema_extra={"maxLength": MAX_NAME_LENGTH})
]
