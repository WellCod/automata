---
tags: [módulo, integrações, mcp]
adrs: [0009, 0016, 0026, 0036, 0045]
---

# 13 · Integrações

[← Mapa](../00-mapa.md) · ligado a [11 · Acesso e segurança](../11-acesso-e-seguranca/README.md) e [10 · Custo e orçamento](../10-custo-e-orcamento/README.md)

## 1. O que é

Outros sistemas (o site da empresa, um CRM, um assistente como o Claude Desktop ou o Cursor) podem chamar os agentes e times publicados do Automata. Há duas portas:

| Porta | Para quem | Como |
|---|---|---|
| **API REST** | Sistemas que já sabem o que querem chamar | `POST /agents/{id}/runs` do AgentOS |
| **MCP server mode** | Assistentes de IA | Conectam em `/mcp` e passam a ter "rodar agente" como ferramenta |

O owner emite na página **Integrações** um **token** que só abre os agentes e times escolhidos. O token vale até 90 dias, aparece uma vez só e pode ser revogado na hora. Cada token tem limite de execuções por minuto, nasce com orçamento mensal e, opcionalmente, também dispara a suíte de testes ou faz pedidos de titular.

Para o MCP há também um **modo OAuth**: tokens curtos emitidos por um provedor externo, com permissões por cliente definidas no ambiente.

> Este módulo não é o mesmo que o [06 · Ferramentas MCP](../06-ferramentas-mcp-e-aprovacoes/README.md). Lá, o agente **consome** ferramentas de outros sistemas; aqui, outros sistemas **consomem** o agente.

## 2. Que problema resolve

- **O agente precisa estar onde o cliente está:** no site, no app, no sistema interno.
- **Acesso mínimo:** o sistema do site só precisa do agente de atendimento, não de todos.
- **Token vazado:** revogação imediata, validade curta, limite por minuto e orçamento evitam que um token vire um proxy de LLM pago.
- **Um cliente, uma memória:** o integrador identifica o usuário final para cada pessoa ter a própria memória.

## 3. Como usar

### Emitir um token

1. Em **Integrações** (owner), clique em **Nova integração**.
2. Dê um nome, escolha os agentes e times publicados, a validade (até 90 dias) e, se precisar, as suítes de teste e os pedidos de titular.
3. Copie o token: ele não aparece de novo. Com o modo MCP legado, o painel mostra também o JSON pronto para o cliente MCP com os IDs, nomes e descrições dos agentes e times liberados.
4. Para cortar, clique em **Revogar**.

### Chamar pela API

```http
POST /agents/{id}/runs
Authorization: Bearer <token>

message=...&session_id=...&factory_input={"end_user":"cliente-123"}
```

- `session_id` mantém a conversa ([módulo 08](../08-conversas/README.md)).
- `factory_input.end_user` identifica o usuário final para a memória e vincula a sessão ao titular. O backend integrador deve usar a identidade da própria sessão autenticada para preencher esse campo.
- Repita o mesmo `end_user` ao enviar novas mensagens na sessão. Para consultar o resultado ou usar `continue`, `cancel` e `resume`, informe o titular no cabeçalho `X-Automata-End-User`. A sessão vinculada só aceita o token de integração e o titular que a criaram.
- Para começar a usar o vínculo em uma integração existente, inicie uma sessão nova. Sessões antigas sem titular continuam no fluxo sem `end_user`. Chamadas sem `end_user` seguem sem memória individual.
- A referência completa está em [`docs/api-integracao.md`](../../api-integracao.md).

### Conectar um assistente por MCP

Configure o cliente MCP com a URL `/mcp` e o token. O assistente passa a ter as ferramentas do AgentOS, como `run_agent` e `continue_run`, e só consegue rodar os agentes liberados no token.

### Primeiro agente a partir de um modelo

Na instância vazia, o painel oferece **modelos prontos** (`/api/v1/templates`): os agentes da demo, criados como rascunho com as defesas padrão.

## 4. Como funciona por dentro

### O token

É um JWT assinado pela API, como o do painel, com `sub = integration:<id>`, um `jti` próprio e scopes por recurso:

| Scope | Libera |
|---|---|
| `agents:<id>:read`, `agents:<id>:run` | Ler e rodar um agente |
| `teams:<id>:read`, `teams:<id>:run` | Ler e rodar um time |
| `evals:<id>:read`, `evals:<id>:run` | A suíte de um config ([módulo 07](../07-testes-e-evals/README.md)) |
| `data_subjects:request` | Pedidos do próprio titular ([módulo 12](../12-privacidade-e-lgpd/README.md)) |

A API guarda o `jti`, os recursos, a validade e o `kid` da chave que assinou, nunca o token. Token assinado com a chave anterior aparece marcado ([módulo 11](../11-acesso-e-seguranca/README.md#troca-de-chaves)).

### Emissão

`POST /api/v1/integrations` (só owner) recusa agente ou time inexistente, de outro tipo ou não publicado, e suíte de workflow. Com `DEFAULT_INTEGRATION_BUDGET_USD` maior que zero (padrão 50), cria junto um orçamento mensal com bloqueio para `integration:<id>`.

### Uma chamada

1. `RevocationMiddleware` lê o token (com ou sem `Bearer`) e recusa `jti` revogado. Define quem está chamando.
2. `RunRateLimitMiddleware` aplica 60 execuções por minuto por token (`RUN_RATE_LIMIT_PER_MINUTE`).
3. O AgentOS confere assinatura, validade e scope.
4. A factory monta a versão vigente, com canário. Pedir uma versão específica por `factory_input.version_id` exige `configs:write`.
5. O Agno força o `sub` do token como `user_id` do run e ignora o `user_id` enviado. A memória por pessoa usa `integration:<id>:<end_user>`. O histórico usa um vínculo persistido entre a sessão, o token de integração e o titular, verificado antes de ler ou continuar a sessão.
6. Com `user_isolation`, o token só vê as próprias sessões.

A revogação vale na hora na réplica que revogou e em até 30 s nas outras.

### MCP

O `/mcp` é o servidor MCP do próprio AgentOS (Streamable HTTP). As ferramentas exigem os mesmos scopes da rota REST equivalente.

- **Modo legado:** aceita qualquer JWT da API (token de integração ou sessão do painel), com a mesma revogação.
- **Modo OAuth** (`MCP_OAUTH_*`): aceita só access tokens RS256 curtos (até 5 minutos por padrão) do emissor configurado, com audiência exata. O escopo `mcp:access` libera a conexão; os scopes de ferramenta vêm do ambiente, por `client_id`. Publica os metadados do recurso protegido em `/.well-known/oauth-protected-resource/mcp`. Nesse modo, JWT da API é recusado no `/mcp`.

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Scopes do token, revogação, quem chama | `api/app/integrations.py` |
| Vínculo do titular ao histórico | `api/app/integration_sessions.py` |
| Emissão, lista e revogação | `api/app/routers/integrations.py`, `models/integration.py` |
| MCP legado e OAuth | `api/app/mcp_auth.py`, `api/app/main.py` (`create_app`), `settings.py` (`validate_mcp_oauth`) |
| Limite por minuto | `api/app/run_limit.py` |
| `end_user` e dono da memória | `api/app/agents/factory.py` (`FactoryInput`, `memory_owner`) |
| Modelos prontos | `api/app/routers/templates.py`, `web/src/components/first-agent.tsx` |
| Migrations | `0011` (tokens), `0012` (revogação), `0024` (suítes), `0035` (kid) |
| Painel | `web/src/app/integracoes/`, `web/src/lib/mcp-snippet.ts` |
| Referência e demo OAuth | [`docs/api-integracao.md`](../../api-integracao.md), `api/scripts/mcp_oauth_demo/`, [`DEMO.md`](../../../DEMO.md) |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0009](../../adr/0009-superficie-de-integracao.md) | REST e MCP server mode; a descrição do agente vira contrato de máquina | Só REST; A2A agora; endpoint proprietário |
| [0016](../../adr/0016-evals-continuos.md) | Token por config para rodar a suíte no CI | Token com `evals:run` global |
| [0026](../../adr/0026-rotacao-de-chaves.md) | `kid` no token e chave anterior aceita durante a troca | Troca sem janela, derrubando as integrações |
| [0036](../../adr/0036-pedido-do-titular-e-prazo.md) | Token pede só o próprio titular | Token com acesso a qualquer titular |
| [0045](../../adr/0045-prontidao-para-o-primeiro-cliente.md) | `end_user` no `factory_input`; orçamento padrão; limite por minuto | Memória compartilhada por token |

O modo OAuth do MCP (#413) não tem ADR próprio.

## 7. Problemas e bugs que resolvemos

### `/mcp` respondia 500 com token válido

Ver [módulo 09](../09-execucao-e-observabilidade/README.md#o-lifespan-do-agentos-montado-não-rodava) (#158).

### Token revogado valia sem `Bearer`

- **Causa:** o Agno aceita o token sem o prefixo, e a revogação só olhava o cabeçalho com prefixo.
- **Solução:** a leitura do token segue a mesma regra do Agno.
- **Onde:** #334, Fase 51.

### Versão escolhida pelo integrador

- **Sintoma:** com só `agents:run`, o integrador rodava um rascunho ou uma versão revertida, contornando gate, canário e rollback.
- **Solução:** `factory_input.version_id` exige `configs:write`.
- **Onde:** #334, Fase 51.

### Todos os clientes de um site dividiam a memória

- **Causa:** o Agno força o `sub` do token como usuário.
- **Solução:** memória desligada sem identificação (#338), depois `end_user` (#349).
- **Onde:** Fases 51 e 53.

### Token vazado como proxy de LLM pago

- **Causa:** as rotas de run e o `/mcp` não tinham limite.
- **Solução:** limite por minuto e orçamento padrão por token.
- **Onde:** #348, Fase 53.

### Banco fora do ar e a revogação

- **Risco:** consultar o banco a cada requisição somaria um timeout em todas.
- **Solução:** se a carga inicial falhar ou o cache vencer e o banco estiver indisponível, JWTs com revogação desconhecida recebem `503`. Revogações conhecidas continuam retornando `401`. A consulta é repetida após o intervalo do cache, de 30 segundos por padrão.

## 8. Limitações conhecidas

- **O `/mcp` não repassa `factory_input`:** por MCP não há `end_user` nem versão específica. Uma sessão REST vinculada a um titular também exige o vínculo nas operações de histórico e retomada, portanto não pode ser reutilizada pelo MCP.
- **OAuth sem revogação por token:** para cortar um cliente, tire-o de `MCP_OAUTH_CLIENT_SCOPES` e reinicie. Clientes OAuth não têm orçamento próprio.
- **O limite por minuto** conta todo `POST /mcp`, inclusive a abertura da sessão e a listagem de ferramentas.
- **No modo legado,** o `/mcp` aceita também o JWT de sessão do painel.
- **Workflow** não entra em token de integração (o OAuth aceita).
- **O token não acompanha o config:** liberar mais agentes exige outro token.
- **Exposição no Compose:** defina `API_DOMAIN` no perfil `tls` para receber REST e `/mcp` no subdomínio da API. O proxy do painel continua usando somente a sessão do navegador.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_integrations.py` | O token só vê e roda o liberado; revogação na hora; só owner emite; revogação com banco fora; isolamento de dois titulares no mesmo token |
| `api/tests/test_contrato_integracao.py` | Os campos das rotas de run e do continue não mudam sem querer |
| `api/tests/test_mcp_auth.py`, `test_mcp_server.py` | 401 sem token; initialize real com o lifespan montado |
| `api/tests/test_mcp_oauth.py`, `test_mcp_oauth_demo.py` | Tokens recusados por audiência, tipo e validade; cliente só roda o liberado; configuração parcial falha fechada |
| `api/tests/test_limite_de_runs.py`, `test_padroes_seguros.py` | Orçamento na emissão, 429 acima do limite, memória por usuário final |
| `api/tests/test_primeiro_agente.py` | Modelo pronto com defesas |
| `web/src/test/integrations.test.tsx` | Token mostrado uma vez, snippet MCP, token só de suíte |
