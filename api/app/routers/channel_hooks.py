"""Webhook público de cada canal (ADR-0044), no app externo, fora do JWT.

Sem a assinatura do provedor, nada além do canal é lido do banco. A mensagem é gravada
antes do 200 e respondida em segundo plano: o provedor reenvia o que falha ou demora.
"""

import hmac
import json
import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.channels import providers, reactions, service
from app.db import get_engine
from app.models.channel import Channel
from app.proxy import client_network, known_client_ip
from app.secrets import decrypt_json

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/hooks/channels", tags=["channel-hooks"])

MAX_BODY = 256 * 1024
# por IP, antes de tocar no banco: assinatura errada também custa uma consulta
PER_IP_LIMIT = 300


def _not_found() -> HTTPException:
    """Mesma resposta para canal inexistente, desligado ou de outro tipo: não revela qual."""
    return HTTPException(status_code=404, detail="Canal não encontrado")


def _channel(channel_id: UUID) -> tuple[str, dict[str, str]] | None:
    """Tipo e credencial do canal ligado; roda em thread porque a sessão é síncrona."""
    with Session(get_engine()) as session:
        channel = session.get(Channel, channel_id)
        # o chat do site não tem provedor que assine: a entrada dele é outra (ADR-0060)
        if channel is None or not channel.enabled or channel.kind == "web":
            return None
        return channel.kind, decrypt_json(channel.credentials_encrypted)


async def _body(request: Request) -> bytes:
    """Lê o corpo em pedaços e para no teto, sem carregar um corpo gigante inteiro."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY:
            raise HTTPException(status_code=413, detail="Corpo grande demais")
        chunks.append(chunk)
    return b"".join(chunks)


async def _limit_ip(request: Request) -> None:
    # sem o IP real todos os provedores cairiam num balde só; a assinatura segura o resto
    ip = known_client_ip(request)
    if ip is not None:
        await run_in_threadpool(
            request.app.state.rate_limiter.check,
            f"channel-hook:{client_network(ip)}",
            limit=PER_IP_LIMIT,
        )


@router.get("/{channel_id}", response_class=PlainTextResponse)
async def verify(channel_id: UUID, request: Request) -> Response:
    """Verificação do webhook do WhatsApp: devolve o `hub.challenge` com o token certo."""
    await _limit_ip(request)
    channel_info = await run_in_threadpool(_channel, channel_id)
    if channel_info is None or channel_info[0] != "whatsapp":
        raise _not_found()
    _, credentials = channel_info
    params = request.query_params
    token = params.get("hub.verify_token", "")
    # comparação em tempo constante: o token de verificação é um segredo do canal
    if params.get("hub.mode") != "subscribe" or not hmac.compare_digest(
        token.encode("utf-8", "replace"), credentials["verify_token"].encode()
    ):
        raise HTTPException(status_code=403, detail="Token de verificação não confere")
    return PlainTextResponse(params.get("hub.challenge", ""))


@router.post("/{channel_id}")
async def receive(channel_id: UUID, request: Request, background: BackgroundTasks) -> Response:
    """Confere a assinatura, grava a mensagem e responde 200 antes de rodar o agente."""
    await _limit_ip(request)
    # o corpo cru é o que o provedor assinou: ler antes de qualquer parse
    body = await _body(request)
    channel_info = await run_in_threadpool(_channel, channel_id)
    if channel_info is None:
        raise _not_found()
    kind, credentials = channel_info
    if kind == "whatsapp":
        signature_ok = providers.whatsapp_signature_ok(
            credentials, body, request.headers.get("x-hub-signature-256")
        )
    else:
        signature_ok = providers.slack_signature_ok(
            credentials,
            body,
            request.headers.get("x-slack-request-timestamp"),
            request.headers.get("x-slack-signature"),
        )
    if not signature_ok:
        logger.warning("canal: assinatura recusada", extra={"channel_id": str(channel_id)})
        raise HTTPException(status_code=401, detail="Assinatura inválida")
    try:
        payload: Any = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Corpo não é JSON") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Corpo não é JSON")
    # o Slack confere a URL do evento devolvendo o challenge, uma vez no cadastro
    if kind == "slack" and payload.get("type") == "url_verification":
        return JSONResponse({"challenge": payload.get("challenge", "")})
    if kind == "whatsapp":
        number = credentials["phone_number_id"]
        messages = providers.whatsapp_messages(payload, number)
        failures = providers.whatsapp_failures(payload, number)
        if failures:
            await run_in_threadpool(service.mark_undelivered, channel_id, failures)
        rated = providers.whatsapp_reactions(payload, number)
    else:
        messages = providers.slack_messages(payload)
        rated = providers.slack_reactions(payload)
    if rated:
        # só grava a avaliação: não passa pelo agente nem responde nada
        await run_in_threadpool(reactions.apply, channel_id, rated)
    if messages:
        # gravada antes do 200: depois dele o provedor não manda de novo, e uma queda
        # neste intervalo perderia a mensagem
        accepted = await run_in_threadpool(service.accept, channel_id, messages)
        background.add_task(service.process, channel_id, accepted, request.app.state.rate_limiter)
    return JSONResponse({"ok": True})
