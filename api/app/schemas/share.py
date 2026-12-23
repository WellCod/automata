"""Contratos do link de teste (ADR-0059): a tela de quem edita e a página do visitante."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.feedback import MAX_COMMENT_CHARS, Rating, Reason

MAX_DAYS = 30
MAX_MESSAGE_CHARS = 8000

LinkStatus = Literal["active", "expired", "revoked", "exhausted"]


class ShareLinkInput(BaseModel):
    version_id: UUID
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    expires_in_days: int = Field(default=7, ge=1, le=MAX_DAYS)
    max_messages: int = Field(default=50, ge=1, le=1000)
    max_cost_usd: float = Field(default=1, ge=0.01, le=100)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    # nomes das ferramentas que alteram dados, aceitas uma a uma na tela de criação
    accepted_tools: list[str] = Field(default_factory=list, max_length=500)


class ShareLinkPreview(BaseModel):
    # alteram dados de verdade e rodam pelo link: a criação exige o aceite
    writes: list[str]
    # pedem aprovação: não existem para o visitante
    removed: list[str]
    # motivo de a versão não poder ter link
    problem: str | None


class ShareLinkResponse(BaseModel):
    id: UUID
    title: str
    version_id: UUID
    version_number: int
    status: LinkStatus
    has_password: bool
    max_messages: int
    messages_used: int
    max_cost_usd: float
    spent_usd: float
    visitors: int
    comments: int
    accepted_tools: list[str]
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None


class ShareLinkCreated(ShareLinkResponse):
    # endereço com o segredo no fragmento; só existe nesta resposta
    link: str


class ShareComment(BaseModel):
    rating: Rating
    reason: Reason | None
    comment: str | None


class ShareTurnResponse(BaseModel):
    id: UUID
    run_id: str | None
    # id do visitante nos pedidos do titular; vazio depois da retenção ou da exclusão
    visitor: str | None
    status: str
    message: str | None
    answer: str | None
    feedback: ShareComment | None
    # agente e time com a conversa guardada; run de workflow ainda não vira caso
    can_become_case: bool
    created_at: datetime


class ShareTurnPage(BaseModel):
    turns: list[ShareTurnResponse]
    # passe em `before` para os anteriores
    next_before: UUID | None


class VisitorOpenInput(BaseModel):
    secret: str = Field(min_length=1, max_length=200)
    password: str | None = Field(default=None, max_length=128)


class VisitorMessageInput(BaseModel):
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE_CHARS)
    ]


class VisitorFeedbackInput(BaseModel):
    rating: Rating
    reason: Reason | None = None
    comment: str | None = Field(default=None, max_length=MAX_COMMENT_CHARS)


class VisitorReply(BaseModel):
    run_id: str
    status: Literal["answered", "blocked", "failed"]
    text: str


class VisitorTurn(VisitorReply):
    message: str
    feedback: ShareComment | None


class VisitorConversation(BaseModel):
    title: str
    # o visitante informa este código para pedir a cópia ou a exclusão da conversa
    code: str
    expires_at: datetime
    messages_left: int
    turns: list[VisitorTurn]


class VisitorOpened(VisitorConversation):
    # o painel troca por um cookie httpOnly antes de responder ao navegador
    credential: str
