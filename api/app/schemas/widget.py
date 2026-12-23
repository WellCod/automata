"""Chat do site (ADR-0060): configuração do canal e o que a página do visitante lê e manda."""

import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.feedback import Rating

MAX_ORIGINS = 20
MAX_MESSAGE_CHARS = 4000

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HTTPS_ORIGIN = re.compile(rf"https://{_LABEL}(?:\.{_LABEL})*(?::[1-9][0-9]{{0,4}})?")
# só para desenvolver; fora de APP_ENV=development o cadastro e a página recusam
LOCAL_ORIGIN = re.compile(r"http://(?:localhost|127\.0\.0\.1)(?::[1-9][0-9]{0,4})?")

Position = Literal["right", "left"]


def check_origin(value: str) -> str:
    """Origem como o navegador a escreve: esquema, host e porta, sem caminho nem curinga."""
    origin = value.strip().lower()
    if not (_HTTPS_ORIGIN.fullmatch(origin) or LOCAL_ORIGIN.fullmatch(origin)):
        raise ValueError(
            "use o endereço exato do site, como https://www.exemplo.com, sem barra no fim, "
            "caminho nem curinga; domínio com acento vai no formato xn--"
        )
    # o navegador omite a porta padrão: com ela escrita, a origem nunca bateria
    if re.fullmatch(r"https://[^:]+:443|http://[^:]+:80", origin):
        raise ValueError("tire a porta padrão do endereço do site")
    return origin


class WebSettings(BaseModel):
    """Opções do canal `web`. Limites e teto não têm padrão: quem cria precisa escolher."""

    model_config = ConfigDict(extra="forbid")

    origins: list[str] = Field(min_length=1, max_length=MAX_ORIGINS)
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    color: str = Field(default="#1d4ed8", pattern=r"^#[0-9a-fA-F]{6}$")
    position: Position = "right"
    # primeira fala mostrada na página; não chama o modelo nem entra na conversa
    greeting: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    monthly_usd: float = Field(ge=0.01, le=1_000_000)
    daily_messages_per_visitor: int = Field(ge=1, le=1_000)
    daily_messages: int = Field(ge=1, le=100_000)

    @field_validator("origins")
    @classmethod
    def _origins(cls, origins: list[str]) -> list[str]:
        cleaned = [check_origin(origin) for origin in origins]
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("endereço de site repetido")
        return cleaned


def text_color(background: str) -> str:
    """Preto ou branco, o que contrasta mais com a cor escolhida.

    Um dos dois sempre passa de 4,5:1 (WCAG AA), então nenhuma cor deixa o botão ilegível.
    """

    def linear(channel: int) -> float:
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else float(((value + 0.055) / 1.055) ** 2.4)

    red, green, blue = (linear(int(background[i : i + 2], 16)) for i in (1, 3, 5))
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    contrast_with_white = 1.05 / (luminance + 0.05)
    contrast_with_black = (luminance + 0.05) / 0.05
    return "#ffffff" if contrast_with_white >= contrast_with_black else "#000000"


class IdentityKey(BaseModel):
    # só nesta resposta: depois ela fica cifrada e não volta
    identity_key: str


class WidgetFrameInput(BaseModel):
    # origem do site que abriu a página, lida pelo painel no Referer
    origin: str = Field(max_length=300)


class WidgetFrame(BaseModel):
    title: str
    color: str
    text_color: str
    position: Position
    # sites que podem enquadrar a página
    origins: list[str]
    # prova, para abrir a sessão, de que a página foi aberta num site liberado
    ticket: str


class WidgetSessionInput(BaseModel):
    ticket: str = Field(max_length=2000)
    # id da pessoa assinado pelo servidor do site; ausente, a conversa é anônima
    identity: str | None = Field(default=None, max_length=1000)


class WidgetMessage(BaseModel):
    id: UUID
    author: Literal["visitor", "assistant", "attendant", "system"]
    text: str
    created_at: datetime
    can_rate: bool
    rating: Rating | None


class WidgetConversation(BaseModel):
    # o visitante informa este código para pedir a cópia ou a exclusão da conversa
    code: str
    identified: bool
    greeting: str
    # bot | human | closed
    status: str
    # o agente ainda vai responder a última mensagem
    waiting: bool
    messages: list[WidgetMessage]


class WidgetOpened(WidgetConversation):
    credential: str


class WidgetMessageInput(BaseModel):
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE_CHARS)
    ]
    # a página gera um por mensagem: o reenvio depois de uma falha de rede não duplica
    client_id: UUID


class WidgetSent(BaseModel):
    # a mensagem era a palavra de saída: a conversa e os dados estão sendo apagados
    ended: bool


class WidgetFeedbackInput(BaseModel):
    rating: Rating
