"""Simulador da Cloud API do WhatsApp para desenvolvimento (ADR-0070).

Faz os dois lados que faltam sem uma conta na Meta: atende os envios do canal, com os
estados de entrega, e escreve como cliente pelo webhook assinado. Tudo fica na memória
deste processo. As credenciais são fixas e públicas: o serviço só existe no compose de
desenvolvimento, preso a 127.0.0.1.

Formatos conferidos na referência de webhooks da Meta em 2026-12-30.
"""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

logger = logging.getLogger("whatsapp_simulator")

PHONE_NUMBER_ID = "100000000000001"
BUSINESS_ACCOUNT_ID = "200000000000001"
ACCESS_TOKEN = "token-do-simulador"
APP_SECRET = "segredo-do-simulador"
DISPLAY_NUMBER = "+55 11 90000-0000 (simulador)"

API_URL = os.environ.get("SIMULATOR_API_URL", "http://api:8000")
# sem login: o nome conferido impede que outro site chegue aqui trocando o próprio DNS
HOSTS = ["localhost", "127.0.0.1", "whatsapp-simulator"]
WINDOW_S = 24 * 60 * 60
MAX_MESSAGES = 200
MAX_CONTACTS = 1000

TEMPLATE: dict[str, Any] = {
    "id": "300000000000001",
    "name": "pedido_a_caminho",
    "language": "pt_BR",
    "status": "APPROVED",
    "category": "UTILITY",
    "parameter_format": "POSITIONAL",
    "components": [
        {
            "type": "BODY",
            "text": "Olá, {{1}}. Seu pedido {{2}} saiu para entrega.",
            "example": {"body_text": [["Ana", "4421"]]},
        }
    ],
}

# título de cada código que o simulador devolve, como na lista de erros da Meta
ERRORS = {
    100: "Invalid parameter",
    190: "Access token has expired or is invalid",
    131026: "Message undeliverable",
    131047: "Re-engagement message",
    132001: "Template does not exist",
}
UNDELIVERABLE = 131026
WINDOW_CLOSED = 131047

# caminho do webhook, solto ou dentro do endereço inteiro que o painel mostra
_WEBHOOK = re.compile(
    r"(?:https?://[^/?#\s]+)?(/hooks/channels/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})"
)

Phone = Annotated[str, StringConstraints(pattern=r"^\d{8,15}$")]
# read e delivered param nesse estado; failed falha depois de aceita; refused nem é aceita
Outcome = Literal["read", "delivered", "failed", "refused"]


class WebhookInput(BaseModel):
    path: str = Field(max_length=500)
    verify_token: str = Field(max_length=500)


class ContactInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    phone: Phone
    username: str | None = Field(default=None, max_length=35)
    hides_phone: bool = False
    outcome: Outcome = "read"


class ContactChange(BaseModel):
    hides_phone: bool | None = None
    outcome: Outcome | None = None
    # finge que a última mensagem da pessoa já passou de 24 horas
    close_window: bool = False


class TextInput(BaseModel):
    text: str = Field(min_length=1, max_length=4096)


class ReactionInput(BaseModel):
    message_id: str = Field(max_length=200)
    # vazio retira a reação
    emoji: str = Field(max_length=16)


class Contact(ContactInput):
    """Pessoa simulada, com o id por empresa que a Meta manda sempre."""

    bsuid: str
    last_wrote_at: float | None = None
    messages: list[dict[str, Any]] = Field(default_factory=list)

    def keep(self, message: dict[str, Any]) -> None:
        self.messages.append(message)
        del self.messages[:-MAX_MESSAGES]

    def identity(self, prefix: Literal["from", "recipient"]) -> dict[str, str]:
        """Campos que dizem quem é a pessoa; sem o telefone quando ela o esconde."""
        phone_field = "from" if prefix == "from" else "recipient_id"
        fields = {f"{prefix}_user_id": self.bsuid}
        return fields if self.hides_phone else {phone_field: self.phone, **fields}

    def card(self) -> dict[str, Any]:
        """Item de `contacts` no webhook."""
        profile = {"name": self.name}
        if self.username:
            profile["username"] = self.username
        card: dict[str, Any] = {"profile": profile, "user_id": self.bsuid}
        return card if self.hides_phone else {**card, "wa_id": self.phone}

    def window_open(self) -> bool:
        return self.last_wrote_at is not None and time.time() - self.last_wrote_at < WINDOW_S


class CloudError(Exception):
    """Recusa no formato de erro da Graph API."""

    def __init__(self, code: int, details: str, status: int = 400) -> None:
        super().__init__(details)
        self.code, self.details, self.status = code, details, status


def signature(body: bytes) -> str:
    """`X-Hub-Signature-256` do corpo, como a Meta assina."""
    return "sha256=" + hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()


def _message_id() -> str:
    return "wamid.SIM" + secrets.token_hex(12)


def _shown_text(message: dict[str, Any]) -> str:
    """Texto que a pessoa veria no telefone."""
    kind = message.get("type", "text")
    if kind == "text":
        return str((message.get("text") or {}).get("body") or "")
    if kind != "template":
        return f"[{kind}]"
    values = [
        str(parameter.get("text") or "")
        for component in (message.get("template") or {}).get("components") or []
        if str(component.get("type")).lower() == "body"
        for parameter in component.get("parameters") or []
    ]
    text = str(TEMPLATE["components"][0]["text"])
    for position, value in enumerate(values, start=1):
        text = text.replace(f"{{{{{position}}}}}", value)
    return text


class Simulator:
    """Estado do simulador e o que ele manda para a API."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None, step_seconds: float) -> None:
        self.webhook: str | None = None
        self.contacts: dict[str, Contact] = {}
        # o que aconteceu com cada webhook, sem o texto das mensagens
        self.events: deque[str] = deque(maxlen=50)
        # sem redirecionamento: a assinatura só vai para a API
        self.http = httpx.AsyncClient(
            transport=transport, base_url=API_URL, timeout=30, trust_env=False
        )
        self._step_seconds = step_seconds
        self._tasks: set[asyncio.Task[None]] = set()

    def start(self, *values: dict[str, Any]) -> None:
        """Manda os eventos em segundo plano, um depois do outro."""
        task = asyncio.create_task(self._deliver(values))
        # o asyncio só guarda referência fraca da tarefa
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _deliver(self, values: tuple[dict[str, Any], ...]) -> None:
        for value in values:
            await asyncio.sleep(self._step_seconds)
            status = next(iter(value.get("statuses") or []), None)
            if status:
                self._mark(status["id"], status["status"])
            await self._post(value, f"estado {status['status']}" if status else "mensagem")

    async def _post(self, value: dict[str, Any], label: str) -> None:
        if self.webhook is None:
            self.events.append(f"{label}: sem webhook configurado")
            return
        metadata = {"display_phone_number": DISPLAY_NUMBER, "phone_number_id": PHONE_NUMBER_ID}
        change = {
            "field": "messages",
            "value": {"messaging_product": "whatsapp", "metadata": metadata, **value},
        }
        payload = {
            "object": "whatsapp_business_account",
            "entry": [{"id": BUSINESS_ACCOUNT_ID, "changes": [change]}],
        }
        body = json.dumps(payload).encode()
        try:
            response = await self.http.post(
                self.webhook,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Hub-Signature-256": signature(body),
                },
            )
            self.events.append(f"{label}: a API respondeu {response.status_code}")
        except httpx.HTTPError as exc:
            self.events.append(f"{label}: a API não respondeu ({type(exc).__name__})")

    def _mark(self, message_id: str, status: str) -> None:
        for contact in self.contacts.values():
            for message in contact.messages:
                if message["id"] == message_id:
                    message["status"] = status

    def contact(self, bsuid: str) -> Contact:
        if bsuid not in self.contacts:
            raise HTTPException(status_code=404, detail="Contato não encontrado")
        return self.contacts[bsuid]

    def write(self, contact: Contact, kind: str, content: dict[str, Any]) -> None:
        """Mensagem ou reação da pessoa para o número do canal."""
        if self.webhook is None:
            raise HTTPException(status_code=409, detail="Ligue o webhook do canal primeiro")
        contact.last_wrote_at = time.time()
        message = {
            **contact.identity("from"),
            "id": _message_id(),
            "timestamp": str(int(contact.last_wrote_at)),
            "type": kind,
            kind: content,
        }
        if kind == "text":
            contact.keep({"id": message["id"], "side": "customer", "text": content["body"]})
        self.start({"contacts": [contact.card()], "messages": [message]})

    def receive(self, message: dict[str, Any]) -> dict[str, Any]:
        """Envio do canal: aceita, recusa na hora ou aceita e avisa a falha depois."""
        # com os dois campos, a Meta usa o telefone
        target = str(message.get("to") or message.get("recipient") or "")
        if message.get("messaging_product") != "whatsapp" or not target:
            raise CloudError(100, "messaging_product e to ou recipient são obrigatórios")
        is_template = message.get("type") == "template"
        if is_template and (message.get("template") or {}).get("name") != TEMPLATE["name"]:
            raise CloudError(132001, "modelo não existe na conta simulada", status=404)
        contact = self.contacts.get(target) or next(
            (known for known in self.contacts.values() if known.phone == target), None
        )
        if contact is not None and contact.outcome == "refused":
            self.events.append("resposta do canal recusada na hora, como você escolheu")
            raise CloudError(UNDELIVERABLE, "contato configurado para recusar")

        message_id = _message_id()
        answer = {
            "messaging_product": "whatsapp",
            "contacts": [{"input": target}],
            "messages": [{"id": message_id}],
        }
        if contact is None:
            # o canal só escreve a quem existe no WhatsApp; aqui, a quem foi criado na tela
            self.start(self._status(message_id, {"recipient_id": target}, "failed", UNDELIVERABLE))
            return answer
        contact.keep(
            {
                "id": message_id,
                "side": "business",
                "text": _shown_text(message),
                "status": "accepted",
            }
        )
        person = contact.identity("recipient")
        if not is_template and not contact.window_open():
            self.start(self._status(message_id, person, "failed", WINDOW_CLOSED))
            return answer
        path = {
            "read": ("sent", "delivered", "read"),
            "delivered": ("sent", "delivered"),
            "failed": ("sent", "failed"),
        }[contact.outcome]
        self.start(
            *(
                self._status(
                    message_id,
                    person,
                    status,
                    UNDELIVERABLE if status == "failed" else None,
                    contact,
                )
                for status in path
            )
        )
        return answer

    @staticmethod
    def _status(
        message_id: str,
        person: dict[str, str],
        status: str,
        error: int | None = None,
        contact: Contact | None = None,
    ) -> dict[str, Any]:
        """Evento de estado; o de falha vai sem `contacts`, como no da Meta."""
        event: dict[str, Any] = {
            "id": message_id,
            "status": status,
            "timestamp": str(int(time.time())),
            **person,
        }
        if error is not None:
            title = ERRORS[error]
            event["errors"] = [
                {
                    "code": error,
                    "title": title,
                    "message": title,
                    "error_data": {"details": "simulado"},
                }
            ]
            return {"statuses": [event]}
        return {"contacts": [contact.card()] if contact else [], "statuses": [event]}


def create_app(
    transport: httpx.AsyncBaseTransport | None = None, step_seconds: float = 1.0
) -> FastAPI:
    """App do simulador; `step_seconds` é a pausa entre um evento e o seguinte."""
    simulator = Simulator(transport, step_seconds)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        await simulator.http.aclose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)

    @app.exception_handler(CloudError)
    async def cloud_error(_request: Request, exc: CloudError) -> JSONResponse:
        title = ERRORS[exc.code]
        error = {
            "message": f"(#{exc.code}) {title}",
            "type": "OAuthException",
            "code": exc.code,
            "error_data": {"messaging_product": "whatsapp", "details": exc.details},
            "fbtrace_id": "simulado",
        }
        return JSONResponse({"error": error}, status_code=exc.status)

    # --- tela e comandos da pessoa simulada ---

    @app.get("/")
    async def page() -> FileResponse:
        return FileResponse(Path(__file__).with_name("page.html"), media_type="text/html")

    @app.get("/simulator/state")
    async def state() -> dict[str, Any]:
        return {
            "credentials": {
                "access_token": ACCESS_TOKEN,
                "phone_number_id": PHONE_NUMBER_ID,
                "app_secret": APP_SECRET,
                "business_account_id": BUSINESS_ACCOUNT_ID,
            },
            "webhook": simulator.webhook,
            "contacts": [
                {**contact.model_dump(), "window_open": contact.window_open()}
                for contact in simulator.contacts.values()
            ],
            "events": list(simulator.events),
        }

    @app.put("/simulator/webhook")
    async def set_webhook(body: WebhookInput) -> dict[str, str]:
        """Liga o webhook depois da verificação, como o painel de desenvolvedor da Meta."""
        found = _WEBHOOK.fullmatch(body.path.strip())
        if found is None:
            raise HTTPException(
                status_code=422, detail="Cole o endereço do webhook que o canal mostra"
            )
        challenge = secrets.token_hex(8)
        try:
            response = await simulator.http.get(
                found[1],
                params={
                    "hub.mode": "subscribe",
                    "hub.verify_token": body.verify_token,
                    "hub.challenge": challenge,
                },
            )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502, detail=f"A API não respondeu ({type(exc).__name__})"
            ) from exc
        if response.status_code != 200 or response.text != challenge:
            raise HTTPException(
                status_code=422,
                detail=f"A API recusou a verificação ({response.status_code}). Confira se o "
                "canal está ligado e o token de verificação",
            )
        simulator.webhook = found[1]
        return {"webhook": simulator.webhook}

    @app.post("/simulator/contacts", status_code=201)
    async def add_contact(body: ContactInput) -> Contact:
        if any(known.phone == body.phone for known in simulator.contacts.values()):
            raise HTTPException(status_code=409, detail="Já existe um contato com esse telefone")
        if len(simulator.contacts) >= MAX_CONTACTS:
            raise HTTPException(status_code=409, detail="Limite de contatos do simulador")
        bsuid = f"BR.{secrets.randbelow(10**20):020d}"
        contact = Contact(**body.model_dump(), bsuid=bsuid)
        simulator.contacts[bsuid] = contact
        return contact

    @app.patch("/simulator/contacts/{bsuid}")
    async def change_contact(bsuid: str, body: ContactChange) -> Contact:
        contact = simulator.contact(bsuid)
        if body.hides_phone is not None:
            contact.hides_phone = body.hides_phone
        if body.outcome is not None:
            contact.outcome = body.outcome
        if body.close_window:
            contact.last_wrote_at = time.time() - WINDOW_S - 1
        return contact

    @app.post("/simulator/contacts/{bsuid}/messages", status_code=202)
    async def write_text(bsuid: str, body: TextInput) -> None:
        simulator.write(simulator.contact(bsuid), "text", {"body": body.text})

    @app.post("/simulator/contacts/{bsuid}/reactions", status_code=202)
    async def react(bsuid: str, body: ReactionInput) -> None:
        reaction = {"message_id": body.message_id}
        if body.emoji:
            reaction["emoji"] = body.emoji
        simulator.write(simulator.contact(bsuid), "reaction", reaction)

    # --- o que a Cloud API responde ---

    def authorize(request: Request) -> None:
        if request.headers.get("Authorization") != f"Bearer {ACCESS_TOKEN}":
            raise CloudError(190, "token diferente do que o simulador mostra", status=401)

    @app.get("/v{version}/{node_id}")
    async def read_number(version: str, node_id: str, request: Request) -> dict[str, str]:
        authorize(request)
        if node_id != PHONE_NUMBER_ID:
            raise CloudError(100, "número não existe na conta simulada")
        return {"id": PHONE_NUMBER_ID, "display_phone_number": DISPLAY_NUMBER}

    @app.get("/v{version}/{node_id}/message_templates")
    async def list_templates(version: str, node_id: str, request: Request) -> dict[str, Any]:
        authorize(request)
        if node_id != BUSINESS_ACCOUNT_ID:
            raise CloudError(100, "conta não existe no simulador")
        name = request.query_params.get("name")
        return {"data": [TEMPLATE] if name in (None, TEMPLATE["name"]) else []}

    @app.post("/v{version}/{node_id}/messages")
    async def send_message(
        version: str, node_id: str, message: dict[str, Any], request: Request
    ) -> dict[str, Any]:
        authorize(request)
        if node_id != PHONE_NUMBER_ID:
            raise CloudError(100, "número não existe na conta simulada")
        return simulator.receive(message)

    return app


app = create_app()
