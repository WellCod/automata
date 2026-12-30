---
tags: [módulo, integrações, mcp]
adrs: [0009, 0016, 0026, 0036, 0045, 0052, 0057]
---

# 13 · Integrações

[← Mapa](../00-mapa.md) · ligado a [11 · Acesso e segurança](../11-acesso-e-seguranca/README.md) e [10 · Custo e orçamento](../10-custo-e-orcamento/README.md)

## 1. O que é

Outros sistemas (o site da empresa, um CRM, um assistente como o Claude Desktop ou o Cursor) podem chamar os agentes, times e workflows publicados do Automata. Há duas portas:

| Porta | Para quem | Como |
|---|---|---|
| **API REST** | Sistemas que já sabem o que querem chamar | `POST /agents/{id}/runs` do AgentOS |
| **MCP server mode** | Assistentes de IA | Conectam em `/mcp` e passam a ter "rodar agente" como ferramenta |

O owner emite na página **Integrações** um **token** que só abre os agentes, times e workflows escolhidos. A **integração** é o cadastro do sistema: nome e acesso. O **token** é uma credencial dela: vale até 90 dias, aparece uma vez só, pode ser revogado na hora e renovado sem perder memória, conversas nem orçamento. Cada integração tem limite de execuções por minuto, nasce com orçamento mensal e, opcionalmente, também dispara a suíte de testes ou faz pedidos de titular.

No sentido contrário, o **webhook de saída** avisa o sistema quando um run termina, quando para à espera de uma decisão ou quando uma conversa de canal passa para uma pessoa.

Para o MCP há também um **modo OAuth**: tokens curtos emitidos por um provedor externo, com permissões por cliente definidas no ambiente.

> Este módulo não é o mesmo que o [06 · Ferramentas MCP](../06-ferramentas-mcp-e-aprovacoes/README.md). Lá, o agente **consome** ferramentas de outros sistemas; aqui, outros sistemas **consomem** o agente.

## 2. Que problema resolve

- **O agente precisa estar onde o cliente está:** no site, no app, no sistema interno.
- **Acesso mínimo:** o sistema do site só precisa do agente de atendimento, não de todos.
- **Token vazado:** revogação imediata, validade curta, limite por minuto e orçamento evitam que um token vire um proxy de LLM pago.
- **Trocar o token sem recomeçar:** a identidade é da integração, então renovar a credencial não muda quem é o cliente.
- **Um cliente, uma memória:** o integrador identifica o usuário final para cada pessoa ter a própria memória.

## 3. Como usar

### Emitir um token

1. Em **Integrações** (owner), clique em **Nova integração**.
2. Dê um nome, escolha os agentes, times e workflows publicados, a validade (até 90 dias) e, se precisar, as suítes de teste e os pedidos de titular.
3. Copie o token: ele não aparece de novo. Com o modo MCP legado, o painel mostra também o JSON pronto para o cliente MCP com os IDs, nomes e descrições do que foi liberado.
4. Para cortar, clique em **Revogar**: caem a integração e todas as credenciais dela.

### Renovar

1. Na integração, clique em **Renovar** e escolha a validade da nova credencial e por quantos dias a anterior ainda vale (7 por padrão).
2. Copie o token novo e troque no sistema dentro desse prazo. Nesse tempo os dois valem.
3. No fim da sobreposição, a anterior cai sozinha. Com zero dias, cai na hora: use quando o token vazou.

São no máximo duas credenciais ativas. Para renovar de novo antes do fim da sobreposição, revogue uma delas na lista. Um destino de aviso que assine **Credencial de integração perto de vencer** (página Alertas) recebe o aviso 14, 7 e 1 dia antes.

### Como chamar e testar

**Como chamar** mostra o exemplo em curl, Python e JavaScript, já com o endereço da instância e o recurso escolhido. O exemplo lê o token de uma variável de ambiente. A tela avisa quando falta `API_DOMAIN` ou quando a API não responde no endereço público.

**Testar agora** chama o recurso com uma credencial de 5 minutos que o servidor cria, usa e revoga. O token não chega ao navegador. O run é de verdade: gasta tokens, conta no orçamento da integração e gera evento de webhook.

### Receber avisos (webhook)

1. Em **Webhook**, informe a URL https do seu sistema e marque os eventos.
2. Copie o segredo: ele não aparece de novo. Confira a assinatura de cada aviso com ele.
3. Clique em **Enviar teste**. A tela mostra a resposta do destino.

Mudar só os eventos mantém o segredo; gravar uma URL gera outro. O formato está na [referência da API](../../api-integracao.md#webhook-de-saída).

### Mudar o acesso

**Editar acesso** muda nome, agentes, times, workflows, suítes e pedidos do titular. Vale para os tokens já emitidos, em até 30 segundos.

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

### Mandar a avaliação do cliente

`POST /api/v1/runs/{run_id}/feedback` com o mesmo token que rodou o agente, `{"rating": "good"}` ou `{"rating": "bad", "reason": "incorrect", "comment": "..."}`. Se a conversa foi aberta com `end_user`, mande `X-Automata-End-User` com o mesmo valor. O token só avalia run que ele mesmo disparou, para aquela pessoa; qualquer outro responde 404, igual a um run que não existe. O formato completo está na [referência da API](../../api-integracao.md#avaliar-uma-resposta).

### Conectar um assistente por MCP

Configure o cliente MCP com a URL `/mcp` e o token. O assistente passa a ter as ferramentas do AgentOS, como `run_agent` e `continue_run`, e só consegue rodar os agentes liberados no token.

### Primeiro agente a partir de um modelo

Na instância vazia, o painel oferece **modelos prontos** (`/api/v1/templates`): os agentes da demo, criados como rascunho com as defesas padrão.

## 4. Como funciona por dentro

### A integração e as credenciais

`integration` guarda nome, recursos liberados, scopes e revogação. `integration_token` guarda as credenciais: `jti`, validade, `kid`, fim da sobreposição (`overlap_ends_at`) e o último aviso de vencimento mandado. Memória, sessões, orçamento, trilha e dados do titular usam `integration:<id da integração>`.

O token é um JWT assinado pela API, como o do painel, com esse `sub`, um `jti` próprio e scopes por recurso:

| Scope | Libera |
|---|---|
| `agents:<id>:read`, `agents:<id>:run` | Ler e rodar um agente |
| `teams:<id>:read`, `teams:<id>:run` | Ler e rodar um time |
| `workflows:<id>:read`, `workflows:<id>:run` | Ler e rodar um workflow |
| `evals:<id>:read`, `evals:<id>:run` | A suíte de um config ([módulo 07](../07-testes-e-evals/README.md)) |
| `data_subjects:request` | Pedidos do próprio titular ([módulo 12](../12-privacidade-e-lgpd/README.md)) |

Quem decide o acesso são os scopes **da integração**. O `RevocationMiddleware` os lê do cache de revogação e, quando diferem dos gravados no JWT, assina de novo as mesmas claims com os scopes atuais e troca o cabeçalho só dentro da requisição. O AgentOS, o `/mcp` e as rotas próprias leem os scopes por caminhos diferentes, e a troca num ponto só cobre todos.

A API guarda o `jti`, a validade e o `kid` da chave que assinou, nunca o token. Token assinado com a chave anterior aparece marcado ([módulo 11](../11-acesso-e-seguranca/README.md#troca-de-chaves)).

### Emissão

`POST /api/v1/integrations` (só owner) recusa config inexistente, de outro tipo ou não publicado, e workflow com ferramenta sob confirmação em alguma etapa. Com `DEFAULT_INTEGRATION_BUDGET_USD` maior que zero (padrão 50), cria junto um orçamento mensal com bloqueio para `integration:<id>`.

### Limite por pessoa

`person_monthly_usd` limita o gasto mensal de cada usuário final, com um valor só para todos ([módulo 10](../10-custo-e-orcamento/README.md#limite-por-pessoa)). Quem chama sem `end_user`, e todo o `/mcp`, divide um limite único. No `PUT`, campo ausente mantém o valor e `null` tira.

### Renovação

`POST /api/v1/integrations/{id}/credentials` trava a linha da integração, conta as credenciais ativas, marca o fim da sobreposição na anterior e grava a nova. A trava é a mesma da revogação e da mudança de acesso: renovações simultâneas não passam de duas ativas, e nenhuma credencial nasce depois de a integração ser revogada. O fim da sobreposição vale no segundo exato, não na recarga do cache.

### Aviso de vencimento

O poller de avisos confere, a cada minuto, a credencial ativa mais nova de cada integração. O marco (14, 7 ou 1 dia) fica gravado na credencial, então sai uma vez, mesmo com mais de uma réplica. Credencial emitida com validade menor que um marco não avisa sobre ele. Sem destino que assine o evento, nada é marcado.

### Webhook de saída

O evento é gravado em `integration_delivery` na mesma transação do run ou da passagem, e a resposta a quem chamou não espera o destino. Um executor de quatro threads entrega em seguida, uma por vez para cada integração, para um destino lento não segurar os outros. O poller retoma a cada minuto o que ficou.

- **Tentativas:** seis, com espera de 1, 5, 30, 120 e 360 minutos. 4xx encerra, menos 408 e 429.
- **Réplicas:** a entrega é reservada por 2 minutos com `SKIP LOCKED`. Se o processo cair, outra a retoma com o mesmo `delivery_id`.
- **O que gera evento:** o run pedido pela integração. Etapa de workflow e caso da suíte, não.
- **Segredo:** URL e segredo ficam cifrados juntos e entram no `rotate_secrets`. A trilha guarda só o host e os eventos.
- **Limpeza:** entrega encerrada sai em 7 dias, e a exclusão do titular leva as das sessões dele.

### Credencial de teste

`POST /api/v1/integrations/{id}/test` grava a credencial com `test_config_id`, chama a rota pública dentro do processo, com todos os middlewares, e a revoga no fim, inclusive em erro. A claim `scope_ceiling` impede que a troca pelos scopes atuais da integração alargue o token: ele só pode perder acesso. O run usa o usuário final `teste-do-painel`, separado das pessoas de verdade.

### Uma chamada

1. `RevocationMiddleware` lê o token (com ou sem `Bearer`) e recusa `jti` revogado ou com a sobreposição encerrada. Aplica os scopes atuais da integração e define quem está chamando.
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
| Criação, renovação, acesso e revogação | `api/app/routers/integrations.py`, `models/integration.py` |
| Aviso de vencimento | `api/app/integration_expiry.py` |
| Webhook de saída: evento e entrega | `api/app/outbound.py`, `api/app/routers/integration_webhook.py` |
| Endereço da API e teste | `api/app/routers/integration_kit.py` |
| MCP legado e OAuth | `api/app/mcp_auth.py`, `api/app/main.py` (`create_app`), `settings.py` (`validate_mcp_oauth`) |
| Limite por minuto | `api/app/run_limit.py` |
| `end_user` e dono da memória | `api/app/agents/factory.py` (`FactoryInput`, `memory_owner`) |
| Modelos prontos | `api/app/routers/templates.py`, `web/src/components/first-agent.tsx` |
| Migrations | `0011` (tokens), `0012` (revogação), `0024` (suítes), `0035` (kid), `0079` (integração separada da credencial), `0087` (workflows, webhook e credencial de teste) |
| Painel | `web/src/app/integracoes/`, `integration-credentials.tsx`, `integration-webhook.tsx` e `integration-kit.tsx` em `web/src/components/`, `web/src/lib/integration-examples.ts`, `web/src/lib/mcp-snippet.ts` |
| Referência e demo OAuth | [`docs/api-integracao.md`](../../api-integracao.md), `api/scripts/mcp_oauth_demo/`, [`DEMO.md`](../../../DEMO.md) |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0009](../../adr/0009-superficie-de-integracao.md) | REST e MCP server mode; a descrição do agente vira contrato de máquina | Só REST; A2A agora; endpoint proprietário |
| [0016](../../adr/0016-evals-continuos.md) | Token por config para rodar a suíte no CI | Token com `evals:run` global |
| [0026](../../adr/0026-rotacao-de-chaves.md) | `kid` no token e chave anterior aceita durante a troca | Troca sem janela, derrubando as integrações |
| [0036](../../adr/0036-pedido-do-titular-e-prazo.md) | Token pede só o próprio titular | Token com acesso a qualquer titular |
| [0045](../../adr/0045-prontidao-para-o-primeiro-cliente.md) | `end_user` no `factory_input`; orçamento padrão; limite por minuto | Memória compartilhada por token |
| [0052](../../adr/0052-integracao-com-credencial-renovavel.md) | A integração é a identidade e o token, uma credencial renovável com sobreposição | Token sem validade; refresh token OAuth; copiar os dados para a identidade nova |
| [0057](../../adr/0057-workflow-para-fora-e-webhook-de-saida.md) | Workflow no token, webhook só com ids e teste com credencial que não sai do servidor | Resposta no corpo do webhook; SDK publicado |

O modo OAuth do MCP (#413) não tem ADR próprio.

## 7. Problemas e bugs que resolvemos

### Um destino lento parava o webhook de todas as integrações

- **Causa:** o prazo de 10 segundos vale para cada operação de rede. Um servidor que manda um byte por vez nunca o estoura e segurava um dos quatro executores por horas.
- **Solução:** cada tentativa tem 30 segundos no total, menos que os 2 minutos da reserva da entrega.
- **Onde:** Fase 67.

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

### Renovar o token apagava o histórico dos clientes

- **Causa:** o `sub` levava o id do próprio token. O token novo era outra identidade: memória e sessões ficavam na antiga.
- **Solução:** o id é da integração, e a migration 0079 criou uma integração com o mesmo id de cada token existente.
- **O que não pode voltar:** gravar dado de cliente pelo id da credencial ou pelo `jti`.

### `end_user` separava a memória só no nome

- **Sintoma:** com `end_user` informado, a memória de uma pessoa aparecia para as outras do mesmo token.
- **Causa:** o dono calculado só ligava a memória. O Agno lia e gravava com o usuário do run, que é o `sub` do token.
- **Solução:** o `AgentMemoryManager` fixa o dono na montagem e ignora o usuário que o Agno passa. O que foi gravado antes em `integration:<id>` deixa de ser lido e sai pela retenção ou por um pedido de exclusão desse titular.
- **O que não pode voltar:** teste de memória de integração que só confere se ela está ligada, sem duas pessoas.

### Token vazado como proxy de LLM pago

- **Causa:** as rotas de run e o `/mcp` não tinham limite.
- **Solução:** limite por minuto e orçamento padrão por token.
- **Onde:** #348, Fase 53.

### Banco fora do ar e a revogação

- **Risco:** consultar o banco a cada requisição somaria um timeout em todas.
- **Solução:** se a carga inicial falhar ou o cache vencer e o banco estiver indisponível, JWTs com revogação desconhecida recebem `503`. Revogações conhecidas continuam retornando `401`. A consulta é repetida após o intervalo do cache, de 30 segundos por padrão.

## 8. Limitações conhecidas

- **O `/mcp` não repassa `factory_input`:** por MCP não há `end_user` nem versão específica. Uma sessão REST vinculada a um titular também exige o vínculo nas operações de histórico e retomada, portanto não pode ser reutilizada pelo MCP.
- **OAuth sem revogação por token:** para cortar um cliente, tire-o de `MCP_OAUTH_CLIENT_SCOPES` e reinicie. Clientes OAuth não têm orçamento próprio nem limite por pessoa.
- **O limite por minuto** conta todo `POST /mcp`, inclusive a abertura da sessão e a listagem de ferramentas.
- **No modo legado,** o `/mcp` aceita também o JWT de sessão do painel.
- **Workflow com revisão humana** volta `PAUSED`. A decisão é de quem está no painel, e o resultado se busca pelo `run_id`.
- **Webhook sem ordem garantida:** `run.finished` pode chegar antes do `run.paused` do mesmo run, se a primeira tentativa do outro falhou.
- **Run de workflow em background sem a fila durável** não é registrado, então não gera evento. A fila vem ligada.
- **Conferência do endereço** parte do próprio servidor: rede que não deixa a máquina chamar o próprio endereço público aparece como fora do ar.
- **Clientes OAuth do MCP** não têm webhook de saída.
- **Scopes gravados no JWT ficam desatualizados** depois de editar o acesso: quem decodifica o token vê os da emissão. A API usa os da integração.
- **Voltar a migration 0079** revoga as credenciais em sobreposição e as que têm no JWT acesso já retirado, porque o código anterior não conhece nenhum dos dois.
- **Exposição no Compose:** defina `API_DOMAIN` no perfil `tls` para receber REST e `/mcp` no subdomínio da API. O proxy do painel continua usando somente a sessão do navegador.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_integrations.py` | O token só vê e roda o liberado; revogação na hora; só owner emite; revogação com banco fora; isolamento de dois titulares no mesmo token |
| `api/tests/test_integracao_renovavel.py` | Memória, sessão e orçamento depois de renovar; sobreposição; limite de duas; corrida; acesso novo no token antigo por REST e MCP; aviso uma vez por marco |
| `api/tests/test_workflow_para_fora.py` | Workflow no token por REST e MCP: só o liberado, recusas, sessão por titular, exportação e exclusão |
| `api/tests/test_webhook_de_saida.py` | Evento assinado e sem conteúdo, repetição com o mesmo id, trilha sem segredo, rotação; credencial de teste limitada e revogada; endereço da API |
| `api/tests/test_migracao_0079_integracao.py` | Ids preservados na ida e na volta |
| `api/tests/test_memory.py` | Duas pessoas da mesma integração não dividem memória |
| `api/tests/test_contrato_integracao.py` | Os campos das rotas de run e do continue não mudam sem querer |
| `api/tests/test_mcp_auth.py`, `test_mcp_server.py` | 401 sem token; initialize real com o lifespan montado |
| `api/tests/test_mcp_oauth.py`, `test_mcp_oauth_demo.py` | Tokens recusados por audiência, tipo e validade; cliente só roda o liberado; configuração parcial falha fechada |
| `api/tests/test_limite_de_runs.py`, `test_padroes_seguros.py` | Orçamento na emissão, 429 acima do limite, memória por usuário final |
| `api/tests/test_primeiro_agente.py` | Modelo pronto com defesas |
| `web/src/test/integrations.test.tsx` | Token mostrado uma vez, snippet MCP, token só de suíte, renovação, credenciais, edição do acesso, webhook, exemplos e teste |
