# Instalação em produção

Uma instância por cliente, com Docker Compose. Para experimentar na sua máquina, use o [README](../../README.md#rodando-local).

Ainda não há imagens publicadas. No checkout, `docker compose --profile backup build api web backup` constrói as três imagens localmente. O [ensaio isolado](../restauracao.md#ensaio-isolado) mostra como a instalação e a recuperação foram conferidas. Quando houver imagens publicadas, fixe a versão publicada em `AUTOMATA_VERSION` e siga o [guia de atualização](../atualizacao.md).

Para uma instância com DNS e bucket já configurados:

```bash
cp .env.example .env                       # preencha, com DOMAIN e PUBLIC_URL
docker compose --profile tls --profile backup up -d --build # com Caddy (TLS) e backup diário
```

O `.env` inteiro chega à API (`env_file`), então SSO, OTLP, preços e retenção valem sem mexer no compose. O painel é publicado só em `127.0.0.1:3000`; o perfil `tls` sobe um Caddy nas portas 80 e 443 com certificado do Let's Encrypt para o `DOMAIN` ([`deploy/Caddyfile`](../../deploy/Caddyfile)). Com outro proxy, aponte-o para `127.0.0.1:3000` e mantenha `CLIENT_IP_HEADER=x-forwarded-for`. O log de cada serviço fica limitado a 5 arquivos de 10 MB.

Para expor a integração por REST, MCP ou webhooks de conectores, configure `API_DOMAIN` no mesmo Caddy, com um DNS separado do painel. Se `PUBLIC_BASE_URL` estiver vazio, o Compose usa `https://<API_DOMAIN>`. Veja [como configurar o subdomínio](../atualizacao.md#configurar-o-subdomínio-opcional-da-api).

O script `scripts/instance.sh` faz `provision`, `upgrade`, `backup`, `status` e `doctor` (confere `.env`, DNS, portas, TLS, espaço e imagem, sem mudar nada) sem perguntas, para rodar por SSH. O painel expõe `/api/health` com a versão, a migration, o Redis e a idade da última rodada do poller, para um monitor externo.

Para quem opera o painel: [guia de uso](../guia-de-uso.md). Para quem integra: [rotas da integração](../api-integracao.md), congeladas por teste. Minutas de DPA, sub-operadores, incidentes e uso aceitável, para revisão jurídica, em [`docs/legal/`](../legal/README.md).

O perfil `backup` faz um dump diário cifrado do banco para um bucket S3 compatível fora da máquina, com 7 diários e 4 semanais. A restauração foi testada e está em [`docs/restauracao.md`](../restauracao.md), junto com as três chaves que o operador guarda fora da VM.
