# ADR-0046 — Correções do levantamento do manual

**Status:** Aceito
**Data:** 2026-12-06

## Contexto

O manual por módulo (`docs/manual/`, #435 a #447) foi escrito a partir de dossiês que leram o código, os ADRs e o roadmap lado a lado. O levantamento achou bugs, divergências entre código e documentação, e seis pontos em que o comportamento atual não é bug nem decisão registrada. Os bugs mais urgentes já entraram em PRs próprios (#448 a #452, Fase 55 do roadmap). Este ADR fecha os seis pontos abertos, para que as correções restantes (lista na Fase 55) sejam aplicadas sem rediscussão.

## Decisão

### 1. API pública num subdomínio próprio

A REST do AgentOS, o `/mcp`, os metadados OAuth do MCP e o webhook da origem dos conectores não são alcançáveis de fora no compose de produção: a API não publica porta, o Caddy só repassa ao painel, e o proxy do painel exige o cookie de sessão (ignora `Authorization`) e recusa `/api/v1/auth/*`. Rotear essas rotas pelo host do painel colide com páginas dele (`/agents/[id]`).

O perfil `tls` passa a servir um segundo host, `API_DOMAIN` (por exemplo `api.cliente.com`), com `reverse_proxy api:8000` direto, sem passar pelo painel. Sem `API_DOMAIN` nada muda. `PUBLIC_BASE_URL` (já existente) recebe `https://<API_DOMAIN>`, e o snippet MCP do painel e a URL do webhook de conector usam esse valor. O IP do cliente continua confiável pela regra de `TRUSTED_PROXIES` (rede do compose). O webhook dos canais segue pelo painel, como hoje.

Descartado: repassar `Authorization` no proxy do painel. O BFF foi desenhado para nunca aceitar token do navegador (ADR-0005), e misturar os dois caminhos enfraquece essa regra.

### 2. Nome e descrição gravados na versão

Hoje `ConfigService.update_draft` grava nome e descrição direto em `agent_config`, e o `load_version` lê de lá: salvar o rascunho muda, em produção, a descrição que o líder de time e o cliente MCP leem como contrato (ADR-0009, ADR-0011).

A versão passa a guardar `name` e `description` (colunas novas em `agent_config_version`, preenchidas a partir do config na migration). Publicar copia os do rascunho; o runtime (factory, delegação de time, catálogo MCP) lê os da versão carregada. A lista do painel continua mostrando os do config, que é o que se edita.

Descartado: mover nome e descrição para dentro do `payload`, que mudaria o schema versionado e todas as rotas de escrita.

### 3. Fila do OTLP com retry crescente e falha registrada

Hoje um 401, 403 ou 500 do coletor descarta o lote para sempre, e o retry de falha temporária tenta a cada 5 segundos sem teto.

- **Temporária** (429, 500, 502, 503, 504, rede): espera dobrando a partir de 5 s, até 5 minutos entre tentativas, e desiste depois de 24 horas sem sucesso.
- **Credencial ou destino** (401, 403, 404): o lote fica pendente, não é descartado, e sai o aviso `otlp.rejected` nos destinos da instância, uma vez por hora. Corrigir a credencial isola esses lotes (regra do #430), então o aviso diz isso.
- **Lote inválido** (400, 413, protobuf ou corpo acima do teto): descarta, como hoje.

A fila (#403, #430) ganha seção no ADR-0043 e no `api/README.md`, e o `docs/rotacao-de-chaves.md` passa a dizer que trocar a `JWT_PRIVATE_KEY` isola os lotes pendentes.

### 4. Erro genérico para quem chama, tipo do erro para o owner

Desde o #403, o erro gravado no run, na árvore e no log é genérico, para não vazar dado pessoal nem detalhe interno. Isso deixou a depuração quase cega. A mensagem continua genérica, mas o `agent_run` ganha `error_type` (a classe da exceção, como `McpUnavailable` ou `APITimeoutError`), mostrado ao owner no histórico de execuções e na árvore, junto do `request_id` do log. A mensagem da exceção nunca é gravada.

### 5. Etapas de workflow seguem sem memória do usuário

A memória do usuário é de quem conversa: o agente ou o líder do time (ADR-0035). Uma etapa de workflow não conversa, e ligar memória nela faria o mesmo agente gravar fatos de contextos diferentes. Fica como está; a mensagem de recusa foi corrigida no #450.

### 6. Primeira versão publicada

Nenhuma tag `v*` foi criada, então o `publish.yml` nunca rodou e `AUTOMATA_VERSION=latest` aponta para uma imagem que não existe no GHCR. Depois que a Fase 55 entrar, publicar `v0.1.0`. Criar a tag publica imagens: pede o OK do usuário no momento.

### Pontos menores decididos junto

- **Titular por token:** o token também pode pedir os dados de `integration:<id>:<end_user>` dos próprios usuários finais (mesmo prefixo do token). A documentação já prometia isso, e é o único caminho para o integrador atender o titular dele.
- **Descoberta pelo MCP:** o token não ganha `config:read` (abriria a configuração inteira da instância). As factories passam a ser registradas com nome e descrição, e o snippet MCP do painel lista os ids e descrições liberados no token.
- **Nome de caso de teste:** único sem diferença de maiúscula e minúscula também no CRUD, como a importação CSV já faz.
- **Retenção:** `CONVERSATION_RETENTION_DAYS` expira o conteúdo de execuções encerradas. Entradas, respostas, erros e detalhes das checagens são removidos. As linhas, vereditos, contagens, tempos e métricas de uso são preservados.

## Consequências

- O integrador e o cliente MCP precisam de um DNS a mais (`API_DOMAIN`); sem ele, a instância segue só com o painel.
- A migration de nome e descrição na versão toca todas as versões existentes; versões antigas recebem o nome atual do config.
- O aviso `otlp.rejected` é um evento novo nos destinos da instância.
- O owner vê o tipo do erro; quem chama continua vendo só a mensagem genérica.
