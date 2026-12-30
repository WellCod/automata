# Integração por API

Referência das rotas que um sistema externo alcança com um **token de integração** (página Integrações, só owner emite). O token vale até 90 dias e abre só os agentes, times, workflows e suítes liberados na integração. O owner pode mudar esse acesso sem emitir outro token, e revogar na hora pelo painel. Use sempre `Authorization: Bearer <token>`.

Com o perfil `tls`, configure `API_DOMAIN=api.suaempresa.com` e aponte esse DNS para o Caddy. Envie chamadas REST, MCP e webhooks de conector a `https://api.suaempresa.com`. O painel continua no host `DOMAIN` e usa o BFF com sessão do navegador. As rotas de execução são as do AgentOS (Agno 3.2.1); o formato abaixo é congelado por `api/tests/test_contrato_integracao.py`, e mudança nele sai nas notas da versão.

Sem `API_DOMAIN`, o Caddy serve apenas o painel. Se a API já usa um proxy externo, mantenha `PUBLIC_BASE_URL` apontando para a origem pública existente. Com OAuth no MCP, configure também `MCP_OAUTH_BASE_URL` com a origem da API.

Em **Integrações → Como chamar**, o painel monta o exemplo em curl, Python e JavaScript com o endereço da instância e o recurso escolhido, confere se a API responde no endereço público e faz uma chamada de teste.

## Executar um agente

```
POST /agents/{agent_id}/runs
Content-Type: multipart/form-data
```

| Campo | Obrigatório | O que é |
|---|---|---|
| `message` | sim | Texto do usuário |
| `stream` | não | `true` (padrão) devolve SSE; `false` devolve JSON com `content`, `run_id`, `session_id` e `status` |
| `session_id` | não | Conversa a continuar. Sem ele, a API cria uma e devolve o id |
| `factory_input` | não | JSON. `{"end_user": "cliente-42"}` separa a memória de cada pessoa atrás do mesmo token (até 128 caracteres: letras, dígitos e `_.@:+-`) |
| `files` | não | Anexos, quando o modelo aceita |

Ao informar `factory_input.end_user`, mantenha o mesmo identificador nas novas mensagens da sessão. Para consultar, continuar, cancelar ou retomar um run vinculado, passe `X-Automata-End-User` com o mesmo valor. Em execuções em segundo plano, a chave de idempotência também é isolada por titular. O backend cliente deve obter esse valor da sua própria autenticação. Para ativar o vínculo em uma conversa antiga, inicie uma nova sessão.

Times: `POST /teams/{team_id}/runs`, mesmos campos. Workflows: `POST /workflows/{workflow_id}/runs`.

Workflow com revisão humana volta `PAUSED`. Depois da decisão no painel, busque o resultado com o mesmo token em `GET /workflows/{workflow_id}/runs/{run_id}?session_id=<sessão>` (agentes e times têm a rota equivalente), ou assine o [webhook de saída](#webhook-de-saída) para saber quando buscar.

Status do JSON: `COMPLETED`, `PAUSED` (tool com confirmação ou revisão de etapa: alguém decide no painel, em Aprovações), `CANCELLED`, `ERROR`. Bloqueio por guardrail volta como resposta do agente, com a mensagem configurada.

## Avaliar uma resposta

```
POST   /api/v1/runs/{run_id}/feedback   {"rating": "good"}
DELETE /api/v1/runs/{run_id}/feedback   → 204
```

| Campo | Obrigatório | O que é |
|---|---|---|
| `rating` | sim | `good` ou `bad` |
| `reason` | não | Só com `bad`: `incorrect`, `incomplete`, `off_topic`, `tone`, `slow` ou `other` |
| `comment` | não | Até 500 caracteres; dado pessoal é mascarado antes de gravar |

Vale uma avaliação por resposta e pessoa: mandar de novo troca a anterior, e `DELETE` desfaz. Se a conversa foi aberta com `factory_input.end_user`, passe `X-Automata-End-User` com o mesmo valor. O token só avalia run que ele mesmo disparou. Run de outro token, de outra pessoa ou inexistente responde 404; run sem resposta final (`PAUSED` ou cancelado) responde 409.

## Webhook de saída

O owner cadastra a URL em **Integrações → Webhook** e recebe o segredo uma vez. A API manda `POST` com JSON quando algo acontece, sem o texto da conversa: busque o conteúdo com o token.

| Evento | Quando | Campos próprios |
|---|---|---|
| `run.finished` | Run pedido por esta integração terminou | `config_id`, `config_kind`, `run_id`, `session_id`, `status` (`success`, `error`, `cancelled` ou `blocked`) |
| `run.paused` | Run desta integração espera uma decisão | os mesmos, com `status: paused` |
| `conversation.handed_off` | Conversa de canal de um config liberado nesta integração passou para uma pessoa | `config_id`, `channel_id`, `conversation_id`, `status: human` |
| `webhook.test` | Botão **Enviar teste** | nenhum |

Todos trazem `event`, `at`, `delivery_id` e um resumo em `text` e `content`; os três primeiros, também `integration_id`. Cabeçalhos: `X-Automata-Event`, `X-Automata-Delivery` (igual ao `delivery_id`) e `X-Automata-Signature: sha256=<HMAC-SHA256 do corpo cru com o segredo>`.

```python
import hashlib
import hmac


def is_from_automata(raw_body: bytes, signature: str, secret: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
```

- Responda 2xx em até 10 segundos e processe depois. A tentativa inteira tem no máximo 30 segundos.
- A entrega é ao menos uma vez e pode chegar fora de ordem. Guarde o `delivery_id` e descarte o repetido.
- Falha de rede, 5xx, 408 e 429 são repetidos até seis vezes em cerca de oito horas e meia. Outro 4xx encerra a entrega.
- A URL precisa ser https e pública; redirect não é seguido.
- Gravar uma URL gera outro segredo, e o anterior deixa de valer na hora.

## Trilha de auditoria no SIEM

Em **Auditoria → Envio contínuo**, o owner cadastra uma URL e a instância manda para ela cada evento da trilha, em até um minuto. É um destino por instância e não usa token de integração. A URL precisa ser https e pública. O segredo aparece uma vez, ao gravar a URL.

Cada requisição é um `POST` com um lote em JSON por linha (`application/x-ndjson`), só com caracteres ASCII, até 500 eventos e 1.000.000 de bytes:

```
{"id":"5b0c…","seq":41,"created_at":"2026-12-22T12:00:00+00:00","actor":"9d2e…","action":"POST /api/v1/configs/{config_id}/publish","config_id":"77aa…","status_code":201,"ip":"203.0.113.7","request_id":"c1f0…","detail":{"current_before":null,"current_after":"e4b1…"}}
{"id":"a913…","seq":42,"created_at":"2026-12-22T12:00:09+00:00","actor":null,"action":"POST /api/v1/auth/login","config_id":null,"status_code":401,"ip":"203.0.113.9","request_id":"77d2…","detail":{"via":"senha"}}
```

| Campo | O que é |
|---|---|
| `id` | Identificador único do evento, o mesmo de `GET /api/v1/audit`. **Descarte por ele o que já recebeu** |
| `seq` | Posição na ordem de envio, sempre crescente. Pode pular números |
| `created_at` | Quando a ação aconteceu, em UTC |
| `actor` | Id do usuário do painel ou `integration:<id>`; nulo sem autenticação; `apagado:<código>` depois da exclusão do titular |
| `action` | Método e rota modelo |
| `config_id`, `status_code`, `ip`, `request_id` | Agente, time ou workflow afetado, resultado HTTP, origem e id da requisição |
| `detail` | Antes e depois, nas ações que mudam produção. O formato depende da ação |
| `detail_omitted` | Só aparece, como `true`, no evento que sozinho passaria de 1.000.000 de bytes: o `detail` dele sai nulo e fica na instância |

São os campos do CSV da trilha, mais `id` e `seq`. O conteúdo enviado nas requisições não entra na trilha, então também não sai.

| Cabeçalho | Valor |
|---|---|
| `X-Automata-Event` | `audit.batch`; no botão **Enviar teste**, `audit.test`, com uma linha `{"test": true, "created_at": "…"}` |
| `X-Automata-Signature` | `sha256=<HMAC-SHA256 do corpo cru com o segredo>`, conferida como no [webhook de saída](#webhook-de-saída) |
| `X-Automata-Delivery` | `audit-<primeiro seq>-<último seq>` do lote. Serve para o log; o lote pode mudar entre tentativas, então não descarte por ele |

- **Confira a assinatura antes de ler o corpo**, sobre os bytes recebidos.
- **Responda 2xx só depois de gravar o lote inteiro.** O 2xx confirma todas as linhas. Se parte falhar, responda erro e descarte as repetidas quando o lote voltar.
- **Pelo menos uma vez, em ordem de `seq`.** Um lote sai por vez. Depois de uma queda no meio da entrega, o mesmo evento pode chegar de novo.
- **`seq` não é a ordem exata de `created_at`.** A ação que demorou a ser gravada entra depois das que já saíram.
- **Prazo:** 10 segundos sem resposta, ou 30 no total. O corpo da resposta não é lido, e redirect não é seguido.
- **Qualquer resposta fora de 2xx repete**, inclusive 4xx, com espera de 1, 2, 5, 15, 30 e depois 60 minutos. Nada é pulado: os eventos seguintes esperam. Com `413`, o próximo lote sai na hora com a metade dos eventos.
- **Trocar a URL** continua de onde parou e gera outro segredo; o anterior deixa de valer na hora.
- **Destino parado:** a retenção da trilha espera pelos eventos não enviados até 30 dias além do prazo. Depois apaga, e o painel mostra quantos se perderam.
- **Cópia já enviada é sua.** A exclusão de um titular troca o id dele por um pseudônimo na instância e no que ainda não saiu, mas não alcança o que o SIEM já recebeu.

## Trocar o token

Cada token é uma credencial da integração. Antes do vencimento, o owner clica em **Renovar** e recebe outro token da **mesma** integração: `session_id`, memória por `end_user`, orçamento e pedidos do titular continuam. O token anterior vale durante a sobreposição (7 dias por padrão), tempo para trocar a variável no seu sistema sem parar as chamadas. Depois dela, responde 401. A integração tem no máximo dois tokens ativos.

Não crie outra integração para trocar o token: o id novo é outra identidade, e os usuários finais recomeçam sem histórico.

## Limites

- `RUN_RATE_LIMIT_PER_MINUTE` execuções por minuto por token (60 por padrão); acima disso, 429.
- Orçamento mensal da integração (US$ 50 por padrão, com bloqueio), editável na página Integrações; estourado, o run volta bloqueado com `budget_exceeded`.
- O run tem o prazo do provedor (120 s por chamada ao modelo) e o limite de chamadas de tool do agente.

## Suíte de testes (CI de quem consome o agente)

Com a suíte liberada no token:

```
POST /api/v1/configs/{config_id}/eval-runs   {"target": "current"}  → 202 com o id
GET  /api/v1/configs/{config_id}/eval-runs/{id}                      → verdict: pass | fail
```

Vale para agente, time e workflow.

## Pedidos do titular

Com a opção ligada na integração, o token pede exportação e exclusão só do próprio titular (`integration:<id>` ou `integration:<id>:<end_user>`):

```
POST /api/v1/data-subjects/{user_id}/export
POST /api/v1/data-subjects/{user_id}/erase   {"confirm": "<o mesmo user_id>"}
```

Para um `end_user`, a consulta, a exportação e a exclusão incluem somente as sessões vinculadas a esse titular. Use `X-Automata-End-User` ao listar os pedidos e baixar a exportação dele. O mesmo cabeçalho pode acompanhar a criação do pedido e deve corresponder ao titular indicado na rota. Sem o cabeçalho, a lista e o download usam o titular do próprio token.

Enquanto a exclusão de um titular não termina, a exportação dele e novas execuções em nome dele respondem 409 (em stream, um evento de erro). A resposta que estava em andamento é cancelada. Tente de novo quando o pedido estiver `done`.

As rotas de titular aceitam 30 chamadas por minuto por integração, e até 10 exportações dela em andamento; acima disso, 429. Repetir uma exportação que ainda não terminou devolve o mesmo `id`.

As rotas acima não mudaram. Para juntar ids da sua integração num pedido só, mande até 10 no corpo:

```
POST /api/v1/data-subjects/inventory      {"user_ids": ["integration:<id>:ana", "integration:<id>:ana-app"]}
POST /api/v1/data-subject-requests        {"kind": "export", "user_ids": [...]}                    → 202
POST /api/v1/data-subject-requests        {"kind": "erase", "user_ids": [...], "confirm": [...]}   → 202
GET  /api/v1/data-subject-requests                                                                  → pedidos e situação
GET  /api/v1/data-subject-requests/{request_id}/download                                            → .json.gz
POST /api/v1/data-subject-requests/{request_id}/retry                                               → 202
GET  /api/v1/data-subject-requests/{request_id}/receipt                                             → comprovante em HTML
```

- Um id fora da sua integração recusa a lista inteira com 403; um id com formato errado, com 422 e o motivo.
- O pedido só fica `done` quando todos os ids terminaram. `subjects` traz a situação de cada um.
- O arquivo de um pedido com vários ids tem `subjects`, com um bloco por id no formato do arquivo de um id só.
- `retry` vale para pedido `failed` e exportação `expired`. O pedido novo traz `retry_of_id` e o mesmo prazo. Repetir a chamada devolve o mesmo pedido. Se a resposta for 422, a instância não tem mais o id: mande-o em `{"user_ids": [...]}` ou use `X-Automata-End-User`.
- O comprovante sai só da exclusão `done`. O SHA-256 do arquivo é igual a `receipt_sha256`.
- Com `X-Automata-End-User`, só aparecem pedidos em que todos os ids são daquela pessoa. Pedido com vários ids se consulta sem o cabeçalho.

## MCP

O endpoint `/mcp` usa Streamable HTTP. Instalações com OAuth configurado anunciam o provedor no desafio `WWW-Authenticate` e em `/.well-known/oauth-protected-resource/mcp`. Com as três URLs vazias e sem clientes OAuth configurados, o MCP legado continua aceitando o token de integração. Uma configuração OAuth parcial impede a inicialização.

### Configurar OAuth no servidor MCP

1. Configure um provedor OAuth confiável para emitir access tokens JWT RS256 com `typ: at+jwt`, o escopo `mcp:access` e audiência exclusiva igual à URL pública do MCP, por exemplo `https://api.exemplo.com/mcp`. Configure a validade no provedor para até cinco minutos. Para acesso delegado, configure Authorization Code com PKCE S256 no provedor e restrinja quem pode autorizar cada cliente. Para automação, use clientes confidenciais separados.
2. Configure `MCP_OAUTH_BASE_URL` com a origem pública, `MCP_OAUTH_ISSUER` com o valor exato de `iss` e `MCP_OAUTH_JWKS_URL` com o endpoint de chaves públicas. A origem deve encaminhar `/mcp` e `/.well-known/oauth-protected-resource/mcp` para a API. HTTPS é obrigatório, com HTTP em loopback permitido apenas em desenvolvimento.
3. Defina as permissões no Automata em `MCP_OAUTH_CLIENT_SCOPES`, um objeto JSON indexado pelo `client_id` emitido pelo provedor. Exemplo: `{"assistente-interno":["agents:123e4567-e89b-12d3-a456-426614174000:run"]}`. Use os IDs dos recursos e conceda somente os escopos necessários. O Automata aplica o escopo local a cada chamada de ferramenta. Todos os sujeitos do mesmo cliente recebem os mesmos escopos locais e têm sessões isoladas por sujeito.
4. No cliente MCP, use a URL pública terminada em `/mcp` como recurso OAuth e solicite `mcp:access`. Encaminhe o access token em `Authorization: Bearer <token>`. Em modo OAuth, tokens REST e PATs são recusados no MCP. A API REST continua usando os tokens já emitidos pelo Automata.

O servidor exige `iss`, `aud`, `exp`, `iat`, `sub`, `client_id` e `jti`. O limite entre emissão e expiração é de 300 segundos por padrão e pode ser ajustado até 900 segundos com `MCP_OAUTH_MAX_TOKEN_SECONDS`. Remover um cliente da configuração e reiniciar a API retira seu acesso, inclusive para tokens que ainda não expiraram. O limite de execuções também se aplica aos clientes OAuth. Os orçamentos por token da página Integrações valem para os tokens emitidos por ela.

## Erros

| Código | Quando |
|---|---|
| 401 | Token inválido, vencido, revogado ou com a sobreposição encerrada |
| 403 | Recurso não liberado na integração, ou versão específica sem `configs:write` |
| 409 | Aprovação com tool diferente da pendente, ou exclusão dos dados do titular em andamento |
| 429 | Limite de execuções por minuto, de chamadas às rotas de titular ou de exportações em andamento |
