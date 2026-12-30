"""Modelos de mensagem da conta do WhatsApp Business: leitura, conferência e envio (ADR-0061).

O modelo é lido da Meta a cada envio, então o que vale é a definição e a aprovação de agora.
Só a rota de quem atende chama o envio: o agente não tem caminho até aqui.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.channels import providers, window
from app.models.channel import ChannelConversation, ChannelMessage

FIELDS = "name,language,status,category,components,parameter_format"
PAGE_SIZE = 100
MAX_PAGES = 10
MAX_PAGE_BYTES = 4 * 1024 * 1024
# limites da Meta para o texto do componente, conferidos já com as variáveis no lugar
MAX_CHARS = {"header": 60, "body": 1024}
# envio que ficou sem desfecho: o processo caiu no meio
SENDING = "sending"
SENDING_EXPIRES = timedelta(minutes=2)

_VARIABLE = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")
_NAME = re.compile(r"[A-Za-z0-9_]{1,64}")
# a Meta recusa variável com quebra de linha, tabulação ou mais de quatro espaços seguidos
_FORBIDDEN = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]| {5,}")
# botões que não pedem nada no envio; URL só quando não tem variável
_PLAIN_BUTTONS = frozenset({"QUICK_REPLY", "PHONE_NUMBER", "URL"})

Part = Literal["header", "body"]


class TemplatesUnavailable(RuntimeError):
    """A Meta não devolveu os modelos; a mensagem é um motivo legível."""


class InvalidValues(ValueError):
    """As variáveis não servem para o modelo."""


class SendRefused(RuntimeError):
    """A conversa não pode receber este envio agora."""


@dataclass(frozen=True)
class Variable:
    """`key` é única no modelo: cabeçalho e corpo têm, cada um, a própria variável 1."""

    key: str
    part: Part
    name: str
    example: str | None


@dataclass(frozen=True)
class Template:
    name: str
    language: str
    category: str
    named: bool
    header: str | None
    body: str
    footer: str | None
    buttons: tuple[str, ...]
    variables: tuple[Variable, ...]
    # por que não dá para enviar por aqui; None quando dá
    unsupported: str | None


def _read_page(creds: dict[str, str], account_id: str, params: dict[str, str]) -> dict[str, Any]:
    """Uma página da Graph API, com teto de bytes conferido enquanto chega."""
    content = bytearray()
    try:
        with (
            providers._http() as client,
            client.stream(
                "GET",
                f"{providers.graph_url()}/{account_id}/message_templates",
                params=params,
                headers={"Authorization": f"Bearer {creds['access_token']}"},
            ) as response,
        ):
            if response.status_code != 200:
                raise TemplatesUnavailable(
                    f"A Meta recusou a leitura dos modelos ({response.status_code}). Confira o ID "
                    "da conta e se o token tem a permissão whatsapp_business_management"
                )
            for chunk in response.iter_bytes():
                content += chunk
                if len(content) > MAX_PAGE_BYTES:
                    raise TemplatesUnavailable("A lista de modelos da Meta é grande demais")
        page = json.loads(content)
    except (httpx.HTTPError, ValueError) as exc:
        raise TemplatesUnavailable(
            f"A Meta não respondeu com os modelos: {type(exc).__name__}"
        ) from exc
    if not isinstance(page, dict):
        raise TemplatesUnavailable("A Meta não respondeu com os modelos")
    return page


def fetch(
    creds: dict[str, str], account_id: str, *, name: str | None = None, max_pages: int = MAX_PAGES
) -> tuple[list[Template], bool]:
    """Modelos aprovados da conta; True quando a lista foi cortada no teto de páginas.

    A página seguinte é pedida pelo cursor. O endereço pronto que a Meta manda em `next` não
    é usado: o token do canal só vai para onde nós escrevemos.
    """
    params = {"fields": FIELDS, "limit": str(PAGE_SIZE)}
    if name is not None:
        params["name"] = name
    found: list[Template] = []
    for _ in range(max_pages):
        page = _read_page(creds, account_id, params)
        for raw in page.get("data") or []:
            # a referência não documenta filtro por situação, então ele é feito aqui
            if isinstance(raw, dict) and raw.get("status") == "APPROVED":
                parsed = _parse(raw)
                if parsed is not None:
                    found.append(parsed)
        paging = page.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after")
        if not paging.get("next") or not after:
            return found, False
        params["after"] = str(after)
    return found, True


def _parse(raw: dict[str, Any]) -> Template | None:
    """Definição da Meta reduzida ao que a tela mostra e o envio precisa.

    O que não sabemos preencher vira `unsupported`, inclusive componente que ainda não existia
    quando isto foi escrito: o atendente vê o modelo e o motivo, em vez de uma falha no envio.
    """
    name, language = raw.get("name"), raw.get("language")
    if not name or not language:
        return None
    named = str(raw.get("parameter_format") or "").upper() == "NAMED"
    texts: dict[Part, str] = {}
    variables: list[Variable] = []
    footer: str | None = None
    buttons: list[str] = []
    problem = None
    if raw.get("category") == "AUTHENTICATION":
        problem = "modelo de código de acesso"
    for component in raw.get("components") or []:
        kind = str(component.get("type") or "").upper()
        text = str(component.get("text") or "")
        if kind == "HEADER" and str(component.get("format") or "").upper() != "TEXT":
            problem = problem or "cabeçalho com mídia ou localização"
        elif kind in ("HEADER", "BODY"):
            part: Part = "header" if kind == "HEADER" else "body"
            texts[part] = text
            found = _variables(part, text, named, component.get("example"))
            if found is None:
                problem = problem or "variáveis fora do formato conhecido"
            else:
                variables += found
        elif kind == "FOOTER":
            footer = text or None
        elif kind == "BUTTONS":
            for button in component.get("buttons") or []:
                button_kind = str(button.get("type") or "").upper()
                buttons.append(str(button.get("text") or button_kind))
                if button_kind not in _PLAIN_BUTTONS or "{{" in str(button.get("url") or ""):
                    problem = problem or "botão que pede um valor no envio"
        else:
            problem = problem or f"componente {kind.lower() or 'desconhecido'}"
    if not texts.get("body"):
        problem = problem or "modelo sem texto"
    return Template(
        name=str(name),
        language=str(language),
        category=str(raw.get("category") or ""),
        named=named,
        header=texts.get("header") or None,
        body=texts.get("body", ""),
        footer=footer,
        buttons=tuple(buttons),
        variables=tuple(variables),
        unsupported=problem,
    )


def _variables(part: Part, text: str, named: bool, example: Any) -> list[Variable] | None:
    """Variáveis do texto na ordem do envio; None quando fogem do formato que conhecemos."""
    names = list(dict.fromkeys(_VARIABLE.findall(text)))
    if not named:
        # posicional: a Meta espera 1..n sem buraco, na ordem dos números
        if sorted(names) != sorted(str(number) for number in range(1, len(names) + 1)):
            return None
        names.sort(key=int)
    elif not all(_NAME.fullmatch(name) for name in names):
        return None
    examples = _examples(part, names, named, example if isinstance(example, dict) else {})
    return [Variable(f"{part}:{name}", part, name, examples.get(name)) for name in names]


def _examples(part: Part, names: list[str], named: bool, example: dict[str, Any]) -> dict[str, str]:
    """Exemplo de cada variável, quando a Meta manda; serve só de dica no campo."""
    if named:
        rows = example.get(f"{part}_text_named_params") or []
        return {
            str(row.get("param_name")): str(row.get("example"))
            for row in rows
            if isinstance(row, dict) and row.get("example")
        }
    values = example.get(f"{part}_text") or []
    # no corpo vem uma lista por conjunto de exemplos; no cabeçalho, os valores direto
    if values and isinstance(values[0], list):
        values = values[0]
    return {name: str(value) for name, value in zip(names, values, strict=False)}


def find(templates: list[Template], name: str, language: str) -> Template | None:
    """O modelo exato: a Meta pode devolver outros nomes parecidos e outros idiomas."""
    return next(
        (item for item in templates if (item.name, item.language) == (name, language)), None
    )


def _fill(text: str, part: Part, values: Mapping[str, str]) -> str:
    # numa passada só: um valor com "{{2}}" sai como texto
    return _VARIABLE.sub(lambda match: values[f"{part}:{match.group(1)}"], text)


def fill(template: Template, values: Mapping[str, str]) -> tuple[dict[str, Any], str]:
    """Objeto `template` da Cloud API e o texto que a pessoa vai ler, já conferidos.

    A conferência é contra a definição lida agora da Meta, e não contra o que a tela mostrou.
    """
    if template.unsupported:
        raise InvalidValues(f"Este modelo não pode ser enviado por aqui: {template.unsupported}")
    expected = {variable.key for variable in template.variables}
    if set(values) != expected:
        raise InvalidValues(
            f"O modelo pede {len(expected)} variáveis, e as recebidas não são as dele. "
            "Escolha o modelo de novo"
        )
    clean = {key: value.strip() for key, value in values.items()}
    for variable in template.variables:
        if not clean[variable.key]:
            raise InvalidValues(f"Preencha a variável {variable.name}")
        if _FORBIDDEN.search(clean[variable.key]):
            raise InvalidValues(
                f"A variável {variable.name} não aceita quebra de linha, tabulação nem mais de "
                "quatro espaços seguidos"
            )
    header = _fill(template.header, "header", clean) if template.header else None
    body = _fill(template.body, "body", clean)
    for label, part, text in (("cabeçalho", "header", header), ("texto", "body", body)):
        if text is not None and len(text) > MAX_CHARS[part]:
            raise InvalidValues(
                f"O {label} passa de {MAX_CHARS[part]} caracteres com as variáveis preenchidas"
            )
    components: list[dict[str, Any]] = []
    for part in ("header", "body"):
        parameters = [
            {
                "type": "text",
                **({"parameter_name": variable.name} if template.named else {}),
                "text": clean[variable.key],
            }
            for variable in template.variables
            if variable.part == part
        ]
        if parameters:
            components.append({"type": part, "parameters": parameters})
    message: dict[str, Any] = {
        "name": template.name,
        "language": {"code": template.language},
        **({"components": components} if components else {}),
    }
    return message, "\n\n".join(piece for piece in (header, body, template.footer) if piece)


def asked_to_leave(session: Session, conversation_id: UUID) -> bool:
    """A última coisa que a pessoa disse foi a palavra de saída.

    A saída apaga a conversa. Se a exclusão falhou, ela continua aqui, e mandar um modelo
    seria procurar quem pediu para não ser mais procurado.
    """
    message = window.last_inbound(session, conversation_id)
    return message is not None and (message.meta or {}).get("command") == "exit"


def claim(
    session: Session,
    conversation: ChannelConversation,
    *,
    request_id: UUID,
    author: str,
    template: Template,
    text: str,
) -> UUID | None:
    """Reserva o envio com a conversa travada por quem chama; None quando ele já foi feito.

    O mesmo `request_id` só volta a sair se a Meta recusou da primeira vez. Sem resposta dela,
    a mensagem pode ter chegado, e repetir é decisão de quem atende.
    """
    message = session.scalar(
        select(ChannelMessage).where(
            ChannelMessage.conversation_id == conversation.id,
            ChannelMessage.request_id == request_id,
        )
    )
    now = datetime.now(UTC)
    if message is not None:
        in_progress = message.status == SENDING and message.created_at > now - SENDING_EXPIRES
        if (message.status == "sent" or in_progress) and message.text == text:
            return None
        if message.status != "failed" or (message.meta or {}).get("unconfirmed"):
            raise SendRefused(
                "Este envio já foi feito e pode ter chegado. Confira a conversa e, para mandar "
                "outro, escolha o modelo de novo"
            )
    else:
        message = ChannelMessage(
            channel_id=conversation.channel_id,
            conversation_id=conversation.id,
            direction="out",
            request_id=request_id,
        )
        session.add(message)
    message.author = author
    message.text = text
    message.status = SENDING
    message.error = None
    message.meta = {"template": {"name": template.name, "language": template.language}}
    message.created_at = now
    conversation.last_message_at = now
    session.commit()
    return message.id


def finish(
    session: Session, message_id: UUID, external_id: str | None, error: providers.SendError | None
) -> None:
    """Grava o desfecho do envio na mensagem reservada."""
    message = session.get(ChannelMessage, message_id, with_for_update=True)
    if message is None:
        return
    if error is None:
        message.status = "sent"
        message.external_id = f"out:{external_id}" if external_id else None
    else:
        message.status = "failed"
        message.error = str(error)
        if error.unconfirmed:
            message.meta = {**(message.meta or {}), "unconfirmed": True}
    session.commit()
