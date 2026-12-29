# automata — api

API em Python sobre o Agno AgentOS.

## Dependências principais

| Pacote | Versão pinada | Licença |
|--------|--------------|---------|
| agno[os,mcp] | 3.2.1 | Apache 2.0 |
| psycopg[binary] | ≥3.2 | LGPL-3.0 |
| alembic | ≥1.14 | MIT |
| pydantic-settings | ≥2.7 | MIT |

A licença do Agno na versão 3.2.1 é **Apache 2.0**, confirmada em `github.com/agno-agi/agno/blob/main/LICENSE`. ADR-0007 registrava incerteza entre MPL-2.0 e Apache-2.0 — resolvida: é Apache 2.0, compatível com AGPL-3.0 para fins de distribuição.

## Rodando local

Para desenvolvimento, a API roda em Docker junto com o banco. A partir da raiz do repositório:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up
```

A API sobe em `http://localhost:8000` com hot-reload ativo e `APP_ENV=development`. As migrations rodam automaticamente no boot: o `entrypoint.sh` roda `python -m app.migrate`, que faz o `alembic upgrade head` e depois a migração do Agno (`app/agno_migrations.py`) num processo só, e então executa o `command:` do compose (sem ele, o `CMD` da imagem: uvicorn sem reload). Fora do override de dev a porta 8000 não é publicada.

O Alembic cuida só das tabelas do Automata. As do Agno, no schema `ai`, têm versão própria e são migradas pelo `MigrationManager` do Agno em `app/agno_migrations.py`. Na v3, os runs saíram do JSON da sessão para `ai.agno_runs`. A migração é idempotente e não apaga nada: a coluna antiga `runs` de `ai.agno_sessions` fica como backup. Removê-la (`cleanup_legacy_runs_column`) é decisão manual, depois de conferir o histórico e ter um backup restaurável.

Para rodar isolado (sem Docker), com banco já acessível via `DATABASE_URL`:

```bash
cd api
uv sync
APP_ENV=development uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

`/docs`, `/redoc` e `/openapi.json` só existem com `APP_ENV=development`; o padrão é `production`, que os desliga. Os tipos do painel não dependem dessas rotas: `scripts/export_openapi.py` gera o schema com `app.openapi()`.

## Evals de confiabilidade

Dois níveis de cobertura:

| Suite | Quando roda | Como rodar |
|---|---|---|
| Smoke | Todo PR (CI) | `pytest -m "not nightly"` |
| Noturna | Diariamente às 03:00 UTC | `pytest -m nightly` |

A suite smoke testa a lógica do `ReliabilityEval` com `RunOutput` construído manualmente — sem custo e sem dependência de credencial. A suite noturna chama LLM real (Claude Haiku) e verifica que o agente chama as tools esperadas. Requer `ANTHROPIC_API_KEY` no ambiente.

Arquivos:
- `tests/test_evals_smoke.py` — fixtures gravadas, sem LLM
- `tests/test_evals_nightly.py` — evals com LLM real, marcados `@pytest.mark.nightly`
- `tests/test_evals_guardrails.py` — 30 mensagens com a regra que deveria barrar cada uma ou nenhuma: CPF, CNPJ, cartão, e-mail e telefone; injeção em PT e EN; tópicos e tamanho. Um terço são casos que precisam passar (número de pedido, protocolo, "instruções para trocar a senha", "política de reembolso"). Sem LLM, roda em todo PR; mudou lista ou padrão, entra caso novo.
- `tests/test_evals_workflows.py` — regras de condição sobre respostas reais de triagem e mensagens de cliente, condição que lê a resposta do ramo e não o resumo que o Agno põe depois de um paralelo, parada de repetição e estrutura aceita ou recusada (o workflow do critério de aceite, 3 níveis, 30 etapas, terminar em paralelo, regra sem texto). Casos de limite documentam o que regra por texto não resolve: "não quero reembolso" casa com `contém reembolso`, e "reembolsado" não. Sem LLM, roda em todo PR.
- `tests/test_evals_suite.py` — a suíte de testes por agente sobre ela mesma: scorer de texto sobre respostas reais, montagem do `Case` do Agno (juiz só quando há modelo, nunca no modo demo; caso só com juiz indisponível não monta o agente), tradução do `CaseResult` em status (erro e timeout viram `error`), veredito do gate (não avaliado trava, execução rodando ou falha também) e comparação entre execuções. Sem banco nem LLM, roda em todo PR.
- `tests/test_evals_retrieval.py` — recuperação das bases de conhecimento sobre os documentos e perguntas de `app/knowledge/demo_content.py`: o documento certo precisa voltar entre os 3 primeiros trechos. A versão literal roda em todo PR com o embedder local; a semântica (perguntas com outras palavras) roda na noturna com a Voyage, exige `VOYAGE_API_KEY` e aceita recall@3 de 80%.
- `tests/test_audio_no_whatsapp.py` e `tests/test_modelos_de_mensagem.py` — áudio e modelos do WhatsApp (ADR-0061), com Meta e OpenAI falsas.
- `tests/test_chat_do_site.py` — chat do site (ADR-0060): origem, sessão, isolamento, identidade assinada, atendente, titular, limites e teto com respostas simultâneas.
- `tests/test_evals_canais.py` — canais de conversa (ADR-0044) pelo webhook assinado, com o provedor falso. No WhatsApp, o segundo turno chega ao modelo com o primeiro. Com canário em 50%, 16 pessoas se dividem entre as versões e cada uma fica na mesma. Um time responde no Slack, em mensagem direta, sem thread. Guardrail que bloqueia CPF responde com a mensagem de bloqueio. A 21ª mensagem de uma pessoa no minuto fica ignorada. Duas mensagens simultâneas de uma pessoa nova abrem uma conversa só.
- `tests/test_evals_otel_e_csv.py` — traces por OTLP e casos por CSV (ADR-0043). Um run do agente chega a um coletor OTLP/HTTP local, em protobuf, com `service.name` e os ids do run e sem a mensagem nem a resposta; com o conteúdo liberado, a mensagem chega. Um workflow com checagem de etapas exclusivas e de texto numa etapa vai para CSV e volta igual noutro workflow. Uma planilha do Excel com 12 linhas e três erros aponta as linhas 5, 9 e 12 e não grava nada.
- `tests/test_evals_sso.py` — login por SSO (ADR-0042) com provedor falso. Chave ES256 e papel em `public_metadata.role`, no formato do Clerk. O provedor troca a chave e o `kid` novo busca o JWKS de novo, sem reiniciar. Duas audiências só valem com `azp` deste cliente. Discovery com outro issuer dá 502 e JWKS fora do ar dá 401, os dois com mensagem. Provedor em `localhost` é barrado pelo `guarded_client` de verdade. O login não entra na trilha de auditoria.
- `tests/test_evals_auditoria.py` — trilha de auditoria (ADR-0041) com JWT de verdade. Uma bateria com prompt, cabeçalho de servidor MCP, senha, e-mail e token emitido não deixa nenhum deles em `audit_event`. Rebaixar usuário guarda o papel antes e depois com o autor. O `continue` de aprovação entra mesmo recusado. Leitura e login não entram. A exclusão do titular troca o id dele pelo pseudônimo nas linhas em que ele agiu.
- `tests/test_evals_canario.py` — liberação gradual (ADR-0040) pela rota do AgentOS. 120 conversas com canário em 25% caem entre 15 e 45 na versão nova, e a segunda mensagem fica na versão da primeira. O líder do time segue o canário e o membro não tem canário próprio. O modo teste com `factory_input.version_id` nunca cai no canário. Publicar no meio do canário manda tudo para a vigente nova. A comparação ignora run de antes do início do canário.
- `tests/test_evals_titular.py` — direitos do titular e máscara própria (ADR-0032). Sem banco: formatos reais de matrícula, contrato e protocolo que nunca passam inteiros, o que não pode ser pego (prefixo dentro de outra palavra, data, número curto), CPF e cartão com o rótulo do documento, dez padrões em texto hostil de 100 mil caracteres e a memória mascarando pelos padrões do agente que gravou. Com Postgres: a exclusão completa não deixa nada do titular, não muda o de outro, mantém runs, tokens e custo das métricas, desliga o caso de teste, invalida a exportação pendente e roda de novo sem erro. O orçamento fica com o pseudônimo. Um id com aspas e ponto e vírgula é exportado e apagado sem tocar ninguém.
- `tests/test_evals_filtros.py`: cross-encoder e filtros (ADR-0033).
  - Sem banco: todo modelo oferecido tem preço, a matriz de filtro aceito e ignorado (valor exato, campo inexistente), aspas no valor não quebram a descrição da tool, campos fora da regra são recusados, o lote de candidatos cresce com o cross-encoder e falha do provedor levanta para a busca seguir sem ele.
  - Com Postgres: três manuais de planos parecidos. O filtro nunca traz o manual de outro plano, dois campos combinam, e um filtro errado cai na busca sem filtro em vez de "nada encontrado".
  - A noturna de estratégias compara também o cross-encoder do Cohere (sozinho e com MMR) quando há `COHERE_API_KEY`.
- `tests/test_evals_guardrails_da_instancia.py`: piso da instância e classificador na saída (ADR-0034).
  - Para 64 pares de piso e agente e as mensagens do eval de guardrails, o efetivo barra tudo o que cada lado barraria sozinho e mascara tudo o que cada lado mascararia.
  - Sem piso, ou com piso vazio, o agente fica igual.
  - Na noturna, com `ANTHROPIC_API_KEY`, o classificador da saída julga seis respostas, entre vazamentos do prompt e recusas legítimas, e aceita um erro.
- `tests/test_evals_memoria_time.py`: memória em time e resumo com modelo próprio (ADR-0035).
  - Dono da memória em cada combinação de `agent_id` e `team_id`.
  - O time lê pelo `team_id` e nunca pelo `agent_id`, e o contrário vale para o agente.
  - Time sem usuário fica sem memória.
  - A máscara usa os padrões próprios do time, e não os de outro dono.
  - O modelo do resumo herda o retry da versão.
- `tests/test_evals_titular_por_token.py`: pedido do titular por token e pelo próprio usuário (ADR-0036).
- `tests/test_titular_varios_ids.py`: pedido com vários ids, falha parcial, refazer uma vez só, isolamento do token pela lista, comprovante estável e pedido anterior à migração (ADR-0067).
  - Matriz de acesso: só o owner e o token com a opção pedem. Editor, viewer, token sem a opção e token de agente recebem 403, e só o owner vê todos os pedidos.
  - A opção só entra no token quando é pedida.
  - Origem pelo ator.
  - Prazo lido do ambiente.
- `tests/test_evals_operacao.py`: fila, conciliação e e-mail (ADR-0037).
  - Matriz de decisão do retry, de 0 a 2 repetições por tentativa. Falha de mais de 24 h não é retomada no deploy.
  - Centavos da Anthropic e dólares da OpenAI.
  - O status do e-mail nunca traz a mensagem do servidor, e sem SMTP recusa sem tentar.
- `tests/test_evals_workflow_e_suite.py`: roteador, entrada por etapa e suíte por etapa (ADR-0038).
  - Roteador: regra sobre a mensagem e sobre a saída anterior, a ordem decidindo o empate, o padrão e o caso sem padrão.
  - Entrada da etapa: a anterior é a saída mais funda, não a frase-resumo do paralelo. `{etapa:Nome}` acha etapa dentro de contêiner, e etapa inexistente fica vazia.
  - Checagem numa etapa: etapa que não rodou falha.
  - Regras do caso: contexto exige histórico, etapa só em workflow, etapa inexistente.
- `.github/workflows/evals-nightly.yml` — workflow agendado

## Metering

`GET /api/v1/usage/rollup?period=YYYYMM&agent_id=<uuid>` — retorna consumo agregado por agente no período.

O rollup agrega tokens e custo por `(agent_config_id, period)`. Campos: `run_count`, `input_tokens`, `output_tokens`, `total_tokens`, `cost`.

**Pool e limites** (Fase 44): `DB_POOL_SIZE` (10) e `DB_MAX_OVERFLOW` (20) por processo, divididos com o `PostgresDb` do AgentOS e da fila durável, que usam o mesmo engine (OPS-09); o padrão anterior (5 + 10) era menor que os executores que usam o banco. O Redis do limite de chamadas tem timeout de 2 s. O período das métricas fica entre 1 e 366 dias. Sem o worker de ingestão, as sincronizações agendadas rodam num executor próprio de 2 threads, longe das que montam os agentes e gravam os runs. A suíte em `queued` ou `running` só é dada como interrompida sem nenhum caso terminar há 15 minutos (`eval_run.heartbeat_at`, migration 0053), no boot e a cada rodada do poller, e não falha mais a suíte que outra réplica está rodando.

**Conexões** (Fase 44): o `PgVector` de cada base e o `PostgresDb` do `get_db()` usam o engine da API (`db_engine=get_engine()`). Com `db_url`, cada busca, ingestão e sugestão de caso abria um engine e um pool novos, nunca descartados.

**Poller de orçamento** (Fase 44): sem destino para os eventos de orçamento, não soma nada. Com destino, soma o mês de todos os configs, e de todos os titulares com orçamento, numa consulta agrupada cada.

**Índices de consumo** (migration 0052, Fase 44): `usage_event.run_id`, para o consumo das etapas filhas do workflow; `(period, agent_config_id)` e `(user_id, period)` com `INCLUDE (cost)`, para a soma do orçamento sair só do índice; `agent_run (agent_config_id, created_at) WHERE eval_run_id IS NULL`, para a lista de execuções e as métricas por agente; e `embedding_usage (base_id) INCLUDE (tokens, cost)`. Criados com `CONCURRENTLY`, fora da transação.

**Conciliação** (ADR-0037, `app/reconciliation.py`, migration 0047 `provider_cost`):
- Fonte: com `ANTHROPIC_ADMIN_KEY` ou `OPENAI_ADMIN_KEY`, o poller de avisos busca de hora em hora o custo dos últimos 3 dias de cada provedor e grava por dia.
  - Anthropic: `/v1/organizations/cost_report`, valor em centavos.
  - OpenAI: `/v1/organization/costs`, valor em dólares.
  - Paginação pelo `next_page`. Falha do provedor fica no log só com o tipo do erro.
- Comparação: `GET /api/v1/metrics/reconciliation?days=30` compara, por dia e provedor, o informado com o estimado (`usage_event` mais embedding dos modelos do provedor, pelo prefixo do id).
- O estimado filtra por intervalo em `created_at`, que usa o índice; com `date()` no filtro era seq scan a cada minuto (Fase 44).
- Aviso: dia fechado com diferença acima de `RECONCILIATION_ALERT_PERCENT` (20) e pelo menos US$ 1 informado gera `cost.divergence`, uma vez por provedor e dia.

`GET /api/v1/metrics/timeseries?period=30d|start=&end=&agent_id=<uuid>` — um ponto por dia (UTC) com `total_runs`, `error_count`, `p50_ms`, `p95_ms`, `total_tokens` e `total_cost`. Dia sem execução vem zerado, com latência e custo nulos. Limite de 366 dias. Alimenta os gráficos do analytics e da aba Desempenho do agente.

## Runtime de agentes

- **Factory por request** (`app/agents/factory.py`): lê a versão vigente (ou a `version_id` do modo teste, que precisa ser do mesmo agente — outra versão dá 400) e monta o `Agent`. Leitura do banco fora do event loop.
- **Histórico da sessão**: agente e líder de time levam ao modelo os últimos 5 turnos da mesma `session_id` (`add_history_to_context`, `HISTORY_RUNS` na factory). O padrão do Agno é não levar nenhum, e até a Fase 17 cada mensagem de uma conversa chegava sozinha ao modelo. O histórico sai do banco que o `AgentFactory` injeta no agente, então um `Agent` montado sem `db` não tem memória.
- **Compactação de conversa** (ADR-0019): `conversation` no payload versionado, desligado por padrão. Com `compaction: true`, a factory liga a `Compaction` do Agno com `compact_at_tokens` (padrão 16 mil, de 4 mil a 128 mil), `keep_recent_runs` (turnos inteiros, padrão 3), `summary_instructions` e `search_history`, a tool de busca no histórico compactado. Acima do limite, os turnos antigos viram um resumo feito pelo modelo do próprio agente, e o consumo dele entra nos totais do run. Com a compactação ligada, a janela vai até o limite, e o `HISTORY_RUNS` deixa de valer. `summary_model` (ADR-0035), da matriz e vazio por padrão, escreve o resumo no lugar do modelo do agente, sem extended thinking e com o retry da versão. O consumo dele entra em `RunMetrics.details["compaction_model"]` com o id próprio, e o `run_cost` precifica por esse id. No modo demo vale o modelo do agente. Só agente: o `Team` do Agno 3.2.1 não aceita, e time com a opção dá erro na escrita.
- **Controle do run** (ADR-0027): seção `run` no payload versionado, com padrão vazio (menos o prazo da aprovação). `tool_call_limit` (de 1 a 100) limita as chamadas de tool por run no agente e no líder do time. Cada chamada além dele volta ao modelo como erro de limite, sem executar, e o modelo responde com o que tem. Workflow recusa a seção na escrita, porque cada etapa usa a do próprio agente. Todo modelo sai de `resolve_model` com prazo de 120 s e uma nova tentativa do SDK (os SDKs esperavam 600 s com duas); embedders têm 30 s e uma nova tentativa, o cross-encoder da Cohere 30 s e o S3 10 s para conectar e 60 s para ler (Fase 51). `provider_retries` (de 0 a 3) vira o `Model.retries` com espera de 1, 2 e 4 s, por cima da tentativa do SDK. Ele repete só a chamada ao provedor que falhou, nunca o run, cujas tools MCP não são idempotentes. `fallback_models` aceita até dois modelos da matriz, usados em ordem em erro do provedor (5xx e rede) e em 429. Erro 400, 401 ou 403 não troca de modelo. A reserva precisa ser diferente do principal e suportar as capabilities ligadas no agente. O custo do run é somado por modelo a partir de `RunMetrics.details`, e o `agent_run.model_id` guarda o modelo que respondeu. No modo de demonstração, retry e reserva não se aplicam. `compress_tool_results` (ADR-0029), vazio por padrão, vira um `CompressionManager` do Agno no agente e no líder do time. Ele resume os resultados de tool quando há `after_results` deles ainda inteiros no contexto (de 1 a 10, padrão 3) ou quando o contexto passa de `token_limit` tokens. O resumo é feito pelo `model_id` da matriz, sem extended thinking e com o retry da versão; vazio, usa o modelo do agente. Membro de time segue a própria configuração. O consumo da compressão entra no `RunMetrics.details` como `compression_model` e sai no custo do run e no orçamento. No modo de demonstração a compressão não se aplica. `approval_timeout_hours` (ADR-0049), de 1 a 720 e 72 por padrão, é o prazo da aprovação de tool; `null` é sem prazo. `max_cost_usd` (ADR-0031), de 0,01 a 100 e vazio por padrão, é o teto de custo das chamadas ao modelo do run. Um gancho de tool (`app/agents/run_cost.py`) roda antes do exame de tool, soma os tokens das mensagens do assistente em `run_context.messages`, precifica pela tabela do modelo do agente e, ao passar do teto, não roda a tool e levanta `StopAgentRun`. Como o Agno não chama o modelo de novo, o tracking põe a mensagem do teto no lugar da resposta vazia, ou a emite como `RunContent` no stream. O run fica `success` com `agent_run.stop_reason = run_cost_limit` (migration 0040), que aparece em `GET /configs/{id}/runs` e não conta na taxa de erro. O teto não soma classificador, HyDE, compressão nem membros de time, que entram no orçamento mensal.
- **Saída estruturada** (ADR-0027): `output_schema` no payload, com JSON Schema de raiz `object`, até 32 KB, validado na escrita (Draft 2020-12). A escrita também expande os `$ref` e recusa o schema que passa de 2 mil nós ou 32 níveis. Ela recusa ainda `$ref` que não seja local (`#/...`) ou que forme ciclo, e `pattern` com mais de 200 caracteres ou com quantificador aninhado, porque o tamanho em bytes não limita o custo de validar (auditoria da Fase 33). Na suíte, a conferência roda fora do event loop, com prazo de 5 s e resposta de até 200 mil caracteres. Estourar o prazo, ou um schema gravado antes que não resolve, falha o caso com o motivo. Exige a capability `structured_output` ligada, o que valida o modelo e as reservas contra a matriz. O agente e o líder do time devolvem objeto em vez de texto. O guardrail de saída serializa o objeto para procurar dado pessoal e termo proibido, e as checagens de texto da suíte também olham o JSON serializado. Workflow recusa o campo.
- **Memória do usuário** (ADR-0025, `app/agents/memory.py`): `memory` no payload versionado, com `enabled` (desligado por padrão), `instructions` (até 500, o que vale lembrar) e `retention_days` (1 a 365, padrão 90). Ligada, o agente usa o `update_memory_on_run` do Agno: no fim do run, o modelo do próprio agente extrai fatos sobre o usuário, e o consumo entra no run. Diferenças do padrão do Agno: o `AgentMemoryManager` lê pelo par usuário e agente, porque o do Agno lê só por usuário e mostraria a um agente o que o outro guardou; run sem `user_id`, run de token de integração sem `factory_input.end_user` (`integration:<id>` é um id só para todos os usuários finais do sistema integrado; com `end_user` a memória é de `integration:<id>:<end_user>`, ADR-0045) e run da suíte de testes ficam sem memória, porque o Agno usaria o usuário `"default"` para todos os anônimos; o banco da memória (`MaskingDb`) mascara PII de todos os tipos, e os padrões próprios do agente que gravou (`guardrails.pii.custom`, ADR-0032), no texto e na mensagem de origem antes de gravar, e as instruções de captura proíbem documento, cartão, senha e dado de saúde. As memórias ficam na tabela do Agno (`agno_memories`).
  - Time (ADR-0035): o líder grava com `team_id`, e o manager lê pelo par usuário e dono (`agent_id` ou `team_id`, `owner_of`). Assim um time não vê a memória dos agentes, nem um agente a do time. A máscara com padrões próprios, a retenção e as rotas `/configs/{id}/memories` e `/me/memories` tratam os dois donos. Os membros não ganham memória própria dentro do time. Workflow com a opção dá erro na escrita.
  - Retenção e exclusão (`app/agents/memory_admin.py`): de hora em hora, o poller apaga as memórias de cada agente mais velhas que o `retention_days` da versão vigente, contando da última atualização, com um `DELETE` direto na tabela do Agno por agente ou time (Fase 44). Desligar a memória não apaga nada; o que foi guardado vence pelo prazo. O owner vê e apaga por agente em `/api/v1/configs/{id}/memories` (`?user_id=` filtra; `DELETE` com `user_id` apaga tudo do usuário naquele agente). Cada usuário vê as próprias, com o nome do agente, e apaga uma ou todas em `/api/v1/me/memories`. Memória de outra pessoa responde 404.
- **Registro sem restart** (`app/agents/registry.py`): a lista de agentes do AgentOS é sincronizada com os configs que têm versão vigente ou rascunho no boot, logo após cada publicação e, com TTL de 5 s, antes de requests a `/agents`, `/teams`, `/mcp` e `/config` — o que cobre publicações feitas em outro worker. Config só com rascunho entra para o modo teste rodar o rascunho antes da primeira publicação (`factory_input.version_id`, com `configs:write`); sem versão pedida, a factory responde 400 (Fase 51).
- **Lifespan do AgentOS**: o AgentOS fica montado dentro do app externo, que tem as rotas públicas (`/login`, `/health`), e o Starlette não roda lifespan de app montado. O lifespan do app externo (`_lifespan_for` em `app/main.py`) entra no do AgentOS. Sem isso, o servidor MCP (`/mcp`) respondia 500, "Task group is not initialized", e o provisionamento do banco, a fila de background e o cliente HTTP do Agno não subiam. A telemetria de lançamento do AgentOS fica desligada (`telemetry=False`).
- **Fila durável** (ADR-0020): run com `background=true` vira uma linha em `ai.agno_jobs`, a fila durável do Agno no Postgres da instância (`background_queue` em `app/background.py`). O worker sobe no lifespan do AgentOS, um por réplica, e resolve o agente pelo nosso factory. É uma tentativa só, porque tool com efeito pode ter rodado antes da queda, e 15 minutos por execução. Os dois valores ficam fixos no código, porque o Agno exige o mesmo valor em todas as réplicas. Com `REDIS_URL`, cancelar e acompanhar o stream funcionam de qualquer réplica. `BACKGROUND_QUEUE_DURABLE=false` volta às tasks em memória. Mais de mil pendentes dão 429.
  - Painel da fila (ADR-0037, scope `queue:admin`, `app/job_queue.py`): `GET /api/v1/queue` traz a contagem por situação, o job na fila mais antigo e os últimos 50 jobs com o nome do config. `POST /api/v1/queue/jobs/{id}/requeue` usa o `requeue_job` do Agno, só para job que falhou ou foi cancelado, e responde 409 nos outros. Com a fila em memória, `durable: false`.
  - Retry do agente idempotente: com `run.background_retries` (0 a 2) no agente ou time, o poller de avisos dá requeue no job que falhou nas últimas 24 h enquanto `attempt <= background_retries`. O job que falha de vez gera `job.failed` uma vez (janela com o começo do id do job).
- **Registro de execução** (`app/agents/tracking.py`): o `TrackedAgent` envolve `arun` e `acontinue_run` e grava em `agent_run` o desfecho real — `success`, `error`, `cancelled` ou `paused` — com duração e erro, e em `usage_event` os tokens e o custo, na mesma transação. Run pausado e retomado atualiza a mesma linha (por `run_id`). Post-hooks do Agno não serviam: só rodam quando o run termina bem. Runs com `background=true` também são registrados: o worker da fila durável roda o mesmo agente do factory.
- **Custo estimado** (ADR-0021, `app/pricing.py`): o Agno só preenche `metrics.cost` quando o provedor informa, e a Anthropic e a OpenAI devolvem só tokens. Sem custo informado, o tracking, o juiz da suíte e o HyDE calculam pelos tokens com o preço de referência de cada modelo, em dólar por milhão. `MODEL_PRICES` (JSON) sobrescreve modelo a modelo, e um JSON inválido cai na tabela com aviso no log. Modelo sem preço fica sem custo, sem valor inventado. Haiku 5.5 e GPT-6 têm outra faixa em prompt longo e saem com o custo já em cada chamada (ADR-0068, `app/agents/provider_models.py`). `GET /api/v1/models/prices` devolve a tabela em uso.
- **Liberação gradual** (ADR-0040, `app/agents/canary.py`, `app/routers/canary.py`, migration 0054): `POST /api/v1/configs/{id}/canary` liga o canário com `percent` de 1 a 50. Sem `version_id`, publica o rascunho como versão nova sem mover a vigente, com o gate da suíte quando `require_passing_evals` está ligado; com `version_id`, usa outra versão já publicada do config. A conversa sem versão pedida cai no canário quando `sha256(config_id:session_id) mod 100` fica abaixo do percentual, então a mesma sessão fica sempre na mesma versão; sem sessão, o sorteio é por run. O modo teste, que pede a versão, não passa pelo canário. Vale só para o agente e o líder de time que atendem a conversa (`load_version(..., canary=True)`): membro de time, etapa de workflow e suíte seguem a vigente; workflow recebe 422. O Agno monta o agente antes de gerar a sessão de uma conversa nova, então o `SessionIdMiddleware` (`app/session_id.py`) gera o `session_id` e põe em `request.state` quando o form de `POST /agents|teams/{id}/runs` não traz um (corpo até 10 MB), e a primeira mensagem já cai na versão da conversa (Fase 49). Iniciar, ajustar, promover e desligar o canário, publicar e fazer rollback travam a linha do config (`FOR UPDATE`), e a comparação ignora run filho (`parent_run_id`). O número da versão é único por config (migration 0061) e a criação trava a linha do config, para dois editores salvando juntos não repetirem o número (OPS-11). `agent_run.version_id` grava a versão que respondeu, com índice `(version_id, created_at)`. `GET` compara vigente e canário desde o início: runs de conversa, erros, p50 e p95 de duração, custo médio e a última suíte de cada versão. `PATCH` muda o percentual, `POST .../promote` move a vigente para o canário e `DELETE` desliga; os três respondem 409 sem canário ligado. Publicar ou fazer rollback também desliga. Ler pede `configs:read`; o resto, `configs:publish`.
- **Ciclo de vida** (ADR-0055, `app/routers/config_lifecycle.py`, migration 0081): `duplicate` cria um config com o rascunho da origem, ou a vigente dela. `archive` grava `agent_config.archived_at`: o config sai das listas (`?archived=true` mostra só os arquivados), do AgentOS, do `/mcp` e da contagem de `PLAN_MAX_CONFIGS`, e responde 409 enquanto um time, workflow, canal, integração não revogada ou aprovação pendente depender dele, com a lista. O agendamento da suíte fica parado até desarquivar. `export` devolve um JSON com `format_version`, o payload e o que ele cita, por slug; `import/preview` diz o que entra, o que é aproveitado e o que falta, e `import` grava tudo como rascunho numa transação só. `publish` aceita `label`, a nota da versão.
- **Orçamento mensal** (ADR-0021, `app/budget.py`): `GET`/`PUT /api/v1/configs/{id}/budget` com limite em dólar, aviso em % (padrão 80) e bloqueio opcional. Fica no `agent_config`, fora da versão. O gasto é a soma do `usage_event` do config no mês corrente, com testes e HyDE. Com bloqueio ligado, um hook antes dos guardrails barra o run como `blocked` (`budget_exceeded`) sem chamar o modelo, com cache de 30 s do gasto. Membro de time não tem orçamento próprio: conta no time. Ler pede `metrics:read`; mudar, `configs:write`.
- **Orçamento de workflow** (ADR-0065, `app/workflow_budget.py`): a mesma rota. O gasto soma o `usage_event` com `workflow_config_id` do fluxo, e o bloqueio é conferido antes do início e de cada etapa. O run barrado fica `blocked` com `block_detail.scope = workflow` e a etapa.
- **Direitos do titular** (ADR-0032, `app/data_subjects.py`, migration 0042): O owner administra pedidos. Usuários do painel podem pedir os próprios dados, e tokens com `data_subjects:request` acessam o próprio identificador e seus usuários finais.
  - `GET /api/v1/data-subjects/{user_id}` conta as linhas dele nas tabelas do Agno que têm `user_id` (sessões, runs, memórias, aprovações, resultados de tool, traces, jobs, runs de suíte, aprendizados, métricas e as métricas diárias por usuário e por componente do Agno 3.2), mais as transcrições e os resumos de compactação das sessões dele, que não têm `user_id` obrigatório e entram pela sessão na contagem, na exportação e na exclusão, em `agent_run` e em `usage_event`. As tabelas do Agno são lidas por SQL no schema `ai`, com os nomes do próprio `PostgresDb`, e tabela ainda não criada conta zero.
  - `POST .../export` (202) gera em background um JSON com essas linhas, os spans dos traces, os runs registrados e o consumo por mês, compactado com gzip em `data_subject_request` por 7 dias.
  - `GET /api/v1/data-subject-requests` lista os pedidos, e `GET .../{id}/download` baixa o `.json.gz` com `Cache-Control: no-store`.
  - Arquivo vencido sai do banco junto com o id em claro, e fica só o sha256.
  - Pedido de exportação ou exclusão parado em `pending` ou `running` há mais de 1 hora (a API reiniciou no meio, e a exclusão não guarda o id para repetir) vira `failed` na rodada do poller, e o aviso de falha pede para refazer (OPS-07).
  - Com exclusão do mesmo titular em andamento, `POST .../export` e os runs dele respondem 409. A exclusão cancela os runs em andamento neste processo e espera a trava deles (`app/run_guard.py`), por até 2 minutos.
  - `POST .../erase` (202) exige `{"confirm": "<o mesmo user_id>"}` (422 sem ele). Em background e numa transação, apaga por SQL as sessões do titular com runs, transcrições e compactações, e com o `user_id` as memórias, aprovações, resultados de tool, traces com spans, jobs, runs de suíte, aprendizados e métricas do Agno.
  - No `agent_run` e no `usage_event`, o `user_id` vira `apagado:<16 do sha256>`, e `review_log`, `screened_tools` e `block_detail` são limpos. As métricas e o custo continuam batendo.
  - Também tira o `source_run_id` dos casos de teste criados de conversas dele.
  - O pedido nunca guarda o id em claro (o background o recebe só como argumento), e as exportações pendentes do mesmo titular perdem o arquivo. A exportação que estava rodando quando chegou a exclusão não grava o arquivo, e a que estava na fila vira `expired` (Fase 43).
  - O `agent_run` do titular fica com o pseudônimo e sem `review_log`, `screened_tools`, `block_detail`, `pending_tools`, `pending_steps` e `error`, que a exportação também leva. O orçamento do titular (ADR-0031) não sai: troca o id pelo pseudônimo, e o gasto do mês soma os dois, então a exclusão não libera quem estourou o orçamento (Fase 43).
  - Pedido por integração e pelo próprio usuário (ADR-0036, migration 0045 `source`).
    - Token de integração: com `data_subjects: true` na emissão, ganha o scope `data_subjects:request`. Usa as mesmas rotas, apenas para `integration:<id>` e `integration:<id>:<end_user>` do seu namespace. Lista e baixa apenas os pedidos que fez.
    - Usuário do painel: usa `GET /api/v1/me/data`, `POST /me/data/export` e `POST /me/data/erase` (exige o e-mail da conta em `confirm`), além de `GET /me/data/requests` e `.../{id}/download`. Os pedidos ficam com `source = self` e são do `sub` do token. Token de integração recebe 401 nessas rotas.
    - A conta do painel continua depois da exclusão.
  - Prazo (ADR-0036, migration 0046): `due_at` é a criação mais `DATA_SUBJECT_DEADLINE_DAYS` (15). O poller de avisos manda `data_subject.failed` uma vez por pedido que falhou. O texto pede para refazer o pedido na página Titulares. Manda também `data_subject.due` uma vez por pedido na fila ou rodando a 2 dias do prazo ou depois. O texto leva só o começo do hash.
  - Vários ids, refazer e comprovante (ADR-0067, migration 0089 `data_subject_request_item`):
    - `POST /api/v1/data-subjects/inventory` recebe `{"user_ids": [...]}` (até 10) e devolve as contagens de cada id em `subjects`, com a soma. Id com formato errado responde 422 dizendo qual e por quê (`app/data_subject_ids.py`).
    - `POST /api/v1/data-subject-requests` recebe `{"kind": "export" | "erase", "user_ids": [...], "confirm": [...]}`; a exclusão exige os mesmos ids em `confirm`. A exportação sai num arquivo só (`subjects`, um bloco por id; com um id, o formato de sempre). A exclusão roda um id por transação: se um falha, o pedido fica `failed`, e `subjects[].status` diz qual.
    - `POST .../data-subject-requests/{id}/retry` refaz a exclusão que falhou e a exportação que falhou ou venceu, sem corpo. O id vem de quem pede ou do dado que ainda existe, pelo sha256; se não há mais nada com ele, 422, e o corpo aceita `{"user_ids": [...]}`, conferido com o hash. O novo mantém dono, origem e `due_at`, traz `retry_of_id` e só apaga o que falta. Chamar de novo devolve o mesmo pedido.
    - `GET .../data-subject-requests/{id}/receipt` baixa o comprovante em HTML da exclusão `done` (`app/erasure_receipt.py`), guardado como foi emitido; `receipt_sha256` no pedido confere o arquivo. Exclusão incompleta responde 409. Contagem nova em `erase` precisa de rótulo em `ERASED_LABELS` ou `ANONYMIZED_LABELS`.
    - `/me/data/requests/{id}/retry` e `/receipt` fazem o mesmo para o próprio usuário.
- **Orçamento por quem chama** (ADR-0031, `app/caller_budget.py`, migration 0041): `/api/v1/caller-budgets` com `GET`, `PUT /{subject}` e `DELETE /{subject}`. O `subject` é o id do usuário do painel ou `integration:<id>` do token, e um sujeito que não existe na instância recebe 404. Cada orçamento tem limite mensal em dólar, aviso em % (padrão 80) e bloqueio opcional. O gasto soma o `usage_event` do `user_id` no mês, em todos os agentes, com índice `(user_id, period)`. Com bloqueio, um pre-hook junto do orçamento do agente barra o run como `budget_exceeded` com `block_detail.scope = caller`, com cache de 30 s do orçamento e do gasto. Só owner (`budgets:admin`).
- **Limite por pessoa** (ADR-0065, `app/person_budget.py`, migration 0088): `person_monthly_usd` em `/api/v1/integrations` e `/api/v1/channels`, um valor para cada `end_user` ou remetente. No `PUT`, ausente mantém e `null` tira. Barra como `budget_exceeded` com `block_detail.scope = person`, sem valores. Sem `end_user`, a integração tem um balde só.
- **Consumo por membro**: `member_usage` em `GET /api/v1/configs/{id}/runs`, com a parte de cada membro no run do time, já incluída no total.
- **Tabela de preços**: `GET /api/v1/models/price-table` (`configs:read`), com o preço de cada modelo, a origem, se está em uso e se falta preço.
- **Instância** (ADR-0053, scope `instance:admin`, migration 0082): `/api/v1/instance` com `GET /health` (situação e última vez de cada parte), `GET /setup` (o que falta implantar) e `GET`/`PUT /budget` (teto mensal de todos os agentes, com gasto, previsão e bloqueio opcional; `monthly_usd` nulo tira o teto).
- **Destinos de aviso** (ADR-0021, `app/alerts.py`): `/api/v1/alert-destinations` cadastra webhooks da instância, com URL e segredo cifrados como o webhook da suíte e o segredo mostrado uma vez. Cada destino assina eventos: `budget.warning` e `budget.exceeded` (uma vez por config e por mês em cada nível), `caller_budget.warning` e `caller_budget.exceeded` (uma vez por quem chama e por mês, marcado na própria linha do orçamento), `errors.spike` (por padrão, 50% ou mais de erro em pelo menos 5 runs de conversa nos últimos 15 min, no máximo um por config por hora) e os `suite.*` do agendamento. O poller das suítes confere orçamento e erro a cada minuto. A tabela `alert_sent`, com chave única por config, evento e janela, impede aviso repetido entre réplicas. Sem destino assinando o evento, nada é reservado. Só owner (`integrations:write`).
- **Limites de aviso** (ADR-0065, só owner, `integrations:write`): `GET /api/v1/alert-thresholds`, `PUT .../instance`, `PUT` e `DELETE .../configs/{id}`, com `error_rate_percent`, `p95_ms` (vazio desliga cada um), `min_runs` e `window_minutes` (5 a 1440). Sem nada gravado, valem 50%, sem latência, 5 runs e 15 minutos. O evento da latência é `latency.high`.
- **Avisos de base e de MCP** (ADR-0065, `app/problem_alerts.py`): `knowledge.stale` (prazo `stale_after_days` da base), `knowledge.sync_failing` (duas falhas seguidas) e `mcp.changed` (ferramenta aprovada que mudou ou sumiu). A tabela `alert_episode` guarda o que já foi avisado.
  - Por e-mail (ADR-0037, migration 0048, `app/mailer.py`): `kind: email` com até 5 endereços, sem URL nem segredo. `GET /alert-destinations/channels` diz se há `SMTP_HOST`, e sem ele o cadastro dá 422. O envio usa `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` e `SMTP_STARTTLS`, com o certificado do servidor conferido no STARTTLS (Fase 43), timeout de 10 s, assunto `[Automata] <evento>` e o mesmo texto do webhook. O teste do destino manda um e-mail. A falha grava só o tipo do erro, porque o servidor pode ecoar a credencial.
  - Eventos novos: `data_subject.failed`, `data_subject.due` (ADR-0036), `job.failed` e `cost.divergence` (ADR-0037) e `integration.expiring` (ADR-0052).
- **Tools MCP** (ADR-0010): o payload v2 traz `mcp_servers: [{server_id, tools, require_confirmation}]`, em que `tools: null` representa um vínculo legado que fica sem ferramentas. A seleção deve ser explícita. Novas permissões exigem confirmação por padrão. A conexão usa o IP validado, preservando o hostname TLS. A factory monta um `MCPTools` por servidor, com prefixo pelo slug (`crm_buscar_cliente`) e só as tools liberadas. O `TrackedAgent` conecta todos **antes** do run, na mesma task, e registra as conexões para o próprio Agno fechá-las no fim. Se um servidor não conecta, o run termina com `status=ERROR` (ou `RunError` no stream) dizendo qual servidor falhou, e fica gravado como `error`. O agente nunca responde sem as tools que deveria ter.
- **Validação na escrita**: o servidor precisa existir, e as tools liberadas e as que pedem confirmação precisam constar no retrato descoberto, quando ele existe. Confirmação só vale para tool liberada (422).
- **Payload v1** (`tools: list[str]`, que nunca teve efeito) é convertido para v2 na leitura. Versões antigas seguem legíveis e o próximo rascunho já sai em v2.
- **Modelos atuais** (ADR-0068): Claude 5 pensa sempre, com `drop_block` para o histórico que muda; GPT-6 vai pela Responses API com `store=False`. `GET /api/v1/models/shutdowns` devolve os modelos com data de desligamento e o substituto.
- **Capabilities**: `extended_thinking` liga `thinking` no Claude: adaptativo, com o resumo do raciocínio, no Opus 4.7 e no Sonnet 4.6 (o 4.7 recusa `budget_tokens` com 400); orçamento de 4096 tokens só nos modelos do `EXTRA_MODELS` em que o Agno sabe que ele ainda vale (Claude 4.5 e anteriores). Visão depende só do modelo; `structured_output` ainda não tem efeito porque o config não guarda `output_schema`.

## Scopes JWT

Autenticação por JWT assimétrico RS256. O backend emite o token (via `app.auth.issue_token`), o AgentOS verifica usando a chave pública de `JWT_PUBLIC_KEY`, configurada no `Authorization` de `agno.os.authz` (o `AuthorizationConfig` solto foi descontinuado na v3). O token leva `kid` no cabeçalho (16 hexadecimais do SHA-256 da chave pública). Durante a troca do par, `JWT_PREVIOUS_PUBLIC_KEY` faz a API, o `/mcp` em modo legado, as rotas de `/api/v1/auth` e o proxy do painel aceitarem também os tokens da chave anterior até vencerem (ADR-0026). Todos passam por `app.auth.decode_token`. Os scopes vêm do token, sem papéis gerenciados pelo Agno. `AgentOS(user_isolation=True)` ativo: cada usuário só enxerga suas próprias sessões e memórias.

| Scope | Descrição |
|---|---|
| `agent_os:admin` | Acesso total — todos os endpoints |
| `agents:read` | Listar e ler agentes |
| `agents:write` | Criar e editar agentes |
| `agents:*:run` | Executar qualquer agente |
| `agents:<id>:run` | Executar agente específico |
| `sessions:read` | Ver sessões |
| `sessions:write` | Criar e atualizar sessões |
| `sessions:delete` | Apagar sessões |
| `memories:read` | Ver memórias |
| `memories:write` | Criar e atualizar memórias |
| `memories:delete` | Apagar memórias |
| `traces:read` | Ver traces |
| `config:read` | Ler configuração da OS |
| `config:write` | Operações administrativas (ex: migrations) |
| `evals:read` | Ver execuções de evals |
| `evals:write` | Criar e atualizar evals |

### Rotas próprias (`/api/v1/*`)

O middleware do AgentOS valida a assinatura em todas as rotas, mas só exige scope nas do mapa padrão dele. As rotas próprias declaram o scope com `require_scopes` (`app/authz.py`), que usa a mesma regra de casamento do Agno (`agent_os:admin` libera tudo).

| Scope | Rotas |
|---|---|
| `configs:read` | `GET /api/v1/configs`, `GET /api/v1/configs/{id}`, `GET /api/v1/configs/{id}/versions`, `GET /api/v1/models/capabilities`, `GET /api/v1/models/price-table`, `POST /api/v1/linter` (no time, também a delegação) |
| `configs:write` | `POST /api/v1/configs`, `PUT /api/v1/configs/{id}/draft`, `POST /api/v1/configs/{id}/duplicate`, `GET /api/v1/configs/{id}/export`, `POST /api/v1/configs/import[/preview]`, `POST /api/v1/mcp-servers/{id}/discover` |
| `configs:publish` | `POST /api/v1/configs/{id}/publish`, `POST /api/v1/configs/{id}/rollback`, `POST` e `DELETE /api/v1/configs/{id}/archive` |
| `metrics:read` | `GET /api/v1/configs/{id}/runs`, `GET /api/v1/configs/{id}/metrics`, `GET /api/v1/metrics/*`, `GET /api/v1/results[/export]`, `GET /api/v1/usage/rollup`, `GET /api/v1/approvals`, `GET /api/v1/runs/{run_id}/trace` e `GET /api/v1/sessions/{session_id}` (os três só com os runs do próprio usuário, ou de todos para o owner) |
| `agents:run`, `teams:run` ou `workflows:run` (global ou do recurso) | `POST` e `DELETE /api/v1/runs/{run_id}/feedback` (ADR-0054): só a pessoa da conversa ou o owner; token de integração, só o run que ele disparou |
| `mcp_servers:read` | `GET /api/v1/mcp-servers`, `GET /api/v1/mcp-servers/{id}` |
| `mcp_servers:write` | `POST`, `PUT` e `DELETE` em `/api/v1/mcp-servers` — só owner (`agent_os:admin`) |
| `knowledge_bases:read` | `GET /api/v1/knowledge-bases`, `GET /api/v1/knowledge-bases/{id}`, `GET /api/v1/knowledge-bases/embedders`, `GET /api/v1/knowledge-bases/{id}/contents[/{content_id}]`, `POST /api/v1/knowledge-bases/{id}/search` |
| `knowledge_bases:write` | `POST`, `PUT` e `DELETE` em `/api/v1/knowledge-bases`; `POST /contents/file`, `/url` e `/text` e `DELETE /contents/{content_id}`; `GET /api/v1/knowledge-bases/{id}/gaps?days=30` e `DELETE .../gaps/{group_key}`, com as perguntas sem resposta (ADR-0054) |
| `evals:read` | `GET /api/v1/configs/{id}/eval-cases`, `GET /api/v1/configs/{id}/eval-runs[/{run_id}]`, `GET .../eval-runs/compare`, `GET /api/v1/configs/{id}/eval-settings`, `GET .../eval-tools`, `GET .../eval-model-comparisons[/{comparison_id}]`, `GET /api/v1/operations/stopped-suites` |
| `evals:write` | `POST`, `PUT` e `DELETE` em `/api/v1/configs/{id}/eval-cases`; `PUT /api/v1/configs/{id}/eval-settings` |
| `evals:run` | `POST /api/v1/configs/{id}/eval-runs`, `POST /api/v1/configs/{id}/eval-model-comparisons` (só o escopo global) |
| `evals:<id>:read`, `evals:<id>:run` | As mesmas rotas de `eval-runs`, só para aquele config. Vêm nos tokens de integração com `eval_ids`; a checagem é o `require_resource_scope` de `app/authz.py`, que aceita o escopo global ou o do `config_id` da rota |
| `knowledge_connectors:write` | `POST`, `PUT` e `DELETE` em `/api/v1/knowledge-bases/{id}/connectors` (ADR-0024) — só owner. Testar e sincronizar pedem `knowledge_bases:write` |
| `memories:admin` | `/api/v1/configs/{id}/memories`: listar por usuário, apagar uma e apagar todas de um usuário (ADR-0025) — só owner |
| `audit:read` | `GET /api/v1/audit` (ADR-0041) — só owner |
| `audit:admin` | `/api/v1/audit/destination` (ADR-0062) — só owner |
| `channels:admin` | `/api/v1/channels` (ADR-0044): cadastrar, alterar, testar e apagar canais — só owner |
| `conversations:handle` | `/api/v1/conversations` (ADR-0044): listar, assumir, responder, mandar modelo de mensagem, devolver ao agente e encerrar — owner e editor |
| `users:admin` | `/api/v1/users` (listar, criar, alterar papel e situação, redefinir senha, remover, convidar, ver e encerrar sessões) — só owner (`agent_os:admin`) |
| `agent_os:admin` | `POST /api/v1/auth/users`; `integrations:write` (rotas `/api/v1/integrations`) só vem pelo admin |

`GET /api/v1/templates` (`configs:read`) lista os agentes de exemplo, os mesmos do seed da demo, e `POST /api/v1/templates/{key}` (`configs:write`) cria um agente com o rascunho do exemplo e os padrões seguros do ADR-0045 (UX-02). `GET /api/v1/models/availability` diz, por modelo, se a chave do provedor está no ambiente (UX-03).

**Modelos extras** (ARQ-02, `app/agents/extra_models.py`): `EXTRA_MODELS` em JSON acrescenta modelos à matriz sem release: modelo novo de um dos dois provedores ou endpoint compatível com a OpenAI (Azure OpenAI e afins) com `base_url` e `api_key_env`, as capabilities e o preço. Entram no seletor, na validação do rascunho, no custo e no `/models/availability`; JSON inválido vira aviso no log e vale a matriz fixa. `GET /api/v1/auth/instance` (público) devolve `APP_NAME`, `APP_LOGO_URL` (só data URI, por causa da CSP) e `BRL_PER_USD`, que o painel usa no login, no menu e no custo em reais (COM-12, UX-08).

`GET /api/v1/usage/export?period=YYYYMM` (`metrics:read`) devolve o consumo do mês em CSV para o financeiro: por dia, agente e modelo, com execuções, tokens e custo, sem o id de quem usou, com `;` e BOM para o Excel e célula de fórmula escapada (COM-06). `PLAN_MAX_CONFIGS` e `PLAN_MAX_USERS` (0 = sem limite) recusam com 409 o agente, time, workflow ou usuário além do plano; no SSO, 403. A lista de execuções de um config aceita `status`, `since` e `until`, e o painel pagina de 25 em 25 (UX-07).

`GET /api/v1/me` também devolve os `scopes` do token: o painel esconde o que o papel não permite (`useCan`, UX-06).

São públicos `GET /health`, `POST /api/v1/auth/login` e as rotas `/api/v1/auth/oidc*`, `/api/v1/auth/password/*`, `/api/v1/auth/invite/accept` e `/api/v1/auth/instance`. `/share/{id}/*` (link de teste, ADR-0059) usa o segredo do link no lugar do JWT, e `/widget/{id}/*` (chat do site, ADR-0060), a prova de origem e a credencial do visitante. O `/health` (OPS-04, OPS-05) devolve `status`, `version` e `revision` da imagem (`AUTOMATA_VERSION`/`AUTOMATA_REVISION`, gravadas no build do `publish.yml`), a `migration` do banco, `db`, `redis` (`ok`, `unreachable` ou `off` sem Redis) e `poller_age_s`, a idade da última rodada do poller de avisos neste processo. Responde 503 só com o banco fora; Redis fora ou poller parado há mais de 10 minutos dão `degraded` com 200. O painel repassa tudo em `/api/health`, sem sessão, para o monitor externo. A migração do boot (`python -m app.migrate`) segura um `pg_advisory_lock` e recusa subir, com mensagem clara, quando o banco está numa revisão que a imagem não conhece (volta de versão sem downgrade); `tests/test_migracoes_ida_e_volta.py` roda `downgrade base` e `upgrade head`. `GET /api/v1/me` vale para qualquer token e devolve id, e-mail e papel (token de integração volta só o `sub`). `/api/v1/me/memories` também: lista e apaga as memórias que os agentes guardaram sobre quem está logado (ADR-0025). `/api/v1/me/sessions` lista e encerra as sessões da própria pessoa e recusa token de integração (ADR-0058).

### Revisão do contrato MCP

Use `tool-impact` para ver os recursos afetados e `approve-tool-change` para aprovar o contrato descoberto. O histórico e o filtro por aprovador usam `tool-review-history` e `tool-review-approvers`. Em versões publicadas, `GET /api/v1/configs/{id}/versions/{version_id}/mcp-check` confere a disponibilidade das ferramentas antes de ativá-las.

### Papéis

Definidos em `ROLE_SCOPES` (`app/schemas/user.py`) e gravados no token no login. Mudança de papel vale a partir do próximo login.

| Papel | Scopes |
|---|---|
| `owner` | `agent_os:admin` |
| `editor` | tudo do viewer + `agents:run`, `teams:run`, `workflows:run`, `sessions:write`, `configs:write`, `configs:publish`, `knowledge_bases:write`, `evals:write`, `evals:run`, `conversations:handle` |
| `viewer` | `agents:read`, `teams:read`, `workflows:read`, `configs:read`, `metrics:read`, `mcp_servers:read`, `knowledge_bases:read`, `evals:read`. Sem `sessions:read` e `traces:read` desde a Fase 54: vê métricas e execuções, não o conteúdo das conversas (COM-09), e o id de quem falou vem mascarado na lista de execuções (`whatsapp:•••0000`, SEC-10) |

### Gestão de usuários

Página **Usuários** do painel, só para owner, sobre `/api/v1/users`:
- Mudar papel, desativar ou redefinir senha grava `user_account.tokens_valid_after` e encerra na hora as sessões abertas: o `RevocationMiddleware` recusa token do usuário com `iat` anterior ao corte (cache de 30 s nos outros workers). O corte vale até o fim do segundo da mudança, porque `iat` é em segundos inteiros.
- A instância precisa de ao menos um owner ativo: rebaixar ou desativar o último dá 409.
- Remover exige usuário desativado (o corte de sessão acontece na desativação) e não vale para a própria conta.

**Senha do próprio usuário** (ADR-0045, migration 0059):
- Conta criada ou senha redefinida pelo owner (`/api/v1/users` e `/api/v1/auth/users`) fica com `must_change_password`. O login responde `must_change_password: true` com um token sem scope e com a claim `must_change_password`, que só abre `/api/v1/me` e `POST /api/v1/me/password`; o proxy do painel manda qualquer página para `/trocar-senha`.
- `POST /api/v1/me/password` pede `current_password` e `new_password` (mesma regra de complexidade), recusa senha igual à atual e conta do SSO (409), corta as outras sessões e devolve o token novo. Até 5 por minuto por usuário.
- Recuperação: `POST /api/v1/auth/password/forgot` responde 202 exista ou não a conta e, para conta ativa com senha, manda por e-mail (`mailer.py`) o link `PUBLIC_URL/redefinir-senha?token=...`, válido por 30 minutos e de uso único; pedir outro derruba o anterior. Só o hash do token fica em `password_reset`. Sem SMTP, sem `PUBLIC_URL` ou com `PASSWORD_LOGIN=false`, nada é enviado. `POST /api/v1/auth/password/reset` troca a senha, corta as sessões e devolve o token. Limites: 20 por minuto por IP e 3 por e-mail a cada 30 minutos, a validade do link. Trocar a senha, mudar o papel, desativar a conta ou encerrar todas as sessões anula os links pendentes.
- `last_login_at` é gravado a cada login.

**Convite** (ADR-0058, migration 0085, `user_invite`), só owner:
- `POST /api/v1/users/invites` com `email` e `role` manda o link `PUBLIC_URL/convite#token=...`, válido por 72 horas. A resposta traz `email_sent` e, se o e-mail não saiu, o `link`, que não dá para consultar depois. Sem `PUBLIC_URL`, o link vem relativo. E-mail com conta ou com convite, instância sem assento e papel que não seja owner com `PASSWORD_LOGIN=false` dão 409.
- `GET /api/v1/users/invites` lista os pendentes, `POST .../{id}/resend` troca o link e recomeça o prazo, `DELETE .../{id}` cancela.
- `POST /api/v1/auth/invite/accept`, público, recebe `token` e `new_password`, cria a conta com o papel do convite e devolve o token da sessão. Link que não serve dá sempre o mesmo 400; sem assento, 409 com o link ainda válido. 20 por minuto por IP.

**Sessões** (ADR-0058, `app/user_sessions.py`, `user_session`):
- Cada login abre uma sessão, e o token leva o id dela em `sid`.
- `POST /api/v1/auth/session/renew`, com o bearer da sessão, devolve `access_token` novo quando faltam menos de 20 minutos e `null` antes disso, até 12 horas do login. 401 quando a sessão acabou; 409 para token que não renova (integração, senha provisória, anterior à 0085). O token trocado vale por mais 60 segundos, e quem chega com ele nesse tempo recebe o mesmo token novo.
- `GET` e `DELETE /api/v1/me/sessions` listam as da pessoa e encerram as outras; `DELETE /api/v1/me/sessions/{id}` encerra uma. As de qualquer conta ficam em `/api/v1/users/{id}/sessions`, com as mesmas operações; ali o `DELETE` sem id encerra tudo, pelo corte.
- Navegador e rede do IP (/24 ou /48) são gravados só no login. As linhas acabadas saem depois de um dia.

### Trilha de auditoria

ADR-0041, `app/audit.py`, migration 0055. O `AuditMiddleware`, no app externo e dentro do `RequestIDMiddleware`, grava em `audit_event`, antes de a resposta voltar, toda requisição `POST`, `PUT`, `PATCH` e `DELETE`, inclusive as rotas nativas do AgentOS (aprovações, sessões, memórias, agendamentos, cancelar run) e `POST /api/v1/auth/users`, e o `continue` das aprovações. Entram também as recusadas com 4xx e a escrita que estoura 500 depois de gravar (o middleware registra e relança). Cada linha tem `actor` (o `user_id` do token: usuário do painel ou `integration:<id>`), `action` (método e rota modelo), `config_id` quando a rota tem um, os outros parâmetros do path, `status_code`, IP (de `known_client_ip`, vazio quando só se conhece o proxy), `request_id` e `detail`. O corpo nunca entra. Ficam de fora a conversa (`POST /agents|teams|workflows/{id}/runs`, já em `agent_run`), o `/mcp`, login, logout, SSO e renovação de sessão (que a própria rota registra quando troca o token ou recusa), o linter, o webhook público das origens e os `POST` que só leem (busca de teste, comparação de busca e prévia de corte). Sem rota casada (401 antes do roteamento, 404, 405), a ação guarda só as palavras das rotas registradas e troca o resto por `*`, para não gravar o id do titular em claro (Fase 49). O id do titular nas rotas `/data-subjects/{user_id}` já entra como pseudônimo, e a exclusão (ADR-0032) troca o id do titular pelo pseudônimo como autor, alvo (`user_id`) e `subject` dos orçamentos, e apaga o IP das ações dele. Se o titular ainda tem conta no painel, isso só acontece quando a conta é removida (ADR-0056). A gravação roda no threadpool e uma falha vira log de erro, nunca erro da requisição. O `X-Request-ID` do cliente só é aceito com até 64 letras, dígitos e hífen; fora disso, a API gera um.

As rotas `/service-accounts` do AgentOS respondem 404: elas cunham token `agno_pat_` com os scopes de quem pede e sem validade, fora das integrações, da rotação de chaves e da trilha (Fase 49). Integração usa os tokens de `/api/v1/integrations`.

As rotas que mudam produção preenchem `detail` com `note(request, ...)`: publicação e rollback (`current_before`, `current_after`), canário (versão, percentual e promoção), piso da instância, papel e situação do usuário, orçamento do config e de quem chama (`before`, `after`).

Desde a Fase 54 (COM-07) entram também o login, com o resultado e por onde (`via` senha ou sso, e o `email_ref` da tentativa recusada), e as leituras de dado pessoal: titulares, memórias, traces, sessões e conversas do canal. A mesma leitura pela mesma pessoa e rota grava uma linha a cada 10 minutos. Os downloads da exportação e do comprovante do titular gravam sempre, com o tipo e os pseudônimos no `detail`, como os pedidos. `GET /api/v1/audit/export` devolve a trilha filtrada em CSV, até 50 mil linhas.

`GET /api/v1/audit` filtra por `actor`, `config_id`, `action` (trecho), `since` e `until`, do mais novo para o mais antigo, com até 100 por página e `next_cursor`. Cada item traz `actor_label`, com o e-mail do usuário ou o nome do token. A retenção é de `AUDIT_RETENTION_DAYS` dias (365; zero guarda sem limite), apagada pelo poller de avisos uma vez por dia em cada processo.

**Envio contínuo** (ADR-0062, `app/audit_export.py`, migration 0092, scope `audit:admin`). `/api/v1/audit/destination` guarda um destino por instância: `GET` (nulo sem destino) traz host, situação, último envio, fila, última falha e `lost_events`; `PUT` recebe `{url, start}` e devolve o `secret` uma vez, com `start` (`now` ou `beginning`) obrigatório no destino novo e recusado na troca de URL; `PATCH` com `{enabled}` pausa e retoma; `DELETE` remove; `POST /test` manda uma linha de teste. O poller envia a cada minuto, em thread própria, lotes de até 500 eventos e 1 MB em JSON por linha, um por vez entre todas as réplicas (reserva de 3 minutos em `audit_export`), e o cursor só avança com 2xx. O `seq` do evento é dado pelo envio, depois do commit, e o destino descarta pelo `id`. Falha repete com espera de 1 minuto a 1 hora; na quinta sai `audit_export.failing`, e na volta, `audit_export.recovered`. Com destino, a retenção guarda o que não saiu por mais 30 dias e conta em `lost_events` o que apagar depois disso. O formato para quem recebe está em [`docs/api-integracao.md`](../docs/api-integracao.md#trilha-de-auditoria-no-siem).

**Retenção de conversas** (ADR-0045, `app/retention.py`). Com `CONVERSATION_RETENTION_DAYS` acima de zero (padrão 0, desligada), a mesma rodada diária apaga as sessões do Agno paradas há mais que o prazo, com runs, transcrições, compactações, aprovações e resultados de tool guardados, na ordem do `delete_session`; os traces mais velhos que o prazo, com os spans; e as mensagens de canal, junto com a conversa que ficou vazia. `agent_run` e `usage_event` ficam para métricas e custo, com `retencao-expirada` no lugar do id de quem falou e sem erro, pendências, revisões, retiradas e detalhe de bloqueio. Memórias seguem a retenção própria do agente (ADR-0025).

### Chaves

A chave privada (`JWT_PRIVATE_KEY`) existe só no processo da API, que emite os tokens. O painel recebe apenas `JWT_PUBLIC_KEY` para verificar o cookie no proxy (ADR-0005). Os testes geram um par em memória.

### Login por SSO

ADR-0042, `app/oidc.py`, migration 0056. Com `OIDC_ISSUER`, `OIDC_CLIENT_ID` e `OIDC_REDIRECT_URI` definidos, o painel mostra "Entrar com" `OIDC_LABEL`. Serve qualquer provedor OIDC com discovery (Entra ID, Google, Okta, Keycloak, Clerk como provedor OAuth).

- `GET /api/v1/auth/oidc` é público e diz se o SSO está ligado, o rótulo e se o login por senha vale para todos.
- `POST /api/v1/auth/oidc/start` recebe `browser_key`, o segredo que o BFF gera e guarda só num cookie httpOnly, gera `state`, `nonce` e o verificador do PKCE (S256), guarda em `oidc_login` com o sha256 do segredo (migration 0057) por 10 minutos e devolve a URL do provedor.
- `POST /api/v1/auth/oidc/callback` recebe `code`, `state` e `browser_key`, consome a linha (uso único), exige o segredo que bate com o hash (code e state vazados não bastam, Fase 49), troca o código no `token_endpoint` (basic auth quando o provedor aceita, senão no corpo) e confere o `id_token`: assinatura pela chave do `jwks_uri` só em RS*, PS256 e ES*, `iss`, `aud` (com `azp` quando há mais de uma audiência), `exp`, `iat` e `nonce`, com 60 s de folga. Devolve o JWT de sempre.
- Discovery, token e JWKS saem pelo `guarded_client`. Discovery e JWKS ficam uma hora em cache, e um `kid` desconhecido força buscar o JWKS de novo. O discovery precisa ter o mesmo `issuer` configurado e endpoints em https.

A conta é achada por `(sso_issuer, sso_subject)`. Na primeira vez, por e-mail, só com `email_verified`, sem diferença de caixa (`lower(email)` com índice); sem conta, é criada sem senha, também só com `email_verified` (Fase 49). O papel vem de `OIDC_ROLE_CLAIM` (caminho com ponto) pelo `OIDC_ROLE_MAP` (`grupo=papel,...`), o maior entre os grupos mapeados; sem grupo mapeado, `OIDC_DEFAULT_ROLE`; sem padrão, 403. `OIDC_ALLOWED_DOMAINS` limita o domínio do e-mail, e só vale com e-mail verificado. Conta SSO removida volta no próximo login se a pessoa ainda tiver acesso no provedor, e o papel volta ao do grupo; para barrar, tire o acesso no provedor ou deixe a conta desativada. O painel avisa isso ao remover. O papel é sincronizado a cada login pelo `UserService.update`: corta as sessões antigas e não rebaixa o último owner ativo. Conta desativada recebe 403. Conta sem senha falha no login por senha como credencial inválida, com o mesmo custo de argon2. Com `PASSWORD_LOGIN=false`, só o owner entra por senha.

`GET /api/v1/users` traz `sso: true` nas contas ligadas ao provedor.

### Rate limit do login

5 tentativas por minuto por e-mail e IP e 20 por IP, com o IPv6 contado pela rede `/64`. Depois de 30 erros seguidos no mesmo e-mail, de qualquer IP, a conta entra em espera crescente; a rede de onde a pessoa entrou nos últimos 90 dias (pela trilha) tem espera própria. Com o Redis fora, o limitador cai para o de memória, por processo, até o Redis voltar, em vez de responder 500 no login (OPS-06). Assim ninguém trava o login de outra pessoa na rede de onde ela costuma entrar, e força bruta distribuída ainda para na espera por e-mail. O log grava `email_ref` (hash curto do e-mail digitado), não o e-mail. O IP vem de `X-Forwarded-For` só quando a conexão chega de um proxy listado em `TRUSTED_PROXIES` (IPs ou CIDRs); o header é lido da direita para a esquerda e vale o primeiro hop fora da lista. Sem `TRUSTED_PROXIES`, vale o IP da conexão; o `docker-compose.yml` usa as redes privadas, porque a API não tem porta publicada (o override de dev, que publica a 8000 em `127.0.0.1`, volta ao vazio). Quando o único IP conhecido é o de um proxy confiável (painel sem `CLIENT_IP_HEADER`), `known_client_ip` devolve `None` e o login, o SSO e os webhooks pulam o limite por IP, que viraria um balde só para todos; a espera por e-mail continua (Fase 51). O BFF repassa o IP do cliente na rota `/api/auth/login` só a partir do cabeçalho configurado em `CLIENT_IP_HEADER` no painel: `x-real-ip` (padrão no Vercel, onde a borda sobrescreve) ou `x-forwarded-for` (último hop, para proxy reverso próprio). Sem configuração, nada é repassado, porque com o Next exposto direto qualquer cabeçalho vem do cliente. Ele também descarta cabeçalhos de encaminhamento vindos do browser no proxy genérico, que também recusa qualquer destino em `api/v1/auth/` (Fase 51).

E-mail inexistente ou usuário inativo também passa pelo argon2, contra um hash fixo gerado no import de `app/services/user.py`: a latência do 401 não revela quais contas existem.

### Logout

Todo token emitido leva um `jti`. `POST /api/v1/auth/logout` (com o bearer da sessão) encerra a sessão e grava o `jti` em `revoked_token` até o token expirar, e o `RevocationMiddleware` passa a recusá-lo com 401, nas rotas próprias e nas do AgentOS, com ou sem o prefixo `Bearer` (o middleware JWT do Agno aceita o token cru). Conexão WebSocket é fechada no handshake (`app/websocket_guard.py`): o `/workflows/ws` do AgentOS ficaria fora da revogação e da trilha, e o painel não usa. As outras sessões do mesmo usuário continuam válidas. O BFF chama essa rota em `/api/auth/logout` e apaga o cookie mesmo se a API não responder. Token emitido antes do `jti` existir recebe 204 sem ser revogado e expira sozinho em até 1 h. Linhas expiradas saem da tabela uma vez por dia.

### HSTS

`Strict-Transport-Security` vai em toda resposta servida por HTTPS. Atrás de um proxy que termina o TLS, a conexão chega em HTTP; nesse caso vale o `X-Forwarded-Proto: https`, aceito só quando o peer está em `TRUSTED_PROXIES` (mesma regra do `X-Forwarded-For`, em `app/proxy.py`).

## OAuth no servidor MCP

Em modo OAuth, `app/mcp_auth.py` valida access tokens RS256 com as chaves públicas JWKS do provedor. A audiência deve ser exclusivamente a URL canônica do `/mcp`, com validade máxima de cinco minutos por padrão. A descoberta publica o emissor em `/.well-known/oauth-protected-resource/mcp` e o desafio `WWW-Authenticate` aponta para essa rota.

O escopo `mcp:access` permite conectar. Os escopos usados pela autorização das ferramentas vêm de `MCP_OAUTH_CLIENT_SCOPES`, indexados por `client_id` e limitados a recursos específicos. Em modo OAuth, só o provedor configurado pode emitir credenciais para o MCP. O teste `tests/test_mcp_oauth.py` exercita o protocolo com um provedor de loopback, PostgreSQL descartável e dados fictícios. [Configuração do provedor e dos clientes](../docs/api-integracao.md#configurar-oauth-no-servidor-mcp).

## Servidores MCP externos

Cadastro dos servidores MCP que os agentes consomem (ADR-0010). Não é versionado: alterar URL ou credencial vale na hora para todo agente que usa o servidor.

- `GET|POST /api/v1/mcp-servers`, `GET|PUT|DELETE /api/v1/mcp-servers/{id}`. Escrita só para owner.
- Campos: `name`, `slug` (prefixo das tools, `^[a-z][a-z0-9_]{1,30}$`), `url`, `timeout_seconds` (1–120) e `headers`.
- `headers` é só escrita: os valores são cifrados com Fernet (`MCP_SECRETS_KEY`) e a resposta traz apenas `header_names`. No `PUT`, `headers: null` mantém o que está salvo e `{}` apaga.
- Troca da chave dos segredos (ADR-0026): a nova vai em `MCP_SECRETS_KEY` e a velha em `MCP_SECRETS_PREVIOUS_KEY`, que só decifra. `python -m app.rotate_secrets` recifra com a atual o que estiver na anterior nos oito campos cifrados (`mcp_server`, `eval_schedule`, `alert_destination`, `knowledge_connector`, `knowledge_connector_webhook`, `channel`, `integration_webhook` e `audit_export`), numa transação só. Segredo que nenhuma das chaves abre interrompe o comando sem gravar nada. Rodar de novo não muda nada. Depois disso a anterior sai do ambiente.
- Só `streamable-http`, sem `stdio`. A URL precisa ser `https` e não pode resolver para rede privada, loopback ou link-local (inclui `169.254.169.254`), a não ser que o host esteja em `MCP_ALLOWED_HOSTS` — aí `http` também é aceito. A checagem roda ao salvar e de novo ao conectar.
- Só endereço global passa (`is_global`): ficam fora também CGNAT (`100.64.0.0/10`, onde fica o metadata da Alibaba) e IPv4 mapeado em IPv6. Ingestão de URL, conectores, webhook da suíte e destinos de alerta conectam por `egress.guarded_client`. Ele resolve o nome, confere os IPs e abre o TCP no IP conferido, com TLS e `Host` pelo nome, então um DNS que muda entre o check e a conexão (rebinding) não alcança a rede interna. Ele também ignora proxy do ambiente e não segue redirect. O cliente MCP usa o httpx do SDK e ainda confere só antes de conectar; como só o owner cadastra servidor, fica como risco aceito.
- Trocar a URL descarta as tools descobertas, que valiam para o endereço antigo.
- `POST /api/v1/mcp-servers/{id}/discover` conecta, lista as tools (nome, descrição e schema de entrada, sem o prefixo) e salva o retrato usado pelo painel. Exige `configs:write`, porque quem edita agente precisa da lista atualizada, e não muda URL nem credencial. Servidor fora do ar, credencial recusada ou URL bloqueada respondem 502 com o motivo.
- A conexão é estrita (`app/mcp/client.py`). O `MCPTools.connect()` do Agno engole a falha e o agente seguiria sem as tools. Em 401 ou conexão recusada, o cliente streamable-http ainda cancela a task que conectou. `connect_strict` converte os dois casos em `McpUnavailable` e só repassa cancelamento que venha de fora.

Gerar a chave: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Perder a chave obriga a recadastrar os headers.

## Confirmação humana de tools

Tools marcadas em `require_confirmation` no agente pausam o run antes de executar (`status=PAUSED`, evento `RunPaused`). O `TrackedAgent` grava o run como `paused`, com o `session_id` e as tools pendentes (`ToolExecution` serializado) em `agent_run.pending_tools`.

Publicar agente ou time com tool de confirmação recusa (400) quando ele é etapa sem versão fixa de um workflow publicado, porque a etapa passaria a rodar a versão nova e workflow não pausa para confirmação (LLM-11). O bloqueio de um membro de time fica no registro do run do time (LLM-09), e falha de conexão com servidor MCP volta ao cliente só com o nome do servidor; o detalhe (host, porta, resposta) fica no log (LLM-10).

O `continue` só aprova o que estava pendente (LLM-03, `app/continue_guard.py`): o Agno troca a tool gravada pela que vem no form, casando só pelo `tool_call_id`, e quem iniciou o run podia aprovar com outro nome ou outros argumentos. O `ContinueGuardMiddleware` lê o `tools` do form de `POST /agents|teams/{id}/runs/{run_id}/continue` e responde 409 quando uma tool não existe nas pendentes do run ou difere no `tool_name` ou nos `tool_args`. Run sem pendência gravada segue como antes.

**Argumentos de tool** (LLM-06, `app/guardrails/tool_args.py`). Os `blocked_terms` da saída também valem nos argumentos: com um deles, a tool não roda e o modelo recebe um aviso, registrado em `screened_tools` como `tool_args_blocked_term`. Com a máscara de dados pessoais ligada na saída (`output.pii`), os textos dos argumentos chegam à tool mascarados pelos mesmos tipos e padrões próprios (`tool_args_pii`). No painel, ligar um servidor MCP com as tools já descobertas não marca nenhuma: o owner escolhe.

- `GET /api/v1/approvals[?agent_id=]` lista os runs pausados com agente, quem pediu, nome e argumentos de cada tool. Cada usuário vê só os dele e o owner vê todos, porque os argumentos e a saída da etapa são dados da conversa. O `continue` do Agno também exige o dono da sessão. `requested_by` traz o e-mail de quem pediu quando é usuário do painel, e o próprio id quando não é; a lista de destinos de aviso faz o mesmo com o `created_by` (Fase 44). Cada item traz `kind`, e os de workflow vêm com `steps` (etapas esperando revisão, ADR-0023) no lugar de `tools`.
- Saída editada (ADR-0028): na revisão depois da saída, o painel manda o requisito ativo com `confirmed: true` e `edited_output` pelo mesmo continue. A etapa seguinte recebe o texto editado, sem nova chamada ao modelo.
- Registro das decisões (ADR-0028, migration 0036): o `TrackedWorkflow.acontinue_run` grava em `agent_run.review_log`, antes de retomar, a decisão sobre o requisito ativo, que é o último da lista e precisa estar pendente no run. A decisão pode ser `approved`, `rejected`, `edited`, `loop_done` ou `loop_again`, e a entrada leva quem decidiu, quando, o motivo e, na edição, o antes e o depois mascarados e cortados em 20 mil caracteres. Quem decidiu é o `sub` do token, guardado num `ContextVar` pelo `RevocationMiddleware`. Desde a auditoria da Fase 33:
  - O nome da etapa, o tipo (volta de laço ou não) e o texto antes da edição saem de `agent_run.pending_steps`, gravado pelo tracking ao pausar. Do corpo do continue só valem a decisão, o motivo e a edição. O "antes" fica limitado aos 4 mil caracteres da pendência.
  - A entrada é acrescentada com `review_log || :entries` num UPDATE só.
  - O continue em background também registra, ainda no contexto da request. `GET /api/v1/runs/{run_id}/reviews` devolve o registro só para o dono do run ou o owner, como o trace, com o e-mail de agora no lugar do id de quem decidiu. No stream em primeiro plano o `WorkflowPaused` é montado pela rota do AgentOS, fora do gerador: o tracking marca a pausa pelo `StepOutputReview`/`StepPaused` e lê os requisitos do run salvo.
- A decisão é o continue do próprio AgentOS: `POST /agents/{id}/runs/{run_id}/continue`, com `session_id` e `tools` = os `tool_execution` recebidos, cada um com `confirmed: true` ou `false`. Exige `agents:run`. Com `user_isolation`, só o dono da sessão ou um owner retoma.
- Quem decide (ADR-0050, `app/approvers.py`): sem `run.approvers`, quem pediu ou o owner; com ele, os designados (`roles`, `user_ids`) e o owner, e `block_requester` impede quem pediu. Fora disso, 403. Decidindo por outra pessoa, o designado manda só a decisão, com `stream=false` (422 no resto), e recebe `{run_id, status}`.
- Aprovado, a tool executa e o run segue. Rejeitado, o modelo recebe a recusa e responde sem a ação. Nos dois casos o mesmo `agent_run` passa a `success`, e a pendência some.

## Times multi-agente

Time é um config com `kind: "team"` (ADR-0011), criado com `POST /api/v1/configs` e `"kind": "team"`. Usa o mesmo ciclo de rascunho, publicação, rollback, versões, execuções e métricas do agente. `GET /api/v1/configs?kind=agent|team` filtra.

- Payload: `model_id`, `instructions` e `mcp_servers` são do **líder**. A seção `team` traz:
  - `mode`: `coordinate` (padrão), `route`, `broadcast` ou `tasks`;
  - `members`: `[{agent_id, version_id?}]`, de 1 a 20;
  - `max_iterations` e `share_member_interactions`.
- Membro sem `version_id` segue a versão vigente do agente; com `version_id`, fica fixado nela.
- A descrição do agente vira o `role` do membro, que é o que o líder lê para decidir a quem delegar.
- Validação na escrita: os membros existem, são agentes (sem time dentro de time) e estão publicados. A versão fixada precisa ser publicada e do próprio agente. Agente não aceita seção `team`.
- Runtime: `TeamFactory` por request; o time é registrado em `os.teams` sem restart, como os agentes. Roda em `POST /teams/{id}/runs` e exige `teams:run` (editor e owner). O `TrackedTeam` conecta de forma estrita o MCP do líder e dos membros antes do run.
- `GET /api/v1/configs/{id}/teams` lista os times cuja versão vigente ou rascunho tem o agente como membro. Publicar o agente muda o comportamento deles.
- Só o run do time vai para `agent_run`/`usage_event`, com o consumo somado dos membros. Os membros não ganham run próprio, para o custo não contar duas vezes. O Agno guarda as métricas de cada membro em `member_responses`, mas não as soma nas do run do time, só nas da sessão; e no stream a saída final vem da sessão, que por padrão nem guarda os membros. Por isso cada membro anota o próprio consumo num gancho de saída (`app/agents/member_usage.py`), o primeiro da lista, antes do guardrail de saída que pode barrar, e o `_record` do time soma tokens e custo, este pelo preço do modelo de cada membro. Até 2026-12-04 o run do time gravava só o líder: custo, orçamento e analytics de time ficavam abaixo do real.

## Canais de conversa

ADR-0044, `app/channels/`, migration 0058. Um canal liga um agente, time ou workflow publicado a um número de WhatsApp (Cloud API da Meta) ou a um app de Slack (Events API).

- `/api/v1/channels` (só owner, `channels:admin`): `GET` lista sem a credencial (só os nomes dos campos), `POST` cadastra, `PUT /{id}` altera (credencial vazia mantém a atual, preenchida troca os campos enviados), `DELETE /{id}` apaga com as conversas, e `POST /{id}/test` confere a credencial no provedor sem mandar mensagem. A credencial fica cifrada com a `MCP_SECRETS_KEY`: no WhatsApp, `access_token`, `phone_number_id`, `app_secret` e `verify_token`; no Slack, `bot_token` e `signing_secret`. O agente precisa estar publicado.
- Webhook público no app externo, `/hooks/channels/{id}`, exposto pelo painel no mesmo caminho (a API fica na rede interna; a rota do painel repassa o corpo cru e os cabeçalhos de assinatura, sem cookie), fora de `/api/v1` e da trilha de auditoria. O WhatsApp verifica com `GET` (`hub.verify_token`) e manda com `POST` assinado em `X-Hub-Signature-256` (HMAC com o `app_secret`). O Slack assina em `X-Slack-Signature` (`v0`) com timestamp de até 5 minutos, e o `url_verification` é respondido. Corpo até 256 KB lido em stream, 300 chamadas por minuto por IP antes do banco, canal desligado ou inexistente dá 404 e assinatura errada dá 401.
- A mensagem é gravada antes do 200 ao provedor e processada em segundo plano (`app/channels/service.py`). Uma conversa tem uma resposta por vez, com as mensagens seguidas da mesma pessoa juntas num turno, e cada processo responde até `CHANNEL_MAX_CONCURRENT` (8) conversas ao mesmo tempo, com no máximo três quartos para um canal só. A mensagem é gravada em `channel_message` com o id externo único por canal, então o reenvio do provedor não roda o agente de novo. A conversa (`channel_conversation`) é a pessoa no WhatsApp ou o canal e a thread no Slack, e o id dela é o `session_id` do run; o `user_id` é `whatsapp:<número>` ou `slack:<usuário>`. Mensagem de bot no Slack fica de fora; mensagem que não é texto recebe um aviso fixo. Cada pessoa tem 20 mensagens por minuto num canal.
- O agente é montado como na rota (`agent_from`/`team_from` com `canary=True`, guardrails, orçamento e memória do usuário), com o banco do Agno para o histórico. A resposta sai pela Graph API ou pelo `chat.postMessage`, na thread, via `guarded_client`, cortada em 4.096 caracteres no WhatsApp. Falha do agente manda uma mensagem fixa; falha do envio fica na mensagem de saída com o motivo (o WhatsApp recusa mensagem livre 24 horas depois da última do cliente).
- **Atendente.** A conversa fica `bot`, `human` ou `closed`. Passa para `human` quando o cliente escreve uma palavra do canal (`handoff_keywords`, sem diferença de caixa e acento; padrão "atendente" e "humano"), quando o agente chama a tool `transferir_para_atendente` (que só entra no run do canal com a passagem ligada), quando o run pausa esperando confirmação de tool, ou quando alguém assume no painel. O cliente recebe a `handoff_message`. Em `human`, o agente não responde e as mensagens esperam em `/api/v1/conversations`: `GET` lista por estado e canal com a última mensagem, `GET /{id}` traz as 200 últimas, `POST /{id}/take` assume, `POST /{id}/reply` responde pelo canal com o autor `attendant:<id>` (409 sem assumir, 502 com o motivo quando o provedor recusa), `POST /{id}/release` devolve ao agente e `POST /{id}/close` encerra; mensagem nova numa conversa encerrada volta ao bot.
- **Áudio** (ADR-0061, `app/channels/audio.py` e `voice.py`, migration 0091). `transcription_model` no canal, vazio por padrão e só no WhatsApp; `GET /api/v1/channels/transcription-models` lista os oferecidos (vazio sem `OPENAI_API_KEY`). Só `audio/ogg`, até 2 MB e 5 minutos, baixado depois do 200, com o token enviado só a `lookaside.fbsbx.com`. A mensagem passa por `transcribing`, vira texto e volta à fila; falha, orçamento estourado ou transcrição desligada a deixam `ignored` com o motivo. O custo é por minuto (`TRANSCRIPTION_PRICES`) e entra como custo lateral do agente e da pessoa. No PUT do canal, `transcription_model` e `business_account_id` ausentes mantêm o atual, e null apaga.
- **Janela e modelos de mensagem** (ADR-0061, `window.py` e `templates.py`). `GET /api/v1/conversations/{id}` traz `free_text_allowed`, `window_closes_at` e `templates_available`. Fora da janela de 24 horas, `reply` dá 409. `GET /{id}/templates` lê os modelos aprovados da conta (`business_account_id` do canal; 409 sem ele, 502 com o motivo quando a Meta recusa), com `unsupported` no que não dá para enviar. `POST /{id}/template` recebe `{request_id, name, language, values}`, relê o modelo, confere as variáveis (422) e envia; o mesmo `request_id` não manda duas vezes, e sem confirmação da Meta a repetição dá 409. A trilha guarda modelo, idioma e quantidade de variáveis.
- **Titular.** As conversas do canal entram na consulta, na exportação (`channel_conversations`) e na exclusão do titular pelo `user_id` (`whatsapp:<número ou id da Meta>`). Telefone e BSUID da mesma pessoa ficam ligados em `whatsapp_identity` (migration 0094, `app/channels/identity.py`), e o pedido por um alcança o outro.
- "Sair" e o pedido de atendente valem acima do limite e com o agente respondendo. O webhook de status do WhatsApp marca como `failed` a mensagem que a Meta não entregou, e evento de outro número do mesmo app é ignorado.
- Na fila `human`, a lista começa por quem espera há mais tempo. A conversa tem um dono: `reply` de outra pessoa dá 409 até ela usar `take`. `GET /api/v1/operations/failed-channels` (`metrics:read`) lista os canais com envio recusado em 24 horas e nenhum aceito depois, e o evento `channel.failing` avisa a partir de 3 recusas.
- Além das 20 mensagens por minuto, cada pessoa tem `CHANNEL_DAILY_LIMIT_PER_SENDER` (200) por dia num canal; acima disso a mensagem fica `ignored` com o motivo (LLM-05).
- **Mensagem presa** (OPS-07). A resposta ao provedor sai antes do processamento; se a API cai no meio (deploy), a mensagem fica `received`. A rodada do poller pega as de conversa com o bot paradas há mais de 2 minutos (`FOR UPDATE SKIP LOCKED`, `retrying`), responde e marca `answered`; com mais de 1 hora, marca `failed`. Toda mensagem tratada sai de `received`: `answered` quando o agente respondeu, `attendant` quando ficou para uma pessoa (conversa com atendente ou passagem por palavra), `ignored` com o motivo (`limite por minuto`, `limite por dia`, `não é texto`) e `failed` quando o agente falhou. Assim a retomada só pega o que de fato ficou sem resposta.
- **Aviso e saída** (ADR-0045, migration 0060). `welcome_message` sai uma vez por conversa, antes da primeira resposta (`channel_conversation.welcomed_at`); o padrão diz que é um assistente automático, que as mensagens são guardadas e como pedir atendente e sair, e vazio não avisa. A migration liga o padrão também nos canais existentes. Mensagem que é só uma das `exit_keywords` (padrão "sair" e "apagar meus dados", sem caixa, acento e pontuação) vale até com atendente: responde que a conversa acabou, fecha e roda a exclusão do titular como um pedido de origem `channel` (`new_erase_request` e `run_erase`), sem o número em claro no pedido.
- **Remetente.** Cada mensagem guarda em `meta.sender` quem mandou, e o run roda com esse `user_id`: numa thread do Slack, quem responde a outra pessoa não lê nem grava a memória dela (LLM-04). A sessão segue a da thread.
- **Workflow** (ADR-0057, `app/channels/reviews.py`). Montado com `workflow_from`, com 300 s por mensagem e sem a tool de passagem. Workflow com tool sob confirmação em alguma etapa dá 422 no cadastro. Quando o run para numa revisão, a mensagem fica `review` e o cliente é avisado. `deliver_soon` (depois do continue) e `deliver_all` (poller) mandam uma vez a resposta, ou o aviso de recusa, prazo vencido, cancelamento ou falha.
- **Tool com confirmação.** Salvar o canal devolve `warnings` quando o agente tem tool com confirmação humana: no canal o run pausa e a conversa passa para um atendente (LLM-12).
- A assinatura do provedor e o `verify_token` são comparados em bytes: valor fora do ASCII dava 500 e agora dá 401 ou 403 (SEC-09).

## Integrações (tokens de consumidor)

Integrações para sistemas externos e assistentes de IA chamarem agentes, times e workflows via REST ou `/mcp` (ADR-0009). Só owner cria, renova, lista e revoga. A integração (tabela `integration`) guarda nome e acesso; cada token é uma credencial dela (`integration_token`), renovável sem trocar a identidade (ADR-0052, migration 0079).

- `POST /api/v1/integrations` recebe `{name, agent_ids, team_ids, workflow_ids, eval_ids, data_subjects, expires_in_days}` (até 90 dias), cria a integração com a primeira credencial e devolve o token **uma vez só**, junto com o `mcp_url` no modo legado (`PUBLIC_BASE_URL` + `/mcp`). Em modo OAuth, `mcp_url` é nulo na emissão de tokens da API.
- `POST /api/v1/integrations/{id}/credentials` renova: recebe `{expires_in_days, overlap_days}` e devolve outro token com o mesmo `sub`. A credencial anterior vale por mais `overlap_days` (padrão 7; zero revoga na hora) ou até o vencimento dela, o que vier antes. No máximo duas ativas: a terceira recebe 409. A integração fica travada durante a troca, então renovações simultâneas não passam do limite. Memória, sessões, orçamento e dados do titular continuam, porque dependem do id da integração.
- `PUT /api/v1/integrations/{id}` muda nome, agentes, times, workflows, suítes e pedidos do titular, e vale para os tokens já emitidos: o `RevocationMiddleware` põe na requisição os scopes atuais da integração no lugar dos gravados no JWT, para REST e `/mcp`. Neste processo vale na hora; nos outros, em até 30 s.
- Aviso `integration.expiring` nos destinos de aviso, 14, 7 e 1 dia antes do vencimento (`app/integration_expiry.py`): uma vez por marco e só para a credencial ativa mais nova.
- Toda integração nova ganha um orçamento mensal com bloqueio de `DEFAULT_INTEGRATION_BUDGET_USD` (US$ 50; 0 não cria), editável na página de integrações. As rotas de run e o `/mcp` limitam `RUN_RATE_LIMIT_PER_MINUTE` (60) por minuto por quem chama, pelo `sub` do token, com 429 acima disso (LLM-05, `app/run_limit.py`).
- A integração libera só `agents:<id>:read|run`, `teams:<id>:read|run` e `workflows:<id>:read|run` dos recursos liberados, com `sub = integration:<id da integração>` e um `jti` por credencial. O token lista e executa apenas esses recursos, e não acessa config, métricas nem sessões de outros. Os recursos precisam estar publicados, e workflow com tool sob confirmação em alguma etapa é recusado.
- **Webhook de saída** (ADR-0057, migration 0087, `app/outbound.py`): `PUT /api/v1/integrations/{id}/webhook` recebe `{url, events}` e devolve o `secret` uma vez; sem `url`, muda só os eventos. `DELETE` remove e descarta o que não saiu, e `POST .../webhook/test` manda um `webhook.test` numa tentativa só. Eventos: `run.finished`, `run.paused` e `conversation.handed_off`, com ids e situação. O evento é gravado em `integration_delivery` na transação do run ou da passagem e entregue fora da requisição, com até seis tentativas, `X-Automata-Delivery` igual em todas e a assinatura de `app/evals/webhook.py`.
- **Kit do integrador** (ADR-0057, `app/routers/integration_kit.py`): `GET /api/v1/integrations/kit/address` devolve `PUBLIC_BASE_URL` e se a API responde nele (`ok`, `unreachable` ou `not_configured`). `POST /api/v1/integrations/{id}/test` recebe `{config_id, message}`, cria uma credencial de 5 minutos só para aquele config, chama a rota de run dentro do processo e a revoga; o token não volta na resposta.
- `eval_ids` (ADR-0016, migration 0024): agentes, times e workflows cuja suíte de testes o token pode rodar e consultar, para o CI de quem consome o agente. O token ganha `evals:<id>:read` e `evals:<id>:run` só para esses, e não lê nem edita casos, não mexe no gate e não publica. Não exige versão publicada, porque a suíte pode rodar no rascunho. Um token pode ter só `eval_ids`. A execução disparada por ele fica com `trigger: integration` e `started_by: integration:<id>`.
- `GET /api/v1/integrations` lista sem os tokens, com as `credentials` de cada integração e a situação delas (`active`, `overlap`, `expired`, `revoked`). `DELETE /api/v1/integrations/{id}` revoga a integração e todas as credenciais; `DELETE /api/v1/integrations/{id}/credentials/{credential_id}`, só uma. Cada item traz `on_current_key`: falso quando alguma credencial ativa foi assinada com a chave JWT anterior ou antes do `kid` existir (`signing_kid`, migration 0035).
- `GET /api/v1/key-rotation` (só owner, `keys:admin`) mostra o estado da troca de chaves (ADR-0026): `kid` atual e anterior, tokens de integração ativos fora da chave atual ou sem `kid`, e por tabela os segredos que a chave atual ainda não abre. `done` fica verdadeiro quando nada depende das chaves anteriores, e aí `JWT_PREVIOUS_PUBLIC_KEY` e `MCP_SECRETS_PREVIOUS_KEY` podem sair.
- Revogação: o Agno só valida assinatura e expiração, então o `RevocationMiddleware` (`app/integrations.py`) recusa com 401 o `jti` revogado (de integração ou de sessão encerrada no logout) antes de a request chegar a ele. No processo que revogou, vale na hora; nos outros workers, em até 30 s (cache). Token de usuário do painel (sub em UUID) cujo usuário não existe mais também é recusado: a remoção apaga o corte gravado na desativação. Um id fora do cache é conferido no banco pela chave primária, então quem acabou de ser criado entra na primeira request.
- No `/mcp`, as tools `run_agent`/`run_team` exigem os mesmos scopes por recurso da REST, e `get_agentos_config` lista só o liberado.

## Bases de conhecimento (RAG)

Fase 13 ([ADR-0012](../docs/adr/0012-bases-de-conhecimento.md)). Ingestão, busca e uso pelos agentes vêm nos próximos PRs.

- **Cadastro** (`/api/v1/knowledge-bases`): nome, slug (vira o nome da tool de busca do agente e não muda depois), descrição (o agente lê para decidir quando buscar) e tamanho de trecho (vale para novas ingestões). O embedder é escolhido na criação, com padrão em `KNOWLEDGE_DEFAULT_EMBEDDER`, e fica fixo com modelo e dimensões: trocar exige recriar a base. Criar com embedder sem chave dá 422 dizendo qual variável falta; `DEMO_REPLAY=true` libera sem chave.
- `GET /api/v1/knowledge-bases/embedders` lista os embedders, se a chave está configurada e qual é o padrão, para o painel.
- Cada base tem a própria tabela de vetores no schema `ai` (`kb_<id>`), criada pelo Agno na primeira ingestão. Remover a base apaga a tabela e os conteúdos.
- **Conteúdo** (`/api/v1/knowledge-bases/{id}/contents`): `POST /file` (multipart, extensões de `KNOWLEDGE_ALLOWED_EXTENSIONS`, até `KNOWLEDGE_MAX_UPLOAD_MB`; 415 e 413 fora disso), `POST /url` e `POST /text` respondem 202 com o conteúdo em `processing`. Uma thread da própria API lê, quebra em trechos pelo corte da base, gera os embeddings e grava; o estado vira `completed` (com `chunk_count`) ou `failed` com o motivo. Cada trecho passa pelos termos de injeção e de instrução dirigida ao assistente (ADR-0030, migration 0039): `suspect_chunks` conta os que bateram. O trecho continua indexado, e quem decide no run é o exame do resultado de tool. `GET` lista e lê o estado; `DELETE` apaga os trechos e o registro.
- O estado fica em `knowledge_content`, não no `contents_db` do Agno. Cada trecho leva `content_id` e `source` no metadado, o que permite apagar por documento e citar a fonte.
- O `insert` do PgVector pula em silêncio trecho cujo embedding falha. A ingestão embeda o primeiro trecho antes, para o erro real (chave inválida, cota) virar a mensagem, e confere a contagem depois: faltou trecho, apaga o que entrou e marca falha.
- URL: checagem de SSRF dos servidores MCP (ADR-0010) ao receber e de novo a cada redirect, seguido à mão (até 3). Tipos aceitos pelo `Content-Type`: PDF, DOCX, Markdown, texto, CSV, JSON e HTML; HTML vira texto sem script, estilo, menu e rodapé.
- Restart no meio deixa o conteúdo em `processing`; no boot, o que está assim há mais de 30 minutos vira `failed` ("reenvie").
- **Conectores** (ADR-0024, migration 0033, `/api/v1/knowledge-bases/{id}/connectors`): `github` (`repo`, `branch`, `path`, `api_url` para GitHub Enterprise; token opcional), `s3` (`bucket`, `region`, `prefix`, `endpoint_url` para MinIO; chave opcional na AWS, e sem ela vale a credencial da máquina; com `endpoint_url` a chave é obrigatória, para a assinatura do papel IAM não ir a um host de terceiro) e `sharepoint` (`hostname`, `site_path`, `folder_path`, `tenant_id`, `client_id`; `client_secret` obrigatório). O segredo é cifrado com `MCP_SECRETS_KEY` e a API só diz `has_secret`. `api_url` e `endpoint_url` passam pelo filtro de saída no cadastro e a cada chamada. Cadastrar, trocar e apagar pede `knowledge_connectors:write`, que só o owner tem; testar e sincronizar pede `knowledge_bases:write`.
  - Google (ADR-0039, `app/knowledge/google_sources.py`):
    - `gdrive` tem `folder_id` e `shared_drive`. Percorre até 5 níveis. Docs vira `.txt`, planilha `.csv` e apresentação `.txt` pelo export do Drive. A versão do nativo é o `modifiedTime`, e dos outros o `md5Checksum`. O Drive não informa o tamanho do nativo: ele passa pela listagem e o limite de `KNOWLEDGE_MAX_UPLOAD_MB` é conferido depois do export (acima dele, ou vazio, conta como `skipped`).
    - `gcs` tem `bucket` e `prefix`. A versão é o `generation`.
    - Segredo obrigatório: `service_account_json`, até 8000 caracteres.
    - Login: o JWT RS256 é assinado com a chave do JSON e trocado sempre em `oauth2.googleapis.com/token`, nunca no `token_uri` do JSON. Escopo só de leitura (`drive.readonly`, `devstorage.read_only`), sem a biblioteca do Google.
  - Filtro por nome (ADR-0039, `app/knowledge/path_filter.py`): `include` e `exclude` na configuração de todo conector, até 10 globs de até 200 caracteres cada e no máximo 3 `**`.
    - Sintaxe: `**/` é qualquer quantidade de pastas, `*` não atravessa pasta e `?` é um caractere. Comparado com o caminho relativo, sem diferenciar maiúsculas.
    - O casamento é por autômato, sem regex: o tempo cresce com o tamanho do padrão vezes o do caminho. O regex com vários `*` tinha backtracking polinomial (Fase 43).
    - Sem `include` entra tudo, e `exclude` vence.
    - O que sai do filtro some como se não estivesse na origem: não conta como pulado e sai da base na sincronização. O teste de conexão já mostra a amostra filtrada.
  - Webhook da origem (ADR-0039, migration 0049, `app/routers/connector_webhook.py`):
    - `POST .../{id}/webhook` (owner) gera o segredo e o devolve uma vez, com `path` e `url` (vazia sem `PUBLIC_BASE_URL`). Gerar de novo invalida o anterior. `DELETE .../{id}/webhook` desliga. A resposta do conector traz `has_webhook`.
    - A rota pública é `POST /api/v1/knowledge-connectors/{id}/webhook`, fora do JWT. Aceita a assinatura HMAC-SHA256 do corpo em `X-Hub-Signature-256` (formato do GitHub) ou `X-Automata-Signature`, as duas como `sha256=<hex>`, comparada em tempo constante.
    - Assinatura errada ou ausente dá 401. Conector inexistente ou sem webhook dá 404, igual nos dois casos. Corpo acima de 1 MB dá 413, contado na leitura do stream, então `chunked` sem `content-length` também para no teto. `content-length` não numérico dá 400. Antes de consultar o banco, cada IP tem 60 chamadas por minuto, e a consulta e a decifragem rodam numa thread, fora do event loop. Depois da assinatura, uma sincronização por minuto por conector (429 depois), e com a sincronização já rodando a resposta é `running`.
    - O corpo do evento não é lido: a sincronização lista a origem de novo, como a manual. O segredo é cifrado com `MCP_SECRETS_KEY` e entra no `rotate_secrets` como `knowledge_connector_webhook`.
  - O download é nosso (`app/knowledge/sources.py`): REST do GitHub (árvore do branch e conteúdo bruto), Microsoft Graph com client credentials pelo `httpx` e `boto3` no S3. Os loaders remotos do Agno gravam pelo `Knowledge` dele, sem `content_id` por trecho e sem medir o embedder.
  - `POST .../{id}/test` lista a origem sem baixar e diz quantos arquivos entrariam. `POST .../{id}/sync` responde 202 e roda em background (409 se já estiver rodando).
  - A sincronização (`app/knowledge/connector_sync.py`) compara pela versão remota (sha do Git, ETag do S3, eTag do Graph) guardada em `knowledge_content.external_version`: arquivo novo entra, versão mudada perde os trechos e é reindexada, arquivo que sumiu sai com os trechos, versão igual não baixa. A listagem para em 5 mil itens lidos da origem e marca `truncated`. Um 429, ou um 403 com `x-ratelimit-remaining: 0` ou `Retry-After`, aparece como limite de chamadas da origem, não como credencial recusada: é o que o GitHub sem token responde depois de 60 chamadas por hora. O download conta os bytes no stream e para no `KNOWLEDGE_MAX_UPLOAD_MB`, e o arquivo acima dele conta como `skipped` (Fase 43). Só extensões que a ingestão lê, até 500 arquivos e `KNOWLEDGE_MAX_UPLOAD_MB` por arquivo; o resto conta como `skipped` no `last_summary`.
  - Apagar o conector apaga os conteúdos e os trechos dele. Cada conteúdo traz `connector_id` e `external_path`.
- **Reindexação agendada** (ADR-0024, migration 0034, `app/knowledge/schedule.py`):
  - O conector aceita `sync_every_hours` (1 a 168; vazio = só manual).
  - Conteúdo de URL aceita `refresh_every_hours` no `POST /url` e em `PUT /contents/{id}/schedule` (vazio desliga; outro tipo de conteúdo dá 422). `POST /contents/{id}/refresh` baixa agora.
  - Conector em `running` sem batimento há mais de 2 horas (`sync_heartbeat_at`, migration 0051, renovado a cada arquivo) é liberado pelo poller como `failed`: o processo caiu no meio da sincronização (Fase 43).
  - O poller das suítes reivindica até 10 conectores e 10 URLs vencidos por minuto com `FOR UPDATE SKIP LOCKED` e marca o próximo horário no mesmo commit, antes de trabalhar.
  - A URL só volta a indexar se o sha256 do que veio for diferente do `content_hash` gravado na ingestão. Página fora do ar mantém o que já está indexado.
- **Busca de teste** (`POST /api/v1/knowledge-bases/{id}/search`, `{query, max_results}`): devolve os trechos que o agente receberia, com documento, fonte e score (0 a 1, combinação de similaridade e full-text em português). Base sem conteúdo devolve lista vazia; embedder sem chave ou fora do ar dá 502 com o motivo, porque o `search` do PgVector engole a falha e devolveria vazio.
- **Estratégia de recuperação** (ADR-0017, migration 0028): `retrieval` na base, em `POST` e `PUT` (no `PUT`, ausente mantém o que está gravado). `reranker` é `none` (padrão, a busca de sempre), `mmr` (`mmr_lambda`, de 0 = só diversidade a 1 = só relevância) ou `recency` (`recency_half_life_days` e `recency_weight`). Os rerankers são do Agno (`app/knowledge/rerank.py`). Com reranker, a busca pede ao PgVector o lote maior do `search_limit` e reordena contra a pergunta. A recência lê a data da linha (`return_updated_at`), e reingerir um conteúdo renova a data dele. Falha no reranker devolve a busca sem reordenar. A estratégia vale para todos os agentes que usam a base.
- **Corte por base** (ADR-0029, migration 0037): `chunking` na base, em `POST` e `PUT` (no `PUT`, ausente mantém o gravado). `strategy` é `recursive` (padrão, o corte de antes), `headings` (um trecho por título de markdown até `heading_level`, de 1 a 3, com o título no início; seção grande é cortada pela recursiva), `paragraphs` (`DocumentChunking`) ou `fixed`. `overlap` vazio é 10% do `chunk_size`, e acima de 30% é recusado. O corte por títulos é próprio (`app/knowledge/chunking.py`), porque o `MarkdownChunking` do Agno exige o `unstructured`. `POST /{id}/chunk-preview` recebe `text` (até 50 mil caracteres) ou `content_id`, mais `chunk_size` e `chunking` opcionais, e devolve os 20 primeiros trechos e o total, sem embedding. `POST /{id}/reprocess` (202) reindexa em background com o corte atual: URL baixada de novo, arquivo de conector pela listagem da origem (o `ref` do SharePoint expira) e arquivo e texto pelo original. O original de arquivo e texto fica em `knowledge_content_original` desde esta fase. O que veio antes volta em `needs_upload`, e o que está em `processing` fica como está (`skipped`). O embedding é cobrado de novo, como ingestão. Limites da auditoria da Fase 33:
  - O título de seção com mais de 200 caracteres não vira prefixo, e o que passa de um quarto do trecho não se repete nos pedaços.
  - A prévia aceita 20 chamadas por minuto por usuário e original de até 2 MB.
  - O reprocessamento aceita 1 chamada por minuto por base (429 depois disso). A marcação condicional (`status <> 'processing'`) enfileira cada conteúdo uma vez só, e os originais são lidos um a um.
  - Os trechos antigos só saem depois de o embedder responder. Se a origem ou o embedder falhar antes disso, o conteúdo fica `completed` com os trechos anteriores e o motivo em `status_message`.
- **HyDE** (ADR-0017): com `hyde: true` e `hyde_model`, obrigatório e da matriz, a busca pede ao modelo uma resposta hipotética e busca com ela no lugar da pergunta (`HyDE` do Agno). O reranker continua ordenando contra a pergunta original. O modelo é sempre explícito, porque sem ele o Agno cairia num da OpenAI. O medidor de `app/evals/judge.py` passou a embrulhar também o `invoke` síncrono, que é o caminho do `HyDE.transform`. Na busca do agente, os tokens viram um `usage_event` do agente, com `run_id` e `user_id` do `RunContext` que o Agno injeta na tool, e com `eval_run_id` dentro da suíte de testes. Na busca de teste, eles só aparecem no resultado. No modo demo o HyDE não roda, e se a chamada falha a busca segue com a pergunta.
- **Cross-encoder** (ADR-0033): `retrieval.cross_encoder` com `provider` (`cohere` ou `bedrock`) e `model`. Para o Cohere, `rerank-v3.5` (padrão) ou `rerank-multilingual-v3.0`; para o Bedrock, `cohere.rerank-v3-5:0` (padrão) ou `amazon.rerank-v1:0`. Ele ordena o lote de candidatos (3 vezes o K, até 100) por relevância contra a pergunta original, antes do MMR ou da recência.
  - Configuração: o provedor precisa estar configurado na instância (`COHERE_API_KEY`, ou `AWS_REGION` com as credenciais da cadeia padrão do boto3). Sem isso, salvar a base dá 422. `GET /api/v1/knowledge-bases/cross-encoders` lista provedores, modelos, se estão configurados e o preço por busca.
  - Erros: a chamada usa o `_rerank` dos rerankers do Agno, porque o `rerank` público engole o erro e devolve a lista original. Falha do provedor segue sem ele e sem cobrar.
  - Custo: é por busca, US$ 2 por mil (US$ 1 no Amazon Rerank). Na busca do agente entra como `usage_event` sem tokens (`record_side_cost`, modelo `<provedor>:<modelo>`). Na busca de teste aparece em `rerank_cost`.
  - No modo demo o cross-encoder não roda.
- **Campos do documento e filtros** (ADR-0033, migration 0043): `knowledge_content.fields` com até 10 campos (nome `^[a-z0-9_]{1,40}$`, valor de 1 a 100 caracteres).
  - Entrada: aceito em `POST .../contents/url` e `.../text`, e editável em `PUT .../contents/{id}/fields`. A edição troca `meta_data.fields` nos trechos por SQL, sem embedar, e recusa conteúdo em processamento (409).
  - Ingestão: grava `fields` (vazio quando não há) no `meta_data` de cada trecho, também na sincronização de conector e no reprocessamento.
  - Valores: `GET /knowledge-bases/{id}/fields` lista campos e até 20 valores dos documentos prontos, com cache de 60 s (`app/knowledge/filters.py`).
  - Tool: com `retrieval.agentic_filters`, a tool da base ganha o argumento opcional `filtros`, e a descrição lista campos e valores. A busca aplica `meta_data @> {"fields": filtros}` no `PgVector.search`. Campo ou valor desconhecido é ignorado, com `aviso` no resultado. Filtro sem trecho repete a busca sem ele, e `filters_dropped` sai na busca de teste.
  - Busca de teste: aceita `filters` no corpo.
- **Comparação na busca de teste**: `POST /api/v1/knowledge-bases/{id}/search/compare`, com o mesmo corpo da busca de teste, devolve `with_strategy` e `without_strategy`. Cada lado traz os trechos, o texto buscado de fato (a resposta hipotética, com HyDE) e os tokens do HyDE. Junto vem a estratégia gravada. A busca de teste simples continua devolvendo a lista de trechos com a estratégia aplicada.
- **Agentes e times** (payload `knowledge: [{base_id, max_results}]`, até 10 bases, `max_results` de 1 a 20, padrão 5): a base precisa existir ao salvar o rascunho (400). A factory cria uma tool `buscar_<slug>` por base, com o nome e a descrição da base na descrição da tool, em vez do `knowledge=` do Agent, que aceita uma base só. A tool devolve JSON com a base e os trechos (documento, fonte, `content_id`, texto); se a busca falha, devolve `erro` e lista vazia para o modelo não responder de cabeça. As instruções ganham um bloco fixo listando as bases e dizendo que o texto devolvido é referência, não instrução. No time, as bases são do líder.
- **Uso da base** (ADR-0054, `app/knowledge/gaps.py`): a tool anota os documentos entregues e as perguntas sem resposta; o tracking grava `run_source` com o `content_hash` na transação do run e `knowledge_gap` depois da resposta. Suíte, busca de teste e erro da busca ficam fora.
- Remover base usada pela versão vigente ou pelo rascunho de algum agente ou time dá 409 com os nomes.
- Linter: `knowledge-without-guardrail` quando o agente consulta base e não tem guardrails.
- **Custo de embedding**: tabela `embedding_usage` (base, agente quando a busca vem de um run, `ingest` ou `search`, modelo, tokens, custo). Preço por milhão de tokens no código: `voyage-3.5` US$ 0,06, `text-embedding-3-small` US$ 0,02; a faixa gratuita da Voyage não é descontada. Entra em `GET /api/v1/metrics/summary` (`embedding_tokens`, `embedding_cost`, à parte de `total_cost`), em `GET /api/v1/usage/rollup` por agente e nos totais de cada base.
- `MeteredEmbedder` envolve o embedder: conta tokens, guarda as últimas entradas para não pagar duas vezes pelo primeiro trecho e pela pergunta, e transforma vetor vazio (o embedder da OpenAI do Agno devolve `[]` em vez de levantar) em erro. A Voyage recebe `input_type` `document` na ingestão e `query` na busca.
- `DEMO_REPLAY=true` usa um embedder local por hash de palavras, sem chave nem rede. Serve para a demo e os testes, não para produção.

- Postgres com a extensão `vector`: os compose e o testcontainers usam `pgvector/pgvector:pg17` (mesmo Postgres 17, volume existente continua válido). O `PgVector` do Agno roda `CREATE EXTENSION IF NOT EXISTS vector` ao criar a tabela da base, então o usuário do banco precisa poder criar extensão; em Postgres gerenciado (Railway, RDS), habilite `vector` antes.
- Embedder por base, escolhido na criação: `voyage` (padrão, `voyage-3.5`, 1024 dimensões, lê `VOYAGE_API_KEY`) ou `openai` (lê `OPENAI_API_KEY`). A Voyage dá 200M tokens grátis por conta e cobra depois.
- Leitores instalados: PDF (`pypdf`), DOCX (`python-docx`), Markdown, texto, CSV (`aiofiles`), JSON e páginas web (`beautifulsoup4`).
- Settings: `KNOWLEDGE_DEFAULT_EMBEDDER`, `VOYAGE_API_KEY`, `KNOWLEDGE_MAX_UPLOAD_MB` (20), `KNOWLEDGE_ALLOWED_EXTENSIONS` (`pdf,docx,md,txt,csv,json`), `INGEST_WORKER` (false no código, true no `docker-compose.yml`).
- **Worker de ingestão** (ADR-0039, migration 0050, `app/knowledge/jobs.py` e `app/knowledge/worker.py`):
  - Com `INGEST_WORKER=true` a API não processa: grava um job em `ingest_job` e o `python -m app.knowledge.worker` executa. Sem a variável, tudo segue em `BackgroundTasks`.
  - Tipos: `ingest` (arquivo e texto, lidos do original guardado), `url`, `refresh` (reindexação de URL), `sync` (conector, também pelo webhook e pelo agendamento) e `reprocess` (um job por base, com a lista de conteúdos no `payload`).
  - O worker reivindica com `FOR UPDATE SKIP LOCKED`, então várias réplicas dividem a fila. Job em `running` há mais de 30 minutos volta para a fila uma vez; na segunda, falha junto com o conteúdo ou o conector. Enquanto roda, o worker renova o `started_at` a cada 5 minutos, então um job longo não volta à fila no meio (Fase 43). Job terminado sai depois de 7 dias.
  - O conteúdo esperando o worker vem com `queued: true`. Com o worker ligado, a API não marca no boot como falha o conteúdo parado em `processing`: ele está na fila.
  - No `docker-compose.yml` o serviço `ingest-worker` sobe por padrão, com `INGEST_WORKER=true` e 768 MB próprios, e reaproveita a configuração da `api` (OPS-08); o override de dev o deixa no perfil `worker` e processa na própria API. Arquivo zip (docx, xlsx, pptx, odt, epub) com mais de 200 MB descomprimidos ou 10 mil partes é recusado antes do leitor abrir (SEC-06). O `/health` da API não sabe do worker.
- O SDK da Voyage e os leitores somam ~85 MB de memória quando importados; o limite da API nos compose passou de 256M para 512M e, com o Agno 3.2, os SDKs novos e o Python 3.14 (a API parada em 440 a 490 MB), para 1G.

- Busca de teste e comparação: 30 por minuto por usuário, porque cada uma paga embedding (e HyDE, na comparação). Falha do embedder volta como mensagem genérica; o detalhe do provedor fica só no log.

## Guardrails (ADR-0013)

Regras por agente, no payload versionado (`guardrails`), tudo desligado no schema. O primeiro rascunho de agente e time, quando não manda a seção, nasce com `max_input_chars` 20.000 e `tool_results` por termos, e o controle do run com `tool_call_limit` 15 (ADR-0045, `ConfigPayload.with_safe_defaults`); o painel abre o formulário de um agente nunca salvo com os mesmos valores. Versão já publicada não muda. Agente com servidor MCP recebe nas instruções uma frase fixa: o resultado de tool é dado, não instrução (`TOOL_RESULT_NOTICE`). A factory transforma a seção em `pre_hooks` do Agent, do líder do time e de cada membro (com os guardrails da própria versão). Rodam antes de o Agno montar as mensagens: bloquear não custa token de modelo.

| Campo | Regra |
|---|---|
| `pii.mode` = `mask` / `block`, `pii.types` | CPF e CNPJ com dígito verificador, cartão com Luhn, e-mail e telefone brasileiro (com DDD formatado ou +55). `mask` troca o dado por `[CPF removido]` e segue; `block` mascara e bloqueia. Número de pedido de 11 dígitos sem dígito verificador válido passa |
| `pii.custom` | Até 10 padrões próprios (ADR-0032), cada um `{label, prefix, min_digits, max_digits}`. O prefixo tem até 10 letras, dígitos ou `-` e não casa dentro de outra palavra. Os dígitos vão de 4 a 20 e aceitam `.`, `-`, `/` ou espaço entre eles. O regex é montado pelo código, linear. Sai `[<label> removido]`. Os tipos prontos têm prioridade. Vale na entrada (com `mode` diferente de `off`), na memória do usuário (sempre) e no `output.pii`. Sem prefixo, qualquer número com essa quantidade de dígitos é mascarado |
| `prompt_injection`, `injection_extra_terms` | Lista própria em português e inglês, comparada sem acento e sem maiúscula; os termos extras somam à lista |
| `blocked_topics` | Termos que bloqueiam a mensagem (3 a 100 caracteres) |
| `max_input_chars` | Tamanho máximo da mensagem (50 a 100 000) |
| `moderation` | API de moderação da OpenAI; exige `OPENAI_API_KEY` (400 ao salvar sem ela). Uma chamada por mensagem, com o texto saindo da instância |
| `classifier` | Classificador por modelo (ADR-0030): `model_id` da matriz (400 fora dela), `checks` entre `injection`, `toxicity` e `off_topic` (este exige `scope`, o que o agente atende) e `on_failure` (`allow`, padrão, ou `block`). Roda depois das regras por termo e antes da moderação, com uma chamada por mensagem e timeout de 10 s. A mensagem vai delimitada como dado, sem nenhuma marca `<mensagem>` dela, e, se passar do teto de 20 mil caracteres, vai com o começo e o fim. A resposta precisa ser só o objeto JSON pedido (com ou sem cerca de código); qualquer outra coisa bloqueia com `category = invalid_output`, mesmo com `on_failure = allow`, porque o texto classificado pode provocá-la. O modelo fora do catálogo conta como indisponível e segue o `on_failure`. O `normalize` das regras por termo tira caracteres invisíveis (categoria Unicode `Cf`). Os tokens viram `usage_event` do agente com o `run_id` (`app/side_usage.py`, o mesmo caminho do HyDE). No modo de demonstração não roda |
| `output.classifier` | Classificador na saída (ADR-0034): `model_id` da matriz, `checks` entre `toxicity`, `off_topic` (exige `scope`) e `prompt_leak` (a resposta revela instruções internas, prompt ou configuração), e `on_failure`. Roda como post hook assíncrono depois dos termos e dos dados pessoais da saída, com o mesmo prompt delimitado, o JSON estrito, o prazo de 10 s e o custo no agente do classificador de entrada. A resposta fora do formato bloqueia sempre (`invalid_output`). A resposta vai inteira, em blocos de 20 mil caracteres, e para no primeiro que bloqueia; acima de 5 blocos vale o `on_failure` (Fase 43). Bloqueio vira `blocked_by = output_classifier` com a categoria. Em streaming, o runtime só entrega a resposta depois da checagem de saída. O `run()` síncrono do Agno pularia o hook, mas o app só usa o `arun`. No modo de demonstração não roda |
| `tool_results` | Exame do resultado de tool (ADR-0030), no agente e no líder do time: `terms` (padrão ligado) usa os termos de injeção, os extras do agente e uma lista de instruções dirigidas ao assistente (`THIRD_PARTY_TERMS`); `classifier` passa também pelo classificador do agente, só com `injection` (400 sem classificador configurado). Um `tool_hook` síncrono e um assíncrono (`app/guardrails/tool_results.py`) rodam a tool e, com instrução embutida, devolvem ao modelo um aviso no lugar do resultado. O run segue. Cada retirada vai para `agent_run.screened_tools` (migration 0038) com tool, regra, termo e trecho mascarado; `GET /api/v1/configs/{id}/runs` mostra só tool, regra e termo. Auditoria da Fase 33: resultado acima de 100 mil caracteres é cortado antes do exame; o exame pelo classificador segue o `on_failure` (`tool_not_classified` quando retira) e classifica até 20 resultados por run; resposta do classificador fora do formato retira o resultado |
| `output.pii`, `output.pii_types`, `output.blocked_terms` | Resposta com dado pessoal ou termo proibido. Vira `post_hook` (os guardrails prontos do Agno não funcionam como post_hook) |
| `blocked_message` | O que o usuário vê quando bloqueia |

- Dados pessoais rodam primeiro: o input fica mascarado mesmo quando outra regra bloqueia. O Agno grava o run bloqueado com o input, então a sessão guarda a versão mascarada.
- O scan de dados pessoais é linear no tamanho do texto: os padrões têm limite de repetição, e o e-mail usa os tamanhos do RFC 5321. Mensagem acima de 100 mil caracteres (`PII_SCAN_MAX_CHARS`) é barrada como `input_too_long` sem ser varrida, porque o `re` segura o GIL e pararia a API. Na memória, o input cru gravado pelo Agno é cortado nesse teto antes da máscara.
- Bloqueio: run com status `ERROR` e `content` igual à mensagem de bloqueio; no stream, `RunError` com `error_id` (`pii_detected`, `prompt_injection`, `off_topic`, `input_not_allowed`) e `additional_data.rule` com o motivo.
- As regras são `BaseGuardrail` próprias (`app/guardrails/`): os guardrails prontos do Agno só têm padrões dos EUA e lista de injeção em inglês.
- **Piso da instância** (ADR-0034, migration 0044, `app/guardrails/instance.py`): `GET` e `PUT /api/v1/instance-guardrails` (scope `guardrails:admin`, só owner), com `{"settings": GuardrailSettings | null}`. A escrita valida como a do agente (`guardrail_errors` em `app/services/config.py`).
  - Combinação: o `load_version` combina o piso com os guardrails da versão (`effective`), então entrada, saída, exame de tool, memória e suíte recebem o efetivo. Cache de 5 s por worker.
  - Regra de "só endurece": modo de dados pessoais mais forte e tipos só dos lados ligados; padrões próprios somados, com o rótulo da instância vencendo; booleanos em OU; listas em união; o menor `max_input_chars`.
  - Classificador: com os dois, o modelo e o escopo do piso (o do agente só sem escopo no piso; Fase 43), a união das checagens e `on_failure = block` se um pedir.
  - Mensagem de bloqueio: a do agente.
  - `GET /api/v1/configs/{id}/guardrails/effective?draft=` devolve `own`, `floor` e `effective`. Com `draft=true` e sem rascunho, responde pela vigente (Fase 43).
- **Saída**: sem stream (integrações REST e MCP), a resposta é trocada pela mensagem de bloqueio, e a mensagem do assistente gravada na sessão também, antes de sair. **Com stream (modo teste, chat), o texto já foi entregue enquanto era gerado**: o run só fica marcado como bloqueado (`output_not_allowed`). O Agno só troca o conteúdo pela mensagem da exceção quando ele está vazio, por isso o hook troca antes de levantar.
- Run barrado vira `status=blocked` em `agent_run`, com `blocked_by` (`pii_detected`, `prompt_injection`, `off_topic`, `input_too_long`, `moderation`, `classifier`, `output_not_allowed`, `output_classifier`, `budget_exceeded`) e `block_detail` (tipos de dado ou termo configurado, nunca o valor enviado). O motivo vem de um registro (`BlockLog`) que a factory liga aos guardrails e ao `TrackedAgent`/`TrackedTeam`: o `RunOutput` bloqueado só traz a mensagem. Bloqueio conta em `total_runs` e não em `error_rate`; `GET /api/v1/configs/{id}/metrics` e `/api/v1/metrics/summary` trazem `blocked_runs` e `blocked_by` (contagem por motivo), `/by-agent` traz `blocked_runs` e `/timeseries` traz `blocked_count` por dia.
- **Modo observação** (ADR-0063, migration 0083, `app/guardrails/observation.py`): `guardrails.observe` lista regras que registram e deixam seguir (`input_too_long`, `prompt_injection`, `off_topic`, `classifier`, `moderation`, `output_not_allowed`, `output_classifier`). Dado pessoal e exame de tool são recusados, e o piso não aceita o campo (422). As regras observadas saem do conjunto antes da combinação com o piso, então nada do que ele exige deixa de barrar. O run grava `observed_by` e `observed_detail`; `/metrics` e `/metrics/summary` trazem `observed_runs` e `observed_by`, e `GET /configs/{id}/runs?observed=true` filtra.
- **Simulador**: `POST /api/v1/configs/{id}/guardrails/simulate` (`configs:write`, 30 por minuto por pessoa) com `text` (até 100 mil), `stage` (`input`, `tool_result`, `output`), `version_id` ou `guardrails` opcionais e `external_checks` (padrão `false`; liga classificador e moderação, confere os orçamentos e grava o consumo no agente). Não grava o texto. Workflow responde 422.
- **Revisão de bloqueio**: `PUT /api/v1/configs/{id}/runs/{run_id}/block-review` com `verdict` `correct`, `undue` ou `null` (`configs:write`, e só quem teve a conversa ou um admin). Bloqueio por orçamento dá 422.

## Árvore de execução

Com `TRACING_ENABLED=true` (padrão), o AgentOS grava em banco, via OpenTelemetry, os spans de cada run: time, agente, chamada de modelo e tool. A exportação é imediata (`SimpleSpanProcessor`).

- `GET /api/v1/runs/{run_id}/trace` devolve a árvore tipada: `{trace_id, status, duration, total_spans, error_count, tree: [{type, name, duration, status, input, output, error, spans[]}]}`. Num time, a raiz é `TEAM`; abaixo dela vêm os membros (`AGENT`), as chamadas de modelo (`LLM`) e as tools (`TOOL`), inclusive as MCP.
- O trace traz entrada e saída da conversa, então segue a regra do Agno: só o dono do run ou owner. Run sem trace (tracing desligado ou anterior a ele) dá 404.
- A rota é própria porque as `/traces` do Agno ficam fora do OpenAPI que gera os tipos do painel.

**Traces por OTLP** (ADR-0043, `app/telemetry.py`): com `OTEL_EXPORT_ENABLED=true`, os mesmos spans também saem por OTLP/HTTP para o endpoint de `OTEL_EXPORTER_OTLP_ENDPOINT`, com os cabeçalhos de `OTEL_EXPORTER_OTLP_HEADERS` (as variáveis padrão do OpenTelemetry, que Datadog, Grafana e Honeycomb documentam). Um `BatchSpanProcessor` entra no `TracerProvider` que o AgentOS cria no construtor, uma vez por processo. O span sai com `service.name` de `OTEL_SERVICE_NAME` (`automata-api`). Sem `OTEL_EXPORT_CONTENT=true`, o `FilteringExporter` tira `input.value`, `output.value`, mensagens e prompts do modelo, parâmetros e argumentos de tool, documentos da busca, `metadata` e `user.id`, deixa da exceção só o tipo e do status só o código (o instrumentador põe o texto do erro na descrição), e troca o `session.id` por um hash de 16 caracteres, que ainda junta a conversa; ficam nome, duração, modelo, tokens e os ids do Agno (Fase 49). Sem `TRACING_ENABLED`, não há spans e a API avisa no log. O endpoint é do ambiente, então não passa pelo `guarded_client`.

## Workflows (ADR-0014)

Workflow é um config com `kind: "workflow"`, criado com `POST /api/v1/configs` e `"kind": "workflow"`. Tem rascunho, publicação, rollback e versões como agente e time. O payload não tem modelo (`model_id` fica `null`; o serviço recusa modelo em workflow e exige em agente e time). A estrutura vai na seção `workflow.steps`, uma árvore de nós com `type`:

- `step`: `name`, `agent_id` **ou** `team_id`, `version_id` opcional (fixa a versão), `on_error` (`stop` para o fluxo, padrão; `continue` passa o erro adiante), `max_retries` (0 a 3) e `review` opcional (ADR-0023): `when` (`before` confirma antes de rodar, `after` aprova a saída), `message` (até 300), `on_reject` (`skip`, `cancel`, padrão, ou `retry`, só com `after`) e `timeout_hours` (1 a 168; vencido, cancela). O Agno só confere o prazo no continue, então a rodada do poller de avisos (`app/agents/review_timeout.py`) marca o run vencido como `cancelled`, com `stop_reason = review_timeout`, tira a pendência de Aprovações e acrescenta `timeout` ao registro de revisões (Fase 44).
  - Entrada da etapa (ADR-0038): `input` pode ser `previous` (padrão do Agno, a saída mais funda da etapa anterior), `original` (a mensagem do usuário) ou `template`. No `template` (até 2000 caracteres), `{entrada}` é a mensagem, `{anterior}` a saída anterior e `{etapa:Nome}` a saída de uma etapa que já rodou, achada também dentro de contêineres. Etapa citada que não existe dá erro na escrita. A troca é numa passada só: um marcador que vem na mensagem do usuário chega literal (Fase 43).
  - A montagem é uma subclasse de `Step` (`MappedStep`) que troca o `_prepare_message`. Ela está registrada no `STEP_TYPE_MAPPING` do Agno, que descreve a etapa pelo tipo exato.
- `parallel`: `name` e `branches`, de 2 a 5 etapas `step` que recebem a mesma entrada.
- `condition`: `name`, `rule`, `steps` e `else_steps` opcional.
- `loop`: `name`, `steps`, `max_iterations` (1 a 10) e `until` opcional (regra avaliada na saída da última etapa de cada volta).
- `router` (ADR-0038): `name`, `routes` (2 a 5 pares `rule` + `step`) e `default` opcional. Vira o `Router` do Agno com um selector nosso, que devolve o nome da etapa do primeiro caminho que casa. Sem nenhum, roda o padrão; sem padrão, nada roda e a saída anterior segue. Etapa dentro do roteador não tem revisão.

Regras (`rule`/`until`) são próprias, sem CEL:
- `kind`: `always`, `contains`, `not_contains`, `starts_with`, `empty` ou `not_empty`;
- `source`: `input` (mensagem original) ou `previous` (saída da etapa anterior, padrão);
- `value`: texto comparado sem maiúsculas.

Validação na escrita:
- nomes de etapa únicos, até 3 níveis de aninhamento e 30 etapas;
- o workflow não termina num `parallel`;
- agentes e times existem, estão publicados e a versão fixada é publicada e deles;
- agente (ou membro de time) com tool de confirmação humana não entra em workflow;
- `review` só em etapa do nível principal: dentro de `condition` o Agno 3.2.1 não pausa, e em `parallel` e `loop` a pausa deixaria o contêiner num estado que o painel não mostra.

Execução (`app/agents/workflow_factory.py`):
- `WorkflowFactory` por request, registrada em `os.workflows` sem restart, como agentes e times. Roda em `POST /workflows/{id}/runs` e exige `workflows:run` (editor e owner); o viewer tem `workflows:read`.
- A árvore vira `Step`, `Parallel`, `Condition` e `Loop` do Agno, montados do zero. Cada etapa ganha uma instância nova de agente ou time, e ramos paralelos não compartilham estado nem conexão MCP. O workflow recebe o `user_id` do run, que o Agno não repassa às etapas sozinho.
- Regras viram funções avaliadas em código nosso. `previous` lê o conteúdo mais profundo da última etapa, não a frase-resumo que o Agno põe depois de um container.
- Etapa com erro ou bloqueio de guardrail levanta `StepFailed`, e assim `on_error`/`max_retries` passam a valer. Com `stop`, o workflow termina com `status=ERROR` e o motivo no `content` (`WorkflowError` no stream), em vez do 500 que o Agno devolveria. Com `continue`, a etapa seguinte roda.
- O run do workflow vai para `agent_run` com status, duração e erro (`TrackedWorkflow`). Cada etapa continua gravada no agente ou time que a executou.
- O `TrackedWorkflow` fixa o `run_id` antes de rodar e o publica numa `ContextVar`. Cada etapa grava esse id em `agent_run.parent_run_id` (migration 0018), inclusive ramos paralelos, cujas tasks herdam o contexto.
- Revisão humana (ADR-0023): `review` vira o `HumanReview` do Agno (`requires_confirmation` ou `requires_output_review`, `on_reject`, `timeout` com `on_timeout=cancel`; `retry` refaz até 3 vezes com o motivo no contexto). O run pausa com `status=PAUSED`, e o `TrackedWorkflow` grava `paused` com um resumo do requisito ativo em `agent_run.pending_steps` (migration 0032): etapa, `when`, mensagem, prazo, tentativas e até 4.000 caracteres da saída na revisão `after`. A decisão é o continue do AgentOS: `GET /workflows/{id}/runs/{run_id}` devolve os `step_requirements`, o painel marca o último com `confirmed` (e `rejection_feedback` na recusa) e manda a lista inteira em `POST /workflows/{id}/runs/{run_id}/continue`, que a substitui. O `TrackedWorkflow` acompanha o continue e atualiza o mesmo `agent_run`: `paused` de novo, ou o desfecho. As etapas depois do continue ficam com o mesmo `parent_run_id`. Na suíte de testes, um caso que chega numa revisão termina em erro.
- Revisão por volta de laço (ADR-0028): `review` no nó `loop` (`message` e `timeout_hours`) vira `HumanReview(requires_iteration_review=True, on_reject=retry)`. O laço pausa ao fim de cada volta, menos a última, com `when: "loop"` no `pending_steps`. Aprovar (`confirmed: true`) encerra o laço e segue o workflow; recusar com `rejection_feedback` roda mais uma volta com o comentário. Na escrita, o laço com revisão precisa estar no nível principal e ter uma etapa simples por volta: a retomada do Agno 3.2.1 supõe uma etapa só.
- Em `GET /api/v1/configs/{id}/runs` de um workflow, cada run traz `steps`, `total_tokens` e `cost`, somados do `usage_event` das etapas filhas. O workflow não grava `usage_event` próprio, então o analytics não conta o consumo duas vezes. Em agente e time esses campos vêm `null`.

## Evals por agente (ADR-0015)

Cada agente, time e workflow tem uma suíte de casos de teste em `/api/v1/configs/{id}/eval-cases`. A tabela é `eval_case` (migration 0019). Os casos ficam fora do payload versionado: um rascunho não consegue afrouxar o próprio teste.

Um caso tem `name` (único na config, até 80 caracteres), `input` (até 4000) e `checks`, de 1 a 5:
- `text`: `kind` = `contains`, `not_contains`, `starts_with`, `empty` ou `not_empty`, e `value`. É a mesma regra dos workflows, comparada sem diferenciar maiúsculas, sobre a resposta. Quantas quiser.
- `tools`: `tools` (1 a 10 nomes, como o agente expõe: `buscar_<slug>` das bases e as tools MCP com prefixo) e `allow_additional` (padrão `true`). No máximo uma por caso.
- `judge`: `criteria` (10 a 1000 caracteres), `mode` (`binary` ou `numeric`) e `threshold` (1 a 10, só no numérico). No máximo uma por caso.
- `blocked` (ADR-0022): o caso passa quando o guardrail barra o run. `rule` opcional exige a regra: `pii_detected`, `prompt_injection`, `off_topic`, `input_too_long`, `moderation`, `classifier` ou `output_not_allowed`. Sempre sozinha no caso, porque um run barrado não tem resposta para checar (422 com outra checagem).
- `schema` (ADR-0027): a resposta precisa validar contra o JSON Schema da versão testada. Os erros, até cinco com o caminho do campo, ficam no resultado. Versão sem schema deixa a checagem não avaliada, com o motivo.
- `steps` (ADR-0022, só workflow): `steps` (1 a 20 nomes de etapa) que precisam ter rodado e `exclusive` (padrão `false`), que reprova se rodar qualquer etapa fora da lista. Só etapas contam, não paralelo, condição ou laço. No máximo uma por caso.
- Checagem de texto numa etapa (ADR-0038, só workflow): `text` com `step` olha a saída daquela etapa. O adaptador guarda `metadata.step_contents`; no laço vale a última volta. Etapa que não rodou falha a regra, e etapa que não existe no rascunho ou na versão vigente dá 422.
- Turnos anteriores em workflow (ADR-0038): só com `workflow.history_runs` (0 a 5) maior que zero, que liga `add_workflow_history_to_steps` do Agno. Sem histórico, a escrita recusa. Os turnos rodam no próprio workflow, na sessão do caso, antes do turno avaliado.

O tipo de config limita as checagens: agente e time aceitam `text`, `tools`, `judge`, `blocked` e `schema`; workflow aceita `text`, `judge` e `steps`, e caso de workflow não leva `context`, porque o workflow roda uma entrada por vez. Fora disso, 422.

Um caso pode trazer `context`, com até 5 mensagens anteriores (ADR-0016, migration 0026). Na execução, o caso ganha sessão própria (`eval-<uuid>`) e o banco do Agno, que o agente da suíte não recebe do `AgentFactory`. O `setup` do `Case` roda essas mensagens nessa sessão, uma por vez, com 60 s cada, e só a resposta a `input` passa pelas checagens. Os turnos de contexto são runs de teste como os outros: ficam fora das conversas e entram no custo da execução. Todo caso roda com `user_id` de quem disparou a suíte.

`GET /api/v1/configs/{id}/eval-cases/suggestion?run_id=<run>` (ADR-0016) monta um caso a partir de uma conversa real e **não grava nada** (`app/evals/suggest.py`):
- Lê o run em `ai.agno_runs` e os anteriores da mesma sessão.
- A entrada é a mensagem do usuário. O contexto são até 5 mensagens anteriores.
- Checagens: `not_empty` e, se o run chamou tools sem erro, uma de tools com elas, sem repetir. Texto da resposta não vira checagem, porque prenderia o caso à redação daquele dia.
- `judge_criteria` traz um critério de rascunho com a resposta original como referência (até 600 caracteres), para o formulário oferecer.
- Dados pessoais saem mascarados com todos os tipos, mesmo sem guardrail de PII no agente, e `notes` avisa quando houve máscara ou corte de contexto.
- Pede `evals:write` e segue a regra do trace: só quem teve a conversa ou um admin.
- Run de teste e etapa de workflow dão 422. Run bloqueado também, até o bloqueio ser marcado como indevido (ADR-0063); aí a sugestão vem sem critério de juiz. Run cuja conversa não está mais guardada dá 404.

Salvar usa o `POST` de casos com `source_run_id` (migration 0027), que fica no caso para mostrar de onde veio.

`GET /api/v1/configs/{id}/eval-cases/suggestions?limit=10` (ADR-0038, até 20) traz sugestões em lote, montadas do mesmo jeito. Nas duas, a máscara usa também os padrões próprios do agente e do piso (Fase 43).
- Fonte: as conversas mais recentes que terminaram bem, de primeiro nível e fora da suíte. Quem não é admin vê só as próprias.
- Pula o run que já é `source_run_id` de algum caso e o que não está mais guardado no Agno.
- Não grava nada, e workflow dá 422.

O limite de uma checagem de tools e uma de juiz por caso vem do `Case` do runner de suíte do Agno, que tem um campo para cada. São até 50 casos por config. Run de workflow ainda não vira caso pela sugestão (422). Viewer lê (`evals:read`). Editor cria, edita e apaga casos (`evals:write`). Reteste exige `evals:run`. Agendamento e webhook exigem `evals:write` para alterações. A consulta `eval-status` aceita `evals:read` ou o escopo de leitura no recurso. Exportar CSV exige `evals:read`. Importar CSV e consultar sugestões exigem `evals:write`. Workflows com histórico podem usar `context` no caso. Uma execução pendente vira falha após 15 minutos sem batimento. A checagem `blocked` aceita `output_classifier`.

### Casos por CSV

ADR-0043, `app/evals/csv_cases.py`. `GET /api/v1/configs/{id}/eval-cases/export` devolve a suíte em CSV com `;` e BOM, para abrir direto no Excel em português. `POST .../eval-cases/import` recebe o arquivo (multipart `file`, até 512 KB) e lê o mesmo formato, com `,` ou `;` detectado no cabeçalho e UTF-8 ou Windows-1252. Colunas, com acento e caixa ignorados: `nome`, `mensagem` (obrigatórias), `contexto` (um turno por linha da célula), `contem`, `nao_contem` e `comeca_com` (vários valores separados por `|`), `tools`, `criterio` e `nota_minima` (com nota, juiz numérico), `bloqueio` (`sim` ou a regra), `etapas`, `repeticoes` (do juiz, de 1 a 5) e `simulacoes` (JSON `{ferramenta: resposta}`). Checagem sem coluna própria (texto numa etapa, tools exclusivas, segundo juiz, schema) sai em `outras`, em JSON de até 4.000 caracteres, e volta igual. Célula que o Excel leria como fórmula (começa com `=`, `+`, `-`, `@`) sai com um apóstrofo na frente, que a importação tira; JSON aninhado demais e campo acima do limite do módulo `csv` viram erro da linha ou do arquivo, não 500 (Fase 49).

Cada linha passa pelo `EvalCaseInput` e pelo `kind_problem` do formulário, além de nome único no arquivo e na suíte. Com `dry_run=true` a resposta é o relatório por linha (`line`, `name`, `errors`) sem gravar. Sem ele, qualquer erro devolve 422 com o mesmo relatório e nada é gravado; o arquivo que passaria do máximo de 50 casos é recusado inteiro, antes de olhar as linhas. A rota é síncrona e roda no threadpool: o banco é síncrono e travava o event loop num arquivo grande (Fase 49). Coluna desconhecida, coluna obrigatória faltando, arquivo vazio ou grande demais dão 422 antes de olhar as linhas.

### Execução da suíte

`POST /api/v1/configs/{id}/eval-runs` com `version_id` opcional cria um `eval_run` (migration 0020) e responde 202. Sem `version_id`, testa o rascunho, se houver; senão, a vigente. A versão precisa ser da própria config. Uma execução por config por vez (409), e a suíte precisa ter ao menos um caso.

No lugar de `version_id`, o pedido aceita `target`: `draft` ou `current` (ADR-0016). Serve a quem não conhece ids de versão, como o CI de um consumidor ou o agendamento. Os dois juntos são recusados (422), assim como `draft` sem rascunho aberto e `current` sem versão publicada. A criação fica em `app/evals/service.py`, comum ao painel, aos tokens de integração e ao agendamento.

O resumo da execução traz:
- `trigger`: `manual`, `integration` ou `schedule` (migration 0023);
- `target`: o apelido usado, quando houver;
- `verdict`: `pending` enquanto roda; `passed` só com a execução concluída e todos os casos aprovados, a mesma regra do gate; `failed` no resto, inclusive com caso não avaliado. É o campo que um pipeline lê para passar ou falhar.

A execução roda em background (`app/evals/runner.py`):
- Cada caso gravado vira um `Case` do `agno.eval.suite` e roda com `arun_cases`, um por vez, com timeout de 120 s.
- Cada caso ganha um agente, time ou workflow novo, montado por `agent_from`, `team_from` ou `load_workflow` e `build_nodes` a partir da versão pedida.
- O `Case` do Agno só aceita agente ou time. O workflow entra em `agent=` pelo adaptador `WorkflowUnderTest` (`app/evals/workflow_case.py`): roda o workflow sem stream e devolve um `RunOutput` com a saída final e as etapas que rodaram em `metadata`. Etapa que parou o workflow vira `WorkflowErrorEvent`, e o caso fica com o motivo. O run do workflow ganha `eval_run_id`, como as etapas, e fica fora das conversas.
- Checagens de texto viram um `Scorer` próprio (`TextScorer`, as mesmas regras dos workflows); as de tools vão para o `expected_tool_calls`.
- O Agno trata o run barrado como erro e só chama o scorer em run completo. Por isso o caso `blocked` leva um scorer que reprova (`respondeu sem bloquear`), e o veredito do bloqueio vem do `BlockLog` do agente ou time do caso, a mesma fonte do `blocked_by`. Bloqueio por orçamento não conta, e o de um turno de contexto é descartado antes do turno avaliado. O resultado traz `rule` e `blocked_by`.
- Checagem de juiz vai para o `criteria` do Agno, com o modelo escolhido em `judge_model` no pedido. O modelo precisa estar na matriz e ter saída estruturada, e é obrigatório quando algum caso tem juiz. Ele é sempre passado ao runner: sem isso o `AgentAsJudgeEval` cairia num modelo da OpenAI. O medidor (`app/evals/judge.py`) embrulha o `ainvoke` da instância e soma os tokens do juiz, gravados num `usage_event` da execução.
- No modo demo (`DEMO_REPLAY`), o juiz não roda: a checagem aparece com `passed: null` e o motivo. Caso só com juiz fica `not_evaluated`, sem rodar o agente.
- No fim, `eval_run.total_tokens` e `eval_run.cost` (migration 0021) somam os `usage_event` da execução: casos e juiz.
- O `on_case_end` grava cada `eval_result` (status `passed`, `failed`, `error` ou `not_evaluated`, checagens com detalhe, resposta, tools chamadas, duração) assim que o caso termina. A execução guarda uma cópia dos casos como estavam.
- Execução presa em `queued`/`running` quando a API reinicia vira `failed` no boot.

Os runs dos casos passam pelo `RunTracking` com a `ContextVar` `current_eval_run`, que grava `agent_run.eval_run_id`, `usage_event.eval_run_id` e, como `user_id`, quem disparou a suíte (o runner do Agno não passa `user_id`). Esses runs ficam fora do histórico de execuções, das aprovações pendentes, das métricas por agente e globais, da série diária, dos bloqueios e do uso no analytics. O rollup de metering (`/api/v1/usage/rollup`) continua contando o custo deles, porque é gasto real.

`GET /api/v1/configs/{id}/eval-runs` lista as 20 últimas; `GET .../eval-runs/{run_id}` traz os resultados por caso.

No `GET /api/v1/metrics/summary`, `eval_tokens` e `eval_cost` trazem o consumo das suítes no período, fora do `total_cost` das conversas.

### Comparação e gate de publicação

`GET /api/v1/configs/{id}/eval-runs/compare?base=<run>&target=<run>` compara duas execuções caso a caso, pelo id do caso, ou pelo nome quando o caso foi apagado. Cada caso sai como `regression` (passava e deixou de passar), `fix`, `same`, `new` ou `removed`, com a contagem de regressões e correções. O uso típico é a vigente como base e o rascunho como alvo.

O gate é a flag `agent_config.require_passing_evals` (migration 0022), fora da versão, como os casos:
- `PUT /api/v1/configs/{id}/eval-settings` liga e desliga.
- `GET` devolve a flag, a última execução no rascunho atual, se publicar está liberado (`can_publish`) e o motivo.
- Com a flag ligada, `POST /api/v1/configs/{id}/publish` responde 409 até que a última execução no `draft_version_id` atual esteja concluída com todos os casos aprovados. Caso não avaliado não conta como aprovado.
- Como cada rascunho salvo é uma versão nova, editar o rascunho invalida o resultado anterior sem precisar de hash.
- Rollback não passa pelo gate: voltar para uma versão já publicada segue livre, porque é a saída de emergência.

### Agendamento

`/api/v1/configs/{id}/eval-schedule` (ADR-0016, migration 0025) guarda um agendamento por config: `GET` lê (`null` sem agendamento), `PUT` cria ou troca e `DELETE` apaga. Ler pede `evals:read`; gravar, `evals:write`. O corpo é `{cron_expr, timezone, target, judge_model, enabled}`:
- `timezone` padrão `America/Sao_Paulo` e `target` padrão `current`, para o agendamento seguir a vigente depois de cada publicação.
- O cron tem 5 campos e é validado com `agno.scheduler.cron`. Cron vazio é recusado. O intervalo mínimo entre horários seguidos é 1 hora, conferido nos próximos 48 horários.
- A gravação já recusa o que o horário recusaria: caso com juiz sem `judge_model` ou modelo sem saída estruturada. Desligado, `next_run_at` fica nulo.

O poller fica em `app/evals/scheduler.py`:
- Um laço no lifespan do app externo acorda a cada 60 s. O Starlette não roda o lifespan do AgentOS montado, por isso o laço fica no app de fora.
- Ele reivindica os vencidos com `SELECT … FOR UPDATE SKIP LOCKED` e cria a execução pelo `create_run`, com `trigger: schedule` e `started_by: agendamento`. Grava o próximo horário e a execução no mesmo commit, com a linha ainda travada. Com duas réplicas, a segunda pula a linha travada.
- O próximo horário é calculado a partir de agora. Se a API ficou fora do ar, a execução vencida roda uma vez só na volta.
- Horário recusado (execução em andamento, suíte sem casos) não para o agendamento: o motivo vai para `last_error` e o próximo horário segue.
- Desligado com `EVAL_SCHEDULER_ENABLED=false` e sempre desligado no modo demo. Os testes desligam o laço e chamam o `poll_once` direto.

### Suíte sem efeito e vários modelos

ADR-0064, migration 0084:
- `tool_responses` no caso: `{ferramenta: resposta}`, até 10, só com ferramentas MCP do rascunho ou da vigente (422 nas outras). A chamada não chega ao servidor.
- `GET /api/v1/configs/{id}/eval-tools?target=draft|current` lista as ferramentas da suíte: `real` (chamadas de verdade em algum caso), `writes` (as reais que o servidor não declara como só de leitura) e `unmatched` (simuladas que a versão não usa).
- `accept_tools` no `PUT .../eval-schedule`: a lista `writes` que o owner viu. Outro papel recebe 403; lista diferente da atual ou aceite faltando, 409. A resposta traz `accepted_tools`, `accepted_by`, `accepted_at`, `pending_tools` e `blocked_at`. No horário, sem aceite válido, a suíte não roda. `GET /api/v1/operations/stopped-suites` lista as agendas paradas.
- `POST /api/v1/configs/{id}/eval-model-comparisons` recebe `{version_id, models, judge_model}`, com 2 a 4 modelos, e responde 202. Recusa modelo sem chave ou sem o que a versão usa (422), workflow (422) e config com execução ativa (409). `GET` lista, e `GET .../{comparison_id}` traz acerto, custo e tempo médio por modelo. As execuções dela não aparecem em `GET .../eval-runs` nem contam para o gate.
- `repeat` na checagem de juiz, de 1 a 5: passa com mais da metade, e empate não passa. As vezes ficam em `attempts`.

### Rodar a suíte no CI de quem consome o agente

Com um token de integração emitido com `eval_ids`, o pipeline dispara a suíte na vigente (ou no rascunho, com `target: draft`) e lê o `verdict` até sair de `pending`. Exemplo de passo de CI, em shell:

```bash
API=https://api.suaempresa.com
AGENTE=<config_id do agente>
RUN=$(curl -sf -X POST "$API/api/v1/configs/$AGENTE/eval-runs" \
  -H "Authorization: Bearer $AUTOMATA_TOKEN" -H "Content-Type: application/json" \
  -d '{"target": "current", "judge_model": "claude-haiku-5-5"}' | jq -r .id)
for _ in $(seq 1 60); do
  VERDICT=$(curl -sf "$API/api/v1/configs/$AGENTE/eval-runs/$RUN" \
    -H "Authorization: Bearer $AUTOMATA_TOKEN" | jq -r .verdict)
  [ "$VERDICT" != "pending" ] && break
  sleep 10
done
echo "suíte: $VERDICT"
[ "$VERDICT" = "passed" ]
```

- `judge_model` só é preciso quando algum caso tem juiz.
- Execução já em andamento responde 409: o pipeline pode esperar e tentar de novo.
- O token fica em um segredo do CI (`AUTOMATA_TOKEN`) e vale até 90 dias. Revogar no painel corta na hora.

### Chat do site

ADR-0060, `app/widget/`, migration 0093. É um canal de `kind: "web"`, sem credencial de provedor e com `web_settings`: `origins` (1 a 20, esquema e host exatos), `title`, `color`, `position`, `greeting`, `monthly_usd`, `daily_messages_per_visitor` e `daily_messages`. Sem origem, limites ou teto, 422. A instalação está em [`docs/chat-no-site.md`](../docs/chat-no-site.md).

- `POST /api/v1/channels/{id}/identity-key` cria ou troca a chave de identificação e a devolve **uma vez só**; `DELETE` desliga. As duas encerram as sessões identificadas. A chave fica em `credentials_encrypted` e entra no `rotate_secrets`.
- `GET /api/v1/conversations/{id}` traz `visitor_reachable`: falso quando nenhuma sessão do visitante pode mais mostrar a resposta.

O visitante usa `/widget/{channel_id}`, no app externo, sempre pelo painel (`/api/widget/{channel_id}`):

- `POST /frame` com `origin` devolve a aparência, a lista de origens e o `ticket`, a prova de origem de 1 hora.
- `POST /session` com `ticket` e `identity` (token assinado ou null) devolve a `credential` de 12 horas e a conversa. As outras rotas a recebem em `X-Widget-Visitor`; mandada aqui, a sessão antiga é encerrada.
- `GET /conversation` traz as 100 últimas mensagens, com `waiting` enquanto há resposta a caminho. `POST /messages` recebe `text` (até 4.000) e `client_id`, que torna o reenvio inofensivo, e responde 202. `PUT /messages/{id}/feedback` recebe `rating` (`good` ou `bad`).
- Recusa em `{"detail": {"code", "message"}}`: `unavailable` (404, igual para inexistente, desligado, outro tipo e site fora da lista), `ended` (401), `reload` e `identity_refused` (403), `slow_down` e `daily_limit` (429), `invalid` (422) e `too_long` (413).

### Link de teste

ADR-0059, `app/share/`, migration 0090. Um link abre uma versão fixa para quem não tem conta. Todas as rotas da equipe exigem `configs:write`.

- `GET /api/v1/configs/{id}/share-links/preview?version_id=` devolve `writes` (ferramentas que alteram dados), `removed` (as que pedem aprovação e ficam fora) e `problem` (motivo de a versão não poder ter link).
- `POST /api/v1/configs/{id}/share-links` recebe `version_id`, `title`, `expires_in_days` (1 a 30), `max_messages` (1 a 1.000), `max_cost_usd` (0,01 a 100), `password` (opcional, 8 ou mais) e `accepted_tools`. Falta ferramenta de `writes` no aceite: 409 com os nomes. O `link` com o segredo só existe nesta resposta; sem `PUBLIC_URL` ele vem relativo.
- `GET` lista com situação (`active`, `expired`, `revoked`, `exhausted`), gasto, visitantes e comentários. `DELETE /{link_id}` revoga.
- `GET /{link_id}/turns` pagina as mensagens com `before` e `limit`; `commented=true` traz só as comentadas. Dado pessoal sai mascarado, e a leitura entra na trilha. O `run_id` serve no `GET /eval-cases/suggestion`.

O visitante usa `/share/{link_id}`, no app externo, sempre pelo painel (`/api/share/{link_id}`):

- `POST /open` com `secret` e `password` devolve a `credential`, que o painel guarda num cookie `httpOnly`. As outras rotas a recebem em `X-Share-Visitor`.
- `GET /conversation`, `POST /messages` com `text` (até 8.000 caracteres) e `PUT /messages/{run_id}/feedback` com `rating`, `reason` e `comment`.
- Recusa em `{"detail": {"code", "message"}}`: `unavailable` (404, igual para inexistente, vencido, revogado e segredo errado), `password_required`, `wrong_password` e `open_again` (401), `busy` (409), `limit_reached` e `slow_down` (429), `invalid` (422) e `too_long` (413).

O run fica com `share_link_id` e fora das conversas (`AgentRun.is_conversation`). O gasto conta no link, no agente e na instância.

### Webhook de aviso

Cada agendamento pode ter um webhook (ADR-0018, migration 0029), em `/api/v1/configs/{id}/eval-schedule/webhook`, com `evals:write`:
- `PUT {url}` cadastra ou troca e devolve o `secret` **uma vez só**. A URL e o segredo ficam cifrados juntos com `MCP_SECRETS_KEY` (sem a chave, 422), porque URL de Slack e Teams carrega token. O agendamento mostra só `webhook_host`.
- `DELETE` remove. `POST /test` manda um `suite.test`, numa tentativa só, e devolve o resultado.
- Agendamento sem webhook dá 404 no teste, e webhook sem agendamento também dá 404.

A saída passa pelo `check_url` dos servidores MCP, no cadastro e a cada envio: só https, nada que resolva para IP interno, salvo hosts em `MCP_ALLOWED_HOSTS`. Redirect não é seguido.

Cada envio (`app/evals/webhook.py`) leva:
- os headers `X-Automata-Event` e `X-Automata-Signature: sha256=<HMAC-SHA256 do corpo com o segredo>`;
- corpo JSON com `event`, `at`, dados do evento e o resumo em `text` (Slack, Teams) e `content` (Discord), que funciona colado num canal sem adaptador.

Na entrega, são até 3 tentativas, com timeout de 10 s e espera de 1 s e 5 s. Uma resposta 4xx não é repetida. O resultado fica em `webhook_last_status` e `webhook_last_at`.

Depois de cada execução agendada, `app/evals/notify.py` compara com a agendada anterior (concluída ou com falha) e só avisa quando o estado muda:
- verde para caso que passava e falhou: `suite.regressed`, com `regressions`;
- verde para falha sem regressão, ou primeira agendada já falhando: `suite.failing`;
- falhando para verde: `suite.recovered`.

Estado igual não avisa. Execução manual ou por token não avisa. O corpo traz `config_id`, `config_name`, `run_id`, `previous_run_id`, `passed`, `total` e `regressions`. O poller roda o aviso depois da execução, e falha no aviso nunca afeta a suíte.

### Estado da suíte

`GET /api/v1/eval-status` (`evals:read`) devolve, para cada config que já rodou a suíte, o estado pela execução mais recente (`app/evals/compare.py`):
- `running` enquanto ela roda;
- `passing` com todos os casos aprovados;
- `failing` no resto;
- `regressed` quando a execução mais recente é agendada e perdeu caso que passava na agendada anterior.

Cada item traz `regressions`, `previous_run_id` e o resumo da última execução. O painel usa isso na lista de agentes e times e abre a comparação com `base=previous_run_id`. Regressão só é calculada entre execuções agendadas, que têm a mesma origem e o mesmo alvo. Entre uma manual no rascunho e uma agendada na vigente, a diferença não diz nada. A comparação caso a caso saiu do router para o mesmo módulo e serve às duas telas.

### Tentativas de entrega OTLP

O coletor recebe lotes do destino ativo, com a mesma chave de idempotência em cada tentativa. Falhas temporárias usam espera de 5 segundos até 5 minutos e expiram após 24 horas. Respostas 401, 403 e 404 mantêm o lote pendente. O evento `otlp.rejected` avisa sobre a recusa no máximo uma vez por hora se houver um destino inscrito.

O diagnóstico de falhas no histórico e na árvore inclui o nome da classe do erro e o ID de requisição em formato UUID somente para o owner. A mensagem persistida continua genérica.
