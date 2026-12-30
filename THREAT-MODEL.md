# Threat model: Automata
<!-- threat-model-format: 1 -->

Rascunho de 2026-12-11, escrito a partir do código da `main` (`f5f1aa5`). O que leva `(assumido)` não está no repositório e precisa da confirmação do dono. Os títulos das seções e as chaves (`paths:`, `reached by:`, `Enforced:`) ficam como o formato da skill de auditoria pede.

## System
Painel para configurar, publicar, testar e operar agentes, times e workflows de IA sobre o Agno (AgentOS). API em FastAPI (`api/`), painel em Next.js com BFF (`web/`), Postgres com pgvector e Redis opcional.
Implantação single-tenant: uma instância por empresa cliente (ADR-0003), por `docker-compose.yml`. O Caddy publica o painel e, com `API_DOMAIN`, a API para integrações; a API não publica porta.
Quem opera a instância é a equipe da empresa cliente, com os papéis owner, editor e leitor.
Não vão para produção: `api/tests/**`, `web/e2e/**`, `scripts/**`, `docker-compose.dev.yml`, `docker-compose.demo.yml` e o modo replay da demo.

## Principals
- P1 Anônimo na internet. Controls: qualquer requisição ao painel, a `/api/v1/auth/*`, a `/hooks/*` e a `/mcp`. Trusted for: nada.
- P2 Remetente de canal (WhatsApp, Slack). Controls: o texto das mensagens que chegam pelo webhook do canal. Trusted for: conversar com o agente do canal; os dados dele são só dele.
- P3 Conteúdo de terceiros. Controls: páginas, arquivos e documentos de conectores indexados nas bases, resultados e descrições de ferramentas MCP, respostas de provedores. Trusted for: nada; é dado, nunca instrução.
- P4 Usuário final de uma integração. Controls: a mensagem e o `factory_input.end_user` que o sistema integrador repassa. Trusted for: a própria conversa e a própria memória.
- P11 Visitante de um link de teste. Controls: a mensagem e o comentário que manda pela página pública. Trusted for: a própria conversa com a versão daquele link.
- P12 Visitante do chat do site e a página do site que o mostra. Controls: a mensagem, o `Referer`, a credencial do visitante e, com a chave do canal, a identidade assinada. Trusted for: a própria conversa; a identidade, só com assinatura válida.
- P5 Token de integração (sistema da empresa). Controls: chamadas REST e `/mcp` com scopes por recurso (`agents:<id>:run`, `evals:<id>:run`, `data_subjects:request`). Trusted for: ler e rodar só os configs liberados.
- P6 Leitor (viewer). Controls: leituras no painel. Trusted for: configurações, métricas e suíte, sem conteúdo de conversa.
- P7 Editor. Controls: prompts, configs, bases, suíte, publicação e atendimento de conversas. Trusted for: tudo o que não é da instância (usuários, chaves, MCP, piso, orçamentos, trilha, titulares).
- P8 Owner. Controls: usuários, servidores MCP, chaves, piso de guardrails, orçamentos, titulares. Trusted for: tudo dentro da instância.
- P9 Operador da instância. Controls: variáveis de ambiente, compose, Caddy, chaves JWT e de cifra. Trusted for: tudo; está fora do modelo.
- P10 Provedores externos (OIDC, LLM, origem de conectores, servidor MCP). Controls: as respostas que mandam de volta. Trusted for: só o que a resposta assinada ou o TLS garante.

## Assets
- A1 Conversas, memórias e transcrições: dado pessoal de clientes finais (LGPD).
- A2 Segredos cifrados: headers MCP, credenciais de conectores e canais, segredos de webhook.
- A3 Chave privada JWT e sessões: quem tem assina como qualquer papel.
- A4 Configs publicados: um prompt ou uma ferramenta alterada vira o comportamento do agente em produção.
- A5 Gasto com provedores de LLM: orçamento, teto por run e limites de taxa.
- A6 Rede interna da instância: Postgres, Redis, metadados de nuvem, alcançáveis por SSRF.
- A7 Trilha de auditoria: prova de quem fez o quê.

## Wanted
- W1 Um principal menos confiável lê ou altera dado de outro: conversa, memória ou pedido de titular de outro usuário final, remetente de canal ou token. Where: S3, S4, S7, S8. Why: A1 e LGPD. (assumido)
- W2 Um papel ou token faz o que o scope não permite: leitor que escreve, editor que mexe em chave ou MCP, token de integração fora dos configs liberados, rota sem `require_scopes`. Where: S1, S3, S5. Why: o modelo de papéis é o controle central. (assumido)
- W3 Entrada de P1 a P4 que faz o agente usar uma ferramenta, vazar segredo ou contornar uma regra: injeção indireta por base, resultado de tool ou descrição MCP. Where: S4, S5, S6. Why: o produto roda ferramentas com credenciais. (assumido)
- W4 SSRF: uma URL controlada por usuário ou provedor faz a API conectar num endereço interno. Where: S5, S6, S7, S2. Why: A6. (assumido)
- W5 Sessão que deveria ter caído e continua valendo: logout, desativação, troca de papel ou de senha, chave anterior, SSO. Where: S2, S3. Why: A3. (assumido)
- W6 Webhook público aceito sem assinatura válida, ou que dispara trabalho caro sem limite. Where: S7. Why: P1 alcança sem login. (assumido)
- W7 Segredo cifrado ou credencial que aparece em claro: resposta, log, trace, trilha, exportação. Where: S4, S9, S3. Why: A2. (assumido)
- W8 Gasto sem limite por P1, P2, P4 ou P5: orçamento, teto ou limite de taxa contornado. Where: S3, S4, S7. Why: A5. (assumido)

## Not wanted
- N1 Imagem na mensagem ou no resultado de tool que não passa pelo classificador textual. Reason: risco aceito; quem precisa barrar desliga visão no agente. Source: ADR-0030.
- N2 Mensagens MCP sem assinatura e anti-replay. Reason: risco aceito; a spec não prevê, fica o TLS. Source: ADR-0047.
- N3 Replay de token de integração bearer dentro da validade. Reason: risco aceito; validade curta e revogação imediata mitigam. Source: ADR-0047.
- N4 Varredura de rede atrás de servidores MCP sem autenticação. Reason: tarefa de infraestrutura, fora do produto. Source: ADR-0047.

## Validation
- V1 Um achado nomeia o principal que envia, a requisição ou o conteúdo, o caminho do handler até a operação e o controle que falta ou falha.
- V2 Um achado de isolamento (W1) mostra o dado de outro principal saindo, não só a falta de um filtro que outro controle já cobre.
- V3 Um achado de injeção (W3) mostra a ação com efeito: tool chamada, dado vazado ou regra contornada. O modelo obedecer a um texto sem efeito não basta.
- V4 Negação de serviço conta quando P1, P2, P4 ou P5 causa, não quando só owner ou operador alcança. (assumido)
- V5 Para conferir: `cd api && uv run pytest` (testes e evals, Postgres por testcontainers); `pnpm --filter web test` no painel.

## Surfaces
### S1 Painel e BFF
- paths: `web/src/proxy.ts`, `web/src/app/api/**`, `web/src/lib/bff/**`, `web/next.config.ts`
- reached by: P1, P6, P7, P8
- input: cookie de sessão, `Origin`, corpo e caminho repassados à API, formulário de login e SSO
- invariants:
  - I1 Mutação com `Origin` de outro host recebe 403 antes de chegar à API. Enforced: `web/src/proxy.ts` `csrfCheck`.
  - I2 O BFF descarta `cookie` e os cabeçalhos de IP vindos do cliente e põe só o `Authorization: Bearer` do cookie. Enforced: `web/src/app/api/[...proxy]/route.ts` `forward`.
  - I3 O proxy genérico recusa `api/v1/auth/*`, que só as rotas próprias do BFF usam. Enforced: `web/src/app/api/[...proxy]/route.ts` `forward`.
  - I4 Token inválido ou vencido manda para `/login`; senha provisória manda para `/trocar-senha`. Enforced: `web/src/proxy.ts` `verifyToken`, `proxy`.
  - I5 O cookie de sessão é httpOnly, `sameSite=lax` e `secure` em produção. Enforced: `web/src/lib/bff/session-cookie.ts`.
- sinks: repasse à API com o token do usuário; redirecionamentos do login e do SSO

### S2 Login, senha e SSO
- paths: `api/app/routers/auth.py`, `api/app/auth.py`, `api/app/oidc.py`, `api/app/services/user.py`, `api/app/user_sessions.py`, `api/app/rate_limit.py`, `api/app/proxy.py`
- reached by: P1, P10
- input: e-mail e senha, token de reset, `code` e `state` do provedor, `id_token`, IP repassado
- invariants:
  - I1 O argon2 roda mesmo para e-mail inexistente. Enforced: `api/app/services/user.py`.
  - I2 Login, esqueci a senha, reset e SSO têm limite por IP (rede `/64` no IPv6); o login também por e-mail, com espera própria para a rede de onde a pessoa já entrou. O IP só vem de proxy confiável. Enforced: `api/app/rate_limit.py`, `api/app/proxy.py`.
  - I3 O `state` do SSO é de uso único e preso ao hash de um segredo do navegador; o `id_token` é conferido em algoritmo, audiência, emissor, validade, `nonce` e `azp`. Enforced: `api/app/oidc.py`.
  - I4 Conta nova ou ligada por e-mail no SSO exige e-mail verificado. Enforced: `api/app/services/user.py`.
  - I5 Token de reset vale 30 minutos e uma vez só. Enforced: `api/app/services/user.py`.
  - I6 Convite vale 72 horas e uma vez só, com o papel fixado por quem convidou, e a recusa não diz se a conta existe. Enforced: `api/app/services/user.py` `accept_invite`.
  - I7 A renovação confere conta, papel, corte e sessão no banco e nunca passa de 12 horas do login. Enforced: `api/app/user_sessions.py` `renew`.
- sinks: emissão de JWT; criação e ligação de conta; envio de e-mail

### S3 Rotas da API e do AgentOS
- paths: `api/app/routers/**`, `api/app/authz.py`, `api/app/integrations.py`, `api/app/main.py`, `api/app/audit.py`, `api/app/run_limit.py`, `api/app/websocket_guard.py`, `api/app/budget.py`, `api/app/caller_budget.py`
- reached by: P4, P5, P6, P7, P8
- input: JWT de usuário ou de integração, corpo e parâmetros das rotas `/api/v1` e das rotas do AgentOS
- invariants:
  - I1 Toda rota própria declara scope com `require_scopes` ou `require_resource_scope`; o teste de contrato varre as rotas. Enforced: `api/app/authz.py` `require_scopes`, `require_resource_scope`.
  - I2 Token com `jti` revogado, `iat` anterior ao corte do usuário ou de usuário removido é recusado. Enforced: `api/app/integrations.py` `RevokedTokens`, `RevocationMiddleware`.
  - I3 Token de integração só recebe scopes dos configs liberados hoje na integração, mesmo que o JWT traga outros. Enforced: `api/app/integrations.py` `integration_scopes`, `RevocationMiddleware`.
  - I4 Quem não é owner vê só as próprias aprovações e execuções. Enforced: `api/app/authz.py` `sees_everyone`.
  - I5 WebSocket recusado na API; runs com limite por chamador; orçamento conferido antes do run. Enforced: `api/app/websocket_guard.py` `NoWebSocketMiddleware`, `api/app/run_limit.py`, `api/app/budget.py`.
  - I6 Toda escrita e leitura sensível entra na trilha, sem o corpo. Enforced: `api/app/audit.py` `AuditMiddleware`.
- sinks: escrita de config, publicação, usuários, execução de agente, exportações

### S4 Execução de agente, time e workflow
- paths: `api/app/agents/**`, `api/app/guardrails/**`, `api/app/runtime_privacy.py`, `api/app/privacy.py`, `api/app/continue_guard.py`, `api/app/session_id.py`
- reached by: P2, P3, P4, P5, P7
- input: mensagem do usuário, histórico e memória, trechos de base, resultado de ferramenta, saída editada na aprovação
- invariants:
  - I1 O resultado de ferramenta chega ao modelo marcado como dado, não instrução. Enforced: `api/app/agents/factory.py` `TOOL_RESULT_NOTICE`.
  - I2 Resultado de ferramenta é examinado antes de voltar ao modelo; argumentos passam pela máscara e pelos termos bloqueados. Enforced: `api/app/guardrails/tool_results.py` `ToolScreen`, `api/app/guardrails/tool_args.py` `ArgumentGuard`.
  - I3 O stream público não leva texto antes do guardrail de saída, e a saída tem credenciais removidas. Enforced: `api/app/runtime_privacy.py` `RuntimePrivacyMiddleware`, `api/app/privacy.py` `protect_run_output`.
  - I4 O continue de um run pausado confere a tool pendente e quem pode aprovar. Enforced: `api/app/continue_guard.py` `ContinueGuardMiddleware`.
  - I5 A memória de um token de integração é separada por `end_user`; sem ele, não há memória. Enforced: `api/app/agents/factory.py`.
  - I6 Todo agente e líder de time herdam o piso de guardrails da instância. Enforced: `api/app/guardrails/instance.py`.
- sinks: chamada de ferramenta MCP, gravação de memória, resposta ao canal, custo no provedor

### S5 Ferramentas MCP e `/mcp`
- paths: `api/app/mcp/**`, `api/app/mcp_auth.py`, `api/app/routers/mcp_servers.py`, `api/app/routers/approvals.py`
- reached by: P3, P5, P8, P10
- input: URL e headers do servidor cadastrados pelo owner, descrições e schemas de ferramentas, resultados, tokens do `/mcp`
- invariants:
  - I1 A conexão de saída só vai a endereço global, no IP conferido. Enforced: `api/app/mcp/egress.py` `resolve_public`, `guarded_mcp_client`, `guarded_client`.
  - I2 Contrato de ferramenta mudado depois da aprovação é detectado. Enforced: `api/app/mcp/contracts.py` `changed_contract`.
  - I3 Ferramenta marcada sensível pausa o run para confirmação humana. Enforced: `api/app/agents/factory.py` `requires_confirmation`.
  - I4 O `/mcp` aceita JWT da API ou access token OAuth de emissor confiável, com scopes locais. Enforced: `api/app/mcp_auth.py` `JWTMCPAuth`, `OAuthMCPAuth`.
- sinks: requisição HTTP a servidor externo com credencial; ferramenta com efeito no mundo

### S6 Bases de conhecimento e conectores
- paths: `api/app/knowledge/**`, `api/app/routers/knowledge_bases.py`, `api/app/routers/knowledge_contents.py`, `api/app/routers/knowledge_connectors.py`
- reached by: P3, P7, P8
- input: arquivos enviados, URLs, arquivos de GitHub, S3, SharePoint, Drive e Cloud Storage, filtros por nome
- invariants:
  - I1 Toda busca de URL e de origem passa pela checagem de endereço público. Enforced: `api/app/knowledge/fetch.py` `fetch_url`, `api/app/mcp/egress.py` `check_url`.
  - I2 Upload com teto de tamanho; zip com teto de entradas e de tamanho descomprimido. Enforced: `api/app/routers/knowledge_contents.py` `_max_bytes`, `api/app/knowledge/ingest.py` `MAX_UNZIPPED_BYTES`, `MAX_ZIP_ENTRIES`.
  - I3 O filtro de nome não tem backtracking. Enforced: `api/app/knowledge/path_filter.py`.
  - I4 Trechos com cara de injeção ficam marcados como suspeitos. Enforced: `api/app/guardrails/tool_results.py` `suspect_count`.
- sinks: parsers de PDF, DOCX, HTML, YAML e zip; requisições a origens externas; embeddings pagos

### S7 Webhooks públicos e canais
- paths: `api/app/routers/channel_hooks.py`, `api/app/routers/connector_webhook.py`, `api/app/channels/**`, `web/src/app/hooks/**`, `api/app/routers/conversations.py`
- reached by: P1, P2, P10
- input: corpo cru e cabeçalho de assinatura dos webhooks de WhatsApp, Slack e das origens de conectores
- invariants:
  - I1 O webhook de canal só é aceito com assinatura HMAC válida do provedor. Enforced: `api/app/channels/providers.py` `whatsapp_signature_ok`, `slack_signature_ok`.
  - I2 O webhook de conector só é aceito com assinatura do segredo cifrado do conector. Enforced: `api/app/routers/connector_webhook.py` `signature_ok`.
  - I3 Corpo limitado na leitura e limite por IP antes do trabalho. Enforced: `api/app/routers/channel_hooks.py` `_body`, `_limit_ip`, `api/app/routers/connector_webhook.py` `_read_body`.
  - I4 Canal ou conector inexistente responde igual a assinatura errada. Enforced: `_not_found` nos dois routers.
- sinks: run de agente pago, resposta enviada ao remetente, sincronização de conector

### S11 Link de teste
- paths: `api/app/routers/share_public.py`, `api/app/routers/share_links.py`, `api/app/share/**`, `web/src/lib/bff/share.ts`, `web/src/app/api/share/**`, `web/src/app/teste/**`
- reached by: P1, P11, P7, P8
- input: segredo e senha do link, credencial do visitante, mensagem e comentário
- invariants:
  - I1 A conversa exige a credencial de um visitante daquele link; o id dele é gerado no servidor. Enforced: `api/app/share/links.py` `identify`, `enter`.
  - I2 O segredo, a senha e a credencial só ficam como hash e não aparecem em log, trilha, URL da API nem em resposta depois da criação. Enforced: `api/app/share/links.py`, `api/app/public_route.py` `PublicRoute`, `web/src/lib/bff/share.ts`.
  - I3 Mensagens e custo são conferidos no banco antes do run, com a linha do link travada. Enforced: `api/app/share/links.py` `reserve`, `api/app/share/budget.py` `ShareBudgetGuardrail`.
  - I4 O run usa a versão fixa, sem memória e sem ferramenta sob aprovação. Enforced: `api/app/share/chat.py` `_target`, `api/app/agents/factory.py` `load_version`.
  - I5 Link revogado, vencido, inexistente ou com segredo errado responde igual, e a revogação cancela a resposta em andamento. Enforced: `api/app/share/links.py` `unavailable`, `api/app/share/chat.py` `_run`.
- sinks: run de agente pago, ferramenta MCP aceita na criação, comentário lido pela equipe

### S12 Chat do site
- paths: `api/app/routers/widget_public.py`, `api/app/widget/**`, `api/app/public_route.py`, `api/app/channels/budget.py`, `web/public/widget.js`, `web/public/widget-chat.js`, `web/src/lib/bff/widget.ts`, `web/src/lib/bff/widget-frame.ts`, `web/src/app/widget/**`, `web/src/app/api/widget/**`, `web/next.config.ts`, `web/src/proxy.ts`
- reached by: P1, P8, P12
- input: id público do canal, `Referer` e `Origin`, prova de origem, identidade assinada, credencial do visitante, mensagem, `postMessage`
- invariants:
  - I1 Só `/widget/<id>` é enquadrável, e só pelos sites do canal ligado; todo o resto do painel responde com a proibição. Enforced: `web/next.config.ts` `headers`, `web/src/lib/bff/widget-frame.ts` `allowFrame`, `web/src/proxy.ts`.
  - I2 Sessão só abre com prova de origem emitida para o canal, com a lista conferida de novo. Não vale contra cliente HTTP forjado. Enforced: `api/app/widget/visitors.py` `issue_ticket`, `check_ticket`.
  - I3 O visitante só alcança a conversa do próprio id naquele canal. Enforced: `api/app/widget/visitors.py` `identify`, `api/app/widget/chat.py` `conversation_key`.
  - I4 Id anônimo é sorteado na API, e id identificado exige HMAC do canal, com até 10 minutos e uso único. Enforced: `api/app/widget/visitors.py` `person_of`, `enter`.
  - I5 O cookie do painel não é lido nem repassado, e toda escrita exige `Origin` do painel. Enforced: `web/src/lib/bff/widget.ts` `forwardWidget`, `web/src/lib/bff/visitor-api.ts` `callAsVisitor`.
  - I6 O gasto do canal é reservado no banco antes do run e conferido antes de cada agente ou etapa. Enforced: `api/app/channels/budget.py` `reserve`, `ChannelBudgetGuardrail`.
  - I7 Texto do modelo entra como texto, com link só `http(s)`; `postMessage` confere origem e janela dos dois lados. Enforced: `web/public/widget-chat.js` `writeText`, `web/public/widget.js`.
- sinks: run de agente pago por anônimo, resposta de atendente, memória do identificado

### S8 Titular e memória
- paths: `api/app/data_subjects.py`, `api/app/run_guard.py`, `api/app/data_subject_ids.py`, `api/app/erasure_receipt.py`, `api/app/routers/data_subjects.py`, `api/app/routers/memories.py`, `api/app/agents/memory.py`, `api/app/agents/memory_admin.py`, `api/app/retention.py`
- reached by: P4, P5, P7, P8
- input: id do titular, pedido de exportação ou exclusão, pedido pelo token de integração
- invariants:
  - I1 Token de integração só pede pelo próprio `integration:<id>`. Enforced: `api/app/routers/data_subjects.py`.
  - I2 A exportação lê só as sessões do titular. Enforced: `api/app/data_subjects.py` `_subject_session_ids`, `build_export`.
  - I3 A exclusão troca o id por hash no consumo e nos runs. Enforced: `api/app/data_subjects.py` `erase`, `pseudonym`.
  - I4 Cada id de um pedido com vários passa pela mesma regra do pedido de um id, e o pedido só aparece para o token quando todos os ids são dele. Enforced: `api/app/routers/data_subjects.py` `_checked_ids`, `_visible`.
  - I5 A exclusão só apaga depois de os runs do titular terem gravado, e um run novo é recusado enquanto ela roda. Enforced: `api/app/run_guard.py`, `api/app/channels/locks.py` `wait_for_channel_work`.
  - I6 Na conversa com várias pessoas, a exclusão segue o remetente de cada mensagem. Enforced: `api/app/channels/subject.py` `erase`.
- sinks: arquivo de exportação guardado por 7 dias; exclusão em massa

### S9 Segredos e chaves
- paths: `api/app/secrets.py`, `api/app/rotate_secrets.py`, `api/app/routers/key_rotation.py`, `api/app/settings.py`
- reached by: P8, P9
- input: chaves do ambiente, segredos cadastrados pelo owner
- invariants:
  - I1 Segredos ficam cifrados com Fernet, com a chave anterior só para decifrar. Enforced: `api/app/secrets.py` `_fernet`, `encrypt_json`.
  - I2 Rotas de segredo nunca devolvem o valor depois de gravado. Enforced: `api/app/schemas/mcp_server.py` (headers). (assumido para conectores, canais e webhooks)
- sinks: decifra para conectar em serviço externo

### S10 Implantação e CI
- paths: `docker-compose.yml`, `deploy/**`, `api/Dockerfile`, `web/Dockerfile`, `.github/workflows/**`, `.github/dependabot.yml`
- reached by: P9
- input: variáveis de ambiente, imagens, actions do CI
- invariants:
  - I1 A API não publica porta; o painel só escuta em 127.0.0.1 e entra pelo Caddy. Enforced: `docker-compose.yml`.
  - I2 Actions fixadas por SHA; `pip-audit` e `pnpm audit` no CI. Enforced: `.github/workflows/ci.yml`.
- sinks: imagem publicada; segredos do CI

## Global invariants
- G1 O navegador nunca fala direto com a API; todo acesso passa pelo BFF. Enforced: `web/src/app/api/[...proxy]/route.ts`.
- G2 Toda conexão de saída para endereço que um usuário ou provedor escolhe usa o cliente com IP fixado em endereço público. Enforced: `api/app/mcp/egress.py` `guarded_client`.
- G3 Nenhum segredo cifrado, token ou senha aparece em log, trace, trilha ou resposta. Enforced: `api/app/privacy.py` `redact_text`, `api/app/audit.py`.

- G4 A restauração autentica o arquivo cifrado e seu nome antes da validação do dump e da conexão ao banco. Controle: deploy/backup/backup_integrity.py (authenticate) e deploy/backup/restore.sh.
- G5 O reset da demo só abre SSH se o host corresponder à chave previamente verificada. Controle: .github/workflows/demo-reset.yml (Reset via SSH).

### Invariantes de aceite da Fase 59

Os controles abaixo passam a valer após a integração dos PRs indicados no roadmap.

- A: classificadores recebem blocos contíguos até o limite configurado. A triagem também lê o texto decodificado do JSON. Controles: guardrails/classifier.py (classify, aclassify), guardrails/input.py (json_texts) e guardrails/tool_results.py (by_terms).
- B: conta ligada ao SSO usa o provedor para autenticar. A troca de senha verifica o estado ativo. Controles: services/user.py (authenticate, sso_login, change_own_password).
- C: a emissão da sessão observa o estado da conta na mesma transação. O corte inclui seu instante exato. Controles: routers/auth.py (login, oidc_callback) e integrations.py (RevokedTokens.is_revoked).
- D: o painel limita o corpo por rota, e o login preserva o teto por IP conhecido. Controles: web/src/lib/bff/body.ts (boundedBody, bodyLimit, proxyPath) e routers/auth.py (login).
- E: downloads têm limite de leitura e descompressão. A ingestão confere se o conteúdo ainda existe antes de publicar trechos. Controles: knowledge/fetch.py (bounded_body) e knowledge/ingest.py (ingest).
- F: o canal atribui mensagens ao remetente. A retomada aguarda o prazo de processamento. Controles: channels/service.py (answer, _claim_stuck) e channels/subject.py (_messages_of).
- G: o orçamento exige preço para execuções com teto bloqueante. A retenção preserva a contabilização do período corrente. Controles: budget.py (require_prices) e retention.py (purge).
