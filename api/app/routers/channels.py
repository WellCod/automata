"""Cadastro dos canais de conversa (ADR-0044). Só owner: a credencial fala pela empresa."""

import logging
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.agents.models_map import demo_replay
from app.audit import note
from app.authz import Scope, require_scopes
from app.budget import budget_model_ids
from app.channels import audio, providers, templates
from app.db import SessionDep
from app.evals.real_tools import payloads
from app.models.channel import (
    DEFAULT_EXIT_KEYWORDS,
    DEFAULT_HANDOFF_KEYWORDS,
    DEFAULT_HANDOFF_MESSAGE,
    DEFAULT_WELCOME_MESSAGE,
    Channel,
)
from app.models.config import AgentConfig
from app.pricing import missing_prices
from app.repositories.config import ConfigRepository
from app.schemas.budget import PersonLimit, person_limit
from app.schemas.config import ConfigPayload
from app.schemas.widget import IdentityKey, WebSettings
from app.secrets import SecretsKeyMissing, decrypt_json, encrypt_json
from app.services.config import confirmation_in_steps
from app.widget.visitors import allowed_origins, end_identified, new_identity_key

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/channels",
    tags=["channels"],
    dependencies=[Depends(require_scopes(Scope.CHANNELS_ADMIN))],
)

Kind = Literal["whatsapp", "slack", "web"]


def _keywords(keywords: list[str]) -> list[str]:
    """Normaliza as palavras-chave (sem espaço, minúsculas) e recusa repetidas."""
    cleaned = [keyword.strip().lower() for keyword in keywords if keyword.strip()]
    if len(set(cleaned)) != len(cleaned):
        raise ValueError("palavra repetida")
    return cleaned


# id numérico da conta; vazio apaga
AccountId = Annotated[str, Field(pattern=r"^\d{5,32}$")]


class ChannelInput(BaseModel):
    kind: Kind
    name: str = Field(min_length=1, max_length=80)
    config_id: UUID
    # vazia no chat do site, que não tem provedor
    credentials: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True
    handoff_enabled: bool = True
    handoff_keywords: list[str] = Field(
        default_factory=lambda: list(DEFAULT_HANDOFF_KEYWORDS), max_length=10
    )
    handoff_message: str = Field(default=DEFAULT_HANDOFF_MESSAGE, min_length=1, max_length=500)
    welcome_message: str = Field(default=DEFAULT_WELCOME_MESSAGE, max_length=1000)
    exit_keywords: list[str] = Field(
        default_factory=lambda: list(DEFAULT_EXIT_KEYWORDS), max_length=10
    )
    # teto mensal em dólar de cada remetente; ausente no PUT mantém o atual, null remove
    person_monthly_usd: PersonLimit = None
    # modelo que transcreve o áudio do WhatsApp; ausente ou null é desligado (ADR-0061)
    transcription_model: str | None = None
    # conta do WhatsApp Business, de onde saem os modelos de mensagem; não é segredo
    business_account_id: AccountId | None = None
    # obrigatório no chat do site, com endereços, limites e teto; recusado nos outros (ADR-0060)
    web_settings: WebSettings | None = None

    _kw = field_validator("handoff_keywords", "exit_keywords")(_keywords)


class ChannelUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    config_id: UUID
    enabled: bool
    handoff_enabled: bool
    handoff_keywords: list[str] = Field(max_length=10)
    handoff_message: str = Field(min_length=1, max_length=500)
    welcome_message: str = Field(default=DEFAULT_WELCOME_MESSAGE, max_length=1000)
    exit_keywords: list[str] = Field(
        default_factory=lambda: list(DEFAULT_EXIT_KEYWORDS), max_length=10
    )
    # teto mensal em dólar de cada remetente; ausente no PUT mantém o atual, null remove
    person_monthly_usd: PersonLimit = None
    # ausentes no PUT mantêm o atual; null desliga a transcrição ou apaga a conta
    transcription_model: str | None = None
    business_account_id: AccountId | None = None
    # ausente ou null mantém as opções atuais do chat do site
    web_settings: WebSettings | None = None
    # vazio mantém a credencial atual; preenchido troca os campos enviados
    credentials: dict[str, str] | None = None

    _kw = field_validator("handoff_keywords", "exit_keywords")(_keywords)


class ChannelResponse(BaseModel):
    id: UUID
    kind: str
    name: str
    config_id: UUID
    config_name: str | None
    enabled: bool
    handoff_enabled: bool
    handoff_keywords: list[str]
    handoff_message: str
    welcome_message: str
    exit_keywords: list[str]
    person_monthly_usd: float | None = None
    transcription_model: str | None = None
    business_account_id: str | None = None
    # avisos sobre o agente ligado (ex.: tool com confirmação, que no canal vira atendente)
    warnings: list[str] = []
    web_settings: WebSettings | None = None
    # caminho que o provedor chama, vazio no chat do site; a credencial nunca volta
    webhook_path: str
    credential_fields: list[str]
    created_at: datetime


class TranscriptionModel(BaseModel):
    id: str
    usd_per_minute: float


class ChannelTest(BaseModel):
    ok: bool
    detail: str


def _person_limit_usd(channel: Channel) -> float | None:
    limit_usd = channel.person_monthly_usd
    return float(limit_usd) if limit_usd is not None else None


def _audited(channel: Channel) -> dict[str, object]:
    """O que muda gasto ou manda voz a outro provedor, para a trilha."""
    return {
        "person_monthly_usd": _person_limit_usd(channel),
        "transcription_model": channel.transcription_model,
        # quem pode abrir o chat do site e quanto ele pode gastar
        **({"web_settings": channel.web_settings} if channel.web_settings else {}),
    }


def _response(channel: Channel, config_name: str | None) -> ChannelResponse:
    """Resposta do canal com só os nomes dos campos da credencial, nunca os valores."""
    return ChannelResponse(
        id=channel.id,
        kind=channel.kind,
        name=channel.name,
        config_id=channel.config_id,
        config_name=config_name,
        enabled=channel.enabled,
        handoff_enabled=channel.handoff_enabled,
        handoff_keywords=list(channel.handoff_keywords),
        handoff_message=channel.handoff_message,
        welcome_message=channel.welcome_message,
        exit_keywords=list(channel.exit_keywords),
        person_monthly_usd=_person_limit_usd(channel),
        transcription_model=channel.transcription_model,
        business_account_id=channel.business_account_id,
        web_settings=WebSettings.model_validate(channel.web_settings)
        if channel.web_settings
        else None,
        webhook_path="" if channel.kind == "web" else f"/hooks/channels/{channel.id}",
        credential_fields=sorted(decrypt_json(channel.credentials_encrypted)),
        created_at=channel.created_at,
    )


def _check_credentials(kind: str, credentials: dict[str, str]) -> dict[str, str]:
    """Fica só com os campos que o provedor usa, sem vazios, e exige todos eles."""
    needed = providers.CREDENTIAL_FIELDS[kind]
    cleaned = {
        field: value.strip()
        for field, value in credentials.items()
        if field in needed and value.strip()
    }
    missing = [field for field in needed if field not in cleaned]
    if missing:
        raise HTTPException(status_code=422, detail=f"Faltam na credencial: {', '.join(missing)}")
    if any(len(value) > 2000 for value in cleaned.values()):
        raise HTTPException(status_code=422, detail="Credencial grande demais")
    return cleaned


def _whatsapp_options(
    kind: str, transcription_model: str | None, business_account_id: str | None
) -> None:
    """Transcrição e conta do WhatsApp Business só valem no WhatsApp, e com modelo oferecido."""
    if kind != "whatsapp" and (transcription_model or business_account_id):
        raise HTTPException(status_code=422, detail="Áudio e modelos são só do WhatsApp")
    if transcription_model and transcription_model not in audio.available_models():
        raise HTTPException(
            status_code=422,
            detail="Modelo de transcrição indisponível. Confira a OPENAI_API_KEY da API",
        )


def _web_options(
    session: SessionDep, kind: str, settings: WebSettings | None, config: AgentConfig
) -> None:
    """Opções do chat do site: obrigatórias nele, recusadas nos outros canais.

    Modelo sem preço também é recusado: o gasto entraria como zero e o teto nunca valeria.
    """
    if kind != "web":
        if settings is not None:
            raise HTTPException(status_code=422, detail="Estas opções são só do chat do site")
        return
    if settings is None:
        raise HTTPException(
            status_code=422,
            detail="Informe os endereços do site, os limites de mensagens e o teto de custo",
        )
    refused = sorted(set(settings.origins) - set(allowed_origins(settings)))
    if refused:
        raise HTTPException(
            status_code=422,
            detail=f"Endereço local só vale em desenvolvimento: {', '.join(refused)}",
        )
    version = config.current_version
    if version is None or demo_replay():
        return
    payload = ConfigPayload.model_validate(version.payload)
    missing = missing_prices(budget_model_ids(*payloads(session, payload)))
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Modelo sem preço cadastrado, o teto não valeria: {', '.join(missing)}",
        )


def _seal(credentials: dict[str, str]) -> str:
    """Cifra a credencial; sem a chave de segredos configurada, 422 em vez de 500."""
    try:
        return encrypt_json(credentials)
    except SecretsKeyMissing as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _config_or_422(session: SessionDep, config_id: UUID) -> AgentConfig:
    """Canal só liga config com versão publicada: o rascunho não atende cliente.

    Workflow com ferramenta sob confirmação também não: ninguém teria onde aprovar.
    """
    config = ConfigRepository(session).get_config_to_link(config_id)
    if config is None:
        raise HTTPException(status_code=422, detail="Escolha um agente, time ou workflow")
    if config.archived_at is not None:
        raise HTTPException(status_code=422, detail="Este agente está arquivado")
    current = config.current_version
    if current is None:
        raise HTTPException(status_code=422, detail="Publique o agente antes de ligar um canal")
    if config.kind == "workflow" and (problem := confirmation_in_steps(session, current)):
        raise HTTPException(status_code=422, detail=f"Este workflow não atende canal: {problem}")
    return config


def _with_warnings(
    response: ChannelResponse, session: SessionDep, config: AgentConfig
) -> ChannelResponse:
    """Tool com confirmação humana pausa o run, e no canal não há quem aprove (LLM-12)."""
    from app.models.config import AgentConfigVersion

    version = session.get(AgentConfigVersion, config.current_version_id)
    if version is None:
        return response
    payload = ConfigPayload.model_validate(version.payload)
    # a revisão só existe no nível principal, em etapa ou em laço
    nodes = payload.workflow.steps if payload.workflow is not None else []
    if any(getattr(node, "review", None) is not None for node in nodes):
        response.warnings.append(
            "O workflow tem revisão humana. Quem escreve recebe um aviso de que a resposta"
            " depende de uma conferência, e a resposta sai depois da decisão em Aprovações."
        )
    if any(binding.require_confirmation for binding in payload.mcp_servers):
        response.warnings.append(
            "O agente tem tool com confirmação humana. No canal o run pausa e a conversa"
            " passa para um atendente; a tool só roda depois da aprovação na página Aprovações."
        )
    return response


def _channel_or_404(session: SessionDep, channel_id: UUID) -> Channel:
    channel = session.get(Channel, channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Canal não encontrado")
    return channel


def _actor(request: Request) -> str:
    """Quem fez a escrita; "panel" quando a requisição não traz usuário."""
    return str(getattr(request.state, "user_id", None) or "panel")


@router.get("", response_model=list[ChannelResponse])
def list_channels(session: SessionDep) -> list[ChannelResponse]:
    rows = session.execute(
        select(Channel, AgentConfig.name)
        .join(AgentConfig, AgentConfig.id == Channel.config_id)
        .order_by(Channel.created_at)
    ).all()
    return [_response(channel, name) for channel, name in rows]


@router.get("/transcription-models", response_model=list[TranscriptionModel])
def list_transcription_models() -> list[TranscriptionModel]:
    """Modelos de transcrição com chave configurada; lista vazia quando não há nenhum."""
    return [
        TranscriptionModel(id=model, usd_per_minute=audio.TRANSCRIPTION_PRICES[model])
        for model in audio.available_models()
    ]


@router.post("", response_model=ChannelResponse, status_code=201)
def create_channel(body: ChannelInput, request: Request, session: SessionDep) -> ChannelResponse:
    config = _config_or_422(session, body.config_id)
    credentials = _check_credentials(body.kind, body.credentials)
    _whatsapp_options(body.kind, body.transcription_model, body.business_account_id)
    _web_options(session, body.kind, body.web_settings, config)
    channel = Channel(
        kind=body.kind,
        name=body.name.strip(),
        config_id=config.id,
        enabled=body.enabled,
        credentials_encrypted=_seal(credentials),
        handoff_enabled=body.handoff_enabled,
        handoff_keywords=body.handoff_keywords,
        handoff_message=body.handoff_message,
        welcome_message=body.welcome_message.strip(),
        exit_keywords=body.exit_keywords,
        person_monthly_usd=person_limit(body.person_monthly_usd),
        transcription_model=body.transcription_model,
        business_account_id=body.business_account_id,
        web_settings=body.web_settings.model_dump() if body.web_settings else None,
        created_by=_actor(request),
    )
    session.add(channel)
    note(request, after=_audited(channel))
    session.commit()
    session.refresh(channel)
    return _with_warnings(_response(channel, config.name), session, config)


@router.put("/{channel_id}", response_model=ChannelResponse)
def update_channel(
    channel_id: UUID, body: ChannelUpdate, session: SessionDep, request: Request
) -> ChannelResponse:
    channel = _channel_or_404(session, channel_id)
    before = _audited(channel)
    config = _config_or_422(session, body.config_id)
    if body.credentials and channel.kind == "web":
        raise HTTPException(status_code=422, detail="O chat do site não tem credencial")
    if body.credentials:
        # troca só os campos enviados e mantém os outros da credencial atual
        merged = {**decrypt_json(channel.credentials_encrypted), **body.credentials}
        channel.credentials_encrypted = _seal(_check_credentials(channel.kind, merged))
    channel.name = body.name.strip()
    channel.config_id = config.id
    channel.enabled = body.enabled
    channel.handoff_enabled = body.handoff_enabled
    channel.handoff_keywords = body.handoff_keywords
    channel.handoff_message = body.handoff_message
    channel.welcome_message = body.welcome_message.strip()
    channel.exit_keywords = body.exit_keywords
    if "person_monthly_usd" in body.model_fields_set:
        channel.person_monthly_usd = person_limit(body.person_monthly_usd)
    given = body.model_fields_set
    # o modelo já ligado passa mesmo sem a chave: o owner precisa poder salvar o resto
    changed_model = (
        body.transcription_model
        if body.transcription_model != channel.transcription_model
        else None
    )
    _whatsapp_options(channel.kind, changed_model, body.business_account_id)
    if "transcription_model" in given:
        channel.transcription_model = body.transcription_model
    if "business_account_id" in given:
        channel.business_account_id = body.business_account_id
    if channel.kind == "web" or body.web_settings is not None:
        # conferido mesmo sem mudar as opções: o agente ligado pode ter mudado
        current = WebSettings.model_validate(channel.web_settings) if channel.web_settings else None
        web_settings = body.web_settings or current
        _web_options(session, channel.kind, web_settings, config)
        channel.web_settings = web_settings.model_dump() if web_settings else None
    note(request, before=before, after=_audited(channel))
    session.commit()
    session.refresh(channel)
    return _with_warnings(_response(channel, config.name), session, config)


@router.delete("/{channel_id}", status_code=204)
def delete_channel(channel_id: UUID, session: SessionDep) -> Response:
    session.delete(_channel_or_404(session, channel_id))
    session.commit()
    return Response(status_code=204)


def _site_channel_to_change_key(session: SessionDep, channel_id: UUID) -> Channel:
    """Canal do site com a linha presa: nenhuma sessão abre com a chave que está saindo."""
    channel = _channel_or_404(session, channel_id)
    # sem travar quem só referencia o canal, como a gravação de mensagens
    session.refresh(channel, with_for_update={"key_share": True})
    if channel.kind != "web":
        raise HTTPException(status_code=409, detail="Só o chat do site identifica pessoas assim")
    return channel


@router.post("/{channel_id}/identity-key", response_model=IdentityKey)
def create_identity_key(channel_id: UUID, request: Request, session: SessionDep) -> IdentityKey:
    """Cria ou troca a chave com que o servidor do site assina o id da pessoa (ADR-0060).

    A anterior para de valer na hora, e quem entrou com ela precisa entrar de novo.
    """
    channel = _site_channel_to_change_key(session, channel_id)
    try:
        key = new_identity_key(channel)
    except SecretsKeyMissing as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    end_identified(session, channel_id)
    note(request, identity_key="trocada")
    session.commit()
    return IdentityKey(identity_key=key)


@router.delete("/{channel_id}/identity-key", status_code=204)
def delete_identity_key(channel_id: UUID, request: Request, session: SessionDep) -> Response:
    """Desliga a identificação: o chat do site volta a ter só visitantes anônimos."""
    channel = _site_channel_to_change_key(session, channel_id)
    channel.credentials_encrypted = _seal({})
    end_identified(session, channel_id)
    note(request, identity_key="removida")
    session.commit()
    return Response(status_code=204)


@router.post("/{channel_id}/test", response_model=ChannelTest)
def test_channel(channel_id: UUID, session: SessionDep) -> ChannelTest:
    """Confere a credencial no provedor sem mandar mensagem a ninguém."""
    channel = _channel_or_404(session, channel_id)
    if channel.kind == "web":
        return ChannelTest(
            ok=channel.enabled,
            detail="Ligado. Confira abrindo o chat em um dos endereços liberados"
            if channel.enabled
            else "O canal está desligado",
        )
    credentials = decrypt_json(channel.credentials_encrypted)
    try:
        with providers._http() as client:
            if channel.kind == "whatsapp":
                # leitura do número na Graph API: falha se o token não vale para ele
                graph_response = client.get(
                    f"{providers.graph_url()}/{credentials['phone_number_id']}",
                    params={"fields": "display_phone_number"},
                    headers={"Authorization": f"Bearer {credentials['access_token']}"},
                )
                if graph_response.status_code != 200:
                    return ChannelTest(
                        ok=False, detail=f"Meta recusou ({graph_response.status_code})"
                    )
                number = graph_response.json().get("display_phone_number", "")
                detail = f"Número {number}".strip()
                if channel.business_account_id is None:
                    return ChannelTest(ok=True, detail=detail)
                try:
                    templates.fetch(credentials, channel.business_account_id, max_pages=1)
                except templates.TemplatesUnavailable as exc:
                    return ChannelTest(ok=False, detail=f"{detail}. {exc}")
                return ChannelTest(ok=True, detail=f"{detail}. Modelos de mensagem liberados")
            # o Slack responde 200 com ok=false para token inválido
            slack_response = client.post(
                f"{providers.SLACK_URL}/auth.test",
                headers={"Authorization": f"Bearer {credentials['bot_token']}"},
            )
            slack_reply = slack_response.json() if slack_response.status_code < 500 else {}
            if not slack_reply.get("ok"):
                return ChannelTest(
                    ok=False,
                    detail=f"Slack recusou: {slack_reply.get('error', slack_response.status_code)}",
                )
            return ChannelTest(ok=True, detail=f"Workspace {slack_reply.get('team', '')}".strip())
    except (httpx.HTTPError, ValueError) as exc:
        return ChannelTest(ok=False, detail=f"Sem resposta do provedor: {exc.__class__.__name__}")
