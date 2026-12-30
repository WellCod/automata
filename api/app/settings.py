import re
from functools import lru_cache
from typing import Literal, Self

from pydantic import AnyHttpUrl, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", hide_input_in_errors=True
    )

    database_url: str = Field(repr=False)
    jwt_private_key: str = Field(repr=False)
    jwt_public_key: str
    # Chave pública da troca anterior: tokens assinados com ela continuam valendo até vencer
    # (ADR-0026). A emissão usa sempre a atual
    jwt_previous_public_key: str | None = None
    log_level: str = "INFO"
    # "development" liga /docs, /redoc e /openapi.json; qualquer outro valor os desliga
    app_env: str = "production"
    demo_replay: bool = False
    redis_url: str | None = Field(default=None, repr=False)
    # pool do SQLAlchemy por processo; multiplique pelas réplicas e compare com o
    # max_connections do Postgres
    db_pool_size: int = 10
    db_max_overflow: int = 20
    # ingestão no worker separado (ADR-0039): a API só grava o job em ingest_job
    ingest_worker: bool = False
    # IPs ou CIDRs de proxies cujo X-Forwarded-For é confiável (separados por vírgula).
    # Vazio: o header é ignorado e vale o IP da conexão.
    trusted_proxies: str = ""
    # Chave Fernet que cifra os segredos em repouso: MCP, webhooks, alertas e conectores (ADR-0010)
    mcp_secrets_key: str | None = Field(default=None, repr=False)
    # Chave Fernet anterior, só decifra durante a rotação (ADR-0026)
    mcp_secrets_previous_key: str | None = Field(default=None, repr=False)
    # Hosts liberados da checagem de rede interna (separados por vírgula)
    mcp_allowed_hosts: str = ""
    # Origem do simulador da Cloud API (ADR-0070); vazia fala com a Meta. Só em desenvolvimento
    whatsapp_api_url: str = ""
    # URL pública da API, usada para montar o endereço do /mcp nas integrações
    public_base_url: str | None = None
    # OAuth do servidor /mcp. Qualquer configuração do provedor ativa o modo exclusivo.
    mcp_oauth_issuer: str = ""
    mcp_oauth_jwks_url: str = ""
    mcp_oauth_base_url: str = ""
    mcp_oauth_client_scopes: dict[str, list[str]] = Field(default_factory=dict)
    mcp_oauth_max_token_seconds: int = Field(default=300, ge=1, le=900)
    # prazo da resposta ao titular (LGPD, art. 19, II); o aviso sai 2 dias antes (ADR-0036)
    data_subject_deadline_days: int = 15
    # trilha de auditoria (ADR-0041)
    audit_retention_days: int = 365
    # modelos além da matriz fixa (ARQ-02); lido também direto do ambiente em
    # app/agents/extra_models.py, para valer sem banco nos scripts
    extra_models: str = ""
    # cotação para mostrar custo em reais no painel (UX-08); 0 mostra só dólar
    brl_per_usd: float = Field(default=0.0, ge=0)
    # marca da instância no login e no menu (COM-12)
    app_name: str = "automata"
    app_logo_url: str = ""
    # limites do plano contratado (COM-06); 0 = sem limite
    plan_max_configs: int = Field(default=0, ge=0)
    plan_max_users: int = Field(default=0, ge=0)
    # runs por minuto por quem chama, nas rotas de run e no /mcp (LLM-05); 0 desliga
    run_rate_limit_per_minute: int = Field(default=60, ge=0)
    # orçamento mensal com bloqueio que todo token de integração novo ganha; 0 não cria
    default_integration_budget_usd: float = Field(default=50.0, ge=0)
    # mensagens por dia por pessoa num canal, além das 20 por minuto
    channel_daily_limit_per_sender: int = Field(default=200, ge=0)
    # respostas de canal ao mesmo tempo em cada processo; o resto espera na fila (ADR-0051)
    channel_max_concurrent: int = Field(default=8, ge=1, le=64)
    # endereço do painel, o mesmo PUBLIC_URL do web: link de recuperação de senha
    public_url: str = ""
    # conversas, runs, traces e mensagens de canal (ADR-0045); 0 desliga
    conversation_retention_days: int = Field(default=0, ge=0)
    # login por SSO (ADR-0042); sem issuer, client_id e redirect, o botão não aparece
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = Field(default="", repr=False)
    oidc_redirect_uri: str = ""
    oidc_label: str = "SSO"
    oidc_scopes: str = "openid email profile"
    oidc_role_claim: str = ""
    oidc_role_map: str = ""
    oidc_default_role: str = ""
    oidc_allowed_domains: str = ""
    # false: só o owner entra por senha (emergência); o resto, pelo SSO
    password_login: bool = True
    # Spans de agente, time, modelo e tool gravados no banco (árvore de execução)
    tracing_enabled: bool = True
    # traces por OTLP (ADR-0043); endpoint e cabeçalhos pelas variáveis OTEL_EXPORTER_OTLP_*
    otel_export_enabled: bool = False
    # true manda o texto da conversa e o id do usuário final ao fornecedor
    otel_export_content: bool = False
    otel_service_name: str = "automata-api"
    # minutos até avisar de aprovação ou conversa esperando uma pessoa (ADR-0049); 0 desliga
    pending_alert_minutes: int = Field(default=15, ge=0)
    # Laço que roda as suítes agendadas (ADR-0016); no modo demo fica desligado de qualquer jeito
    eval_scheduler_enabled: bool = True
    # runs com background=true na fila durável do Agno, no Postgres (ADR-0020);
    # false volta às tasks em memória
    background_queue_durable: bool = True
    # sobrescreve o preço de referência por modelo, em JSON (ADR-0021)
    model_prices: str = ""
    # Bases de conhecimento (ADR-0012): embedder escolhido na criação de cada base
    knowledge_default_embedder: Literal["voyage", "openai"] = "voyage"
    # Lida pelo SDK da Voyage; a do OpenAI vem de OPENAI_API_KEY, como nos modelos
    voyage_api_key: str | None = Field(default=None, repr=False)
    knowledge_max_upload_mb: int = 20
    knowledge_allowed_extensions: str = "pdf,docx,md,txt,csv,json"

    @model_validator(mode="after")
    def validate_whatsapp_api_url(self) -> Self:
        """Recusa subir com outro provedor fora do desenvolvimento.

        O endereço recebe o token do canal e o texto das conversas, e sai para a rede interna.
        """
        if not self.whatsapp_api_url:
            return self
        if not self.docs_enabled:
            raise ValueError("WHATSAPP_API_URL só vale com APP_ENV=development")
        if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?/?", self.whatsapp_api_url):
            raise ValueError("WHATSAPP_API_URL deve ter só a origem, como http://host:9020")
        self.whatsapp_api_url = self.whatsapp_api_url.rstrip("/")
        return self

    @model_validator(mode="after")
    def validate_mcp_oauth(self) -> Self:
        if not self.mcp_oauth_enabled:
            return self
        for name, value in (
            ("MCP_OAUTH_ISSUER", self.mcp_oauth_issuer),
            ("MCP_OAUTH_JWKS_URL", self.mcp_oauth_jwks_url),
            ("MCP_OAUTH_BASE_URL", self.mcp_oauth_base_url),
        ):
            if not value:
                raise ValueError(f"{name} é obrigatório para OAuth no MCP")
            try:
                url = AnyHttpUrl(value)
            except ValueError:
                raise ValueError(f"{name} deve ser uma URL válida") from None
            local_http = self.docs_enabled and url.host in ("127.0.0.1", "[::1]")
            if (
                (url.scheme != "https" and not local_http)
                or url.username is not None
                or url.password is not None
                or url.query is not None
                or url.fragment is not None
                or value != value.strip()
            ):
                raise ValueError(
                    f"{name} deve usar HTTPS e não conter credenciais, query ou fragmento"
                )
            if name == "MCP_OAUTH_BASE_URL":
                if url.path not in (None, "/"):
                    raise ValueError(
                        "MCP_OAUTH_BASE_URL deve conter somente a origem pública do MCP"
                    )
                self.mcp_oauth_base_url = str(url).rstrip("/")

        for client, scopes in self.mcp_oauth_client_scopes.items():
            if not client.strip() or len(client) > 256:
                raise ValueError("MCP_OAUTH_CLIENT_SCOPES contém client_id inválido")
            for scope in scopes:
                if not re.fullmatch(
                    r"(agents|teams|workflows):[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}:(read|run)",
                    scope,
                ):
                    raise ValueError(
                        "MCP_OAUTH_CLIENT_SCOPES exige escopos de recursos específicos"
                    )
        return self

    @property
    def mcp_oauth_enabled(self) -> bool:
        return bool(
            self.mcp_oauth_issuer
            or self.mcp_oauth_jwks_url
            or self.mcp_oauth_base_url
            or self.mcp_oauth_client_scopes
        )

    @property
    def knowledge_extensions(self) -> frozenset[str]:
        """Extensões aceitas no envio à base, minúsculas e sem ponto."""
        return frozenset(
            extension.strip().lower().lstrip(".")
            for extension in self.knowledge_allowed_extensions.split(",")
            if extension.strip()
        )

    @property
    def docs_enabled(self) -> bool:
        return self.app_env.lower() == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def demo_replay() -> bool:
    """Usa respostas e embeddings locais com dados gravados na demo."""
    return get_settings().demo_replay
