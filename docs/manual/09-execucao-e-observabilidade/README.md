---
tags: [módulo, execução, observabilidade]
adrs: [0011, 0013, 0020, 0031, 0037, 0040, 0043, 0054]
---

# 09 · Execução e observabilidade

[← Mapa](../00-mapa.md) · registra o que acontece em [01 · Agentes](../01-agentes/README.md), [02 · Times](../02-times/README.md) e [03 · Workflows](../03-workflows/README.md)

## 1. O que é

Toda vez que um agente, time ou workflow responde, o Automata grava uma **execução** (run): quem pediu, quanto tempo levou e como terminou.

| Status | Significa |
|---|---|
| `success` | Respondeu |
| `error` | Falhou |
| `blocked` | Um guardrail ou orçamento barrou ([módulo 05](../05-guardrails/README.md)) |
| `paused` | Espera uma aprovação humana |
| `cancelled` | Cancelado, inclusive por prazo de revisão vencido |

Com esses registros, o painel mostra a lista de execuções de cada agente, a taxa de erro, o tempo de resposta típico (**p50**) e o dos casos lentos (**p95**), e um **Analytics** da instância inteira. Cada execução abre como uma **árvore**: o time, os agentes, as chamadas ao modelo e as ferramentas, com a duração de cada passo.

Pedidos em segundo plano entram numa **fila** no banco que sobrevive a reinício. Os mesmos rastros podem ir para o Datadog, o Grafana ou o Honeycomb da empresa (**OTLP**), sem o texto da conversa. A API escreve log em JSON com um id por requisição e tem um `/health` para monitor externo.

## 2. Que problema resolve

- **"Está funcionando?"** Taxa de erro e tempo de resposta por agente, sem abrir o banco.
- **"Por que demorou?"** A árvore mostra qual ferramenta ou qual chamada ao modelo levou o tempo.
- **"O que falhou hoje?"** A caixa de entrada de **Operação** junta as falhas recentes.
- **Pedido longo sem prender a conexão.** O run em segundo plano responde na hora e roda na fila.
- **A empresa já tem observabilidade.** O OTLP manda os rastros para a ferramenta que ela usa.

## 3. Como usar

1. **Execuções** (aba do agente, time ou workflow): lista paginada, com filtro por status, período e **barradas só em observação** ([módulo 05](../05-guardrails/README.md)), atualizada a cada 5 segundos. Abrir uma execução mostra a árvore e, no workflow, as decisões de revisão.
   - **Avaliar a resposta:** quem teve a conversa, ou o owner, marca **Boa resposta** ou **Resposta ruim** na execução aberta ou no modo teste, com motivo e comentário opcionais. Clicar de novo na nota marcada desfaz. O filtro **Avaliadas como ruins** junta as que pedem correção, e dali a conversa vira caso de teste ([módulo 07](../07-testes-e-evals/README.md)).
   - **Ver a conversa inteira:** abre todos os turnos da mesma conversa, com a versão que respondeu, o custo e a avaliação de cada um.
2. **Desempenho** (agente e time): execuções, taxa de erro, p50, p95, bloqueios por motivo, o que regras em observação teriam barrado (à parte) e gráficos diários.
3. **Analytics** (menu): a instância inteira, com comparação com o período anterior, falhas por dia, custos ([módulo 10](../10-custo-e-orcamento/README.md)) e a saúde da fila OTLP.
4. **Resultados** (menu): conversas, conversas de canal resolvidas sem atendente, custo por conversa, satisfação e temas do período, por recurso e no total, com CSV.
5. **Operação** (menu): falhas dos últimos 7 dias e sincronizações de conector com erro.
6. **Fila** (owner): jobs em segundo plano por estado, e o botão para repetir um que falhou.
7. **Repetição automática:** em **Controle do run**, `background_retries` de 0 a 2. Ligue só em agente cuja ação pode repetir sem efeito duplicado.

## 4. Como funciona por dentro

### Gravação do run

```mermaid
flowchart LR
    R["Rota do AgentOS<br/>POST /agents/{id}/runs"] --> F["factory → TrackedAgent / TrackedTeam"]
    F --> T["RunTracking.arun<br/>envolve arun e acontinue_run do Agno"]
    T --> A[Agno]
    A --> REC["_record: status, duração, tokens,<br/>bloqueio, stop_reason, pendências"]
    REC --> P[("agent_run + usage_event<br/>numa transação")]
```

- O tracking **envolve** o `arun` do Agno em vez de usar um post-hook, porque o post-hook só roda em run bem-sucedido.
- Grava uma linha por run em `agent_run` e o consumo em `usage_event`, numa transação, numa thread. Falha de banco vira log e não derruba a resposta.
- O continue de uma aprovação atualiza a mesma linha e soma a duração.
- Time grava **um** run, no id do time ([módulo 02](../02-times/README.md)). Etapa de workflow grava o próprio run com `parent_run_id` apontando o run do workflow. Run da suíte leva `eval_run_id` e fica fora de listas e métricas.
- `stop_reason` marca a parada que não é erro: `run_cost_limit` (teto de custo), `review_timeout` (prazo de revisão de etapa) e `approval_timeout` (prazo da aprovação de ferramenta).
- `version_id` guarda a versão que respondeu, para o canário ([módulo 01](../01-agentes/README.md)).

### Avaliação da resposta

`POST /api/v1/runs/{run_id}/feedback` grava em `run_feedback` a nota (`good` ou `bad`), o motivo e o comentário; `DELETE` desfaz. A avaliação também chega pela integração ([módulo 13](../13-integracoes/README.md)) e por reação no canal ([módulo 08](../08-conversas/README.md)).

- **Uma por run e pessoa.** O índice único `(run_id, rated_by)` com `ON CONFLICT DO UPDATE` troca a anterior num comando só, mesmo com chamadas ao mesmo tempo. O evento mais antigo que o gravado não vale.
- **`own`** separa a avaliação de quem teve a conversa da feita pela equipe. Só a primeira conta como satisfação.
- **Quem pode:** a pessoa da conversa ou o owner, e só com permissão de rodar o recurso. Run inexistente, de outra pessoa, de teste ou etapa interna de workflow respondem o mesmo 404. Run pausado ou cancelado responde 409.
- **Comentário:** até 500 caracteres, gravado sem credencial e sem dado pessoal, com os padrões próprios do agente e do piso. Só quem vê a conversa o lê; a nota e o motivo aparecem para todos que veem as execuções.

### Conversa inteira

`GET /api/v1/sessions/{session_id}` junta `agent_run`, o consumo, a versão, a avaliação e o texto que o Agno guardou em `ai.agno_runs`, do turno mais novo ao mais velho.

- **Quem vê:** a mesma regra das execuções. O owner vê todas; os outros, só os próprios turnos. Conversa inexistente e conversa de outra pessoa respondem o mesmo 404. O leitor não vê conversa de ninguém além da própria.
- **Página:** 20 turnos por vez, até 50, com o cursor `before`. Só os textos da página são lidos do Agno, até 20 mil caracteres cada, sem credencial e sem dado pessoal.
- **Totais:** turnos e custo da conversa toda, somados no banco. As etapas entram no turno do workflow; run de teste fica fora.
- **Documentos usados** por turno, com a versão de então ([módulo 04](../04-conhecimento/README.md#versão-do-documento-usado)).
- A leitura entra na trilha de auditoria.

### Fila em segundo plano

`POST /agents/{id}/runs` com `background=true` responde 202 e grava um job em `ai.agno_jobs`, a fila durável do Agno no Postgres. O worker de cada réplica executa o agente pela factory; como ele chama sem `background`, o tracking grava normalmente. Uma tentativa, prazo de 15 minutos, Redis opcional para cancelar entre réplicas.

O poller relança, a cada minuto, os jobs que falharam nas últimas 24 horas enquanto `attempt <= background_retries`. Falha definitiva avisa `job.failed` uma vez. O `requeue_job` do Agno sobe `max_attempts` para `attempt + 1`, por isso a comparação é pelo `attempt`.

### Árvore de execução

`GET /api/v1/runs/{run_id}/trace` lê o trace e os spans que o AgentOS grava (`TRACING_ENABLED`) e monta a árvore com o `TraceDetail` do Agno. Só o dono do run ou o owner a veem. Nome, entrada e saída de cada nó passam pela máscara, e o erro vira um texto genérico.

### Métricas e Analytics

- **Por agente:** `GET /configs/{id}/metrics?period=7d|30d|90d`, com p50 e p95 por `percentile_cont` do Postgres sobre a duração.
- **Global:** `/api/v1/metrics/*` em dias UTC, início inclusivo e fim exclusivo, até 366 dias. Conta só execuções principais (sem as etapas de workflow). `blocked` entra no total, mas fica fora da taxa de erro.

**Detalhamento de custos.** Escolha o período e, se quiser, um recurso no topo do Analytics. No detalhamento, escolha **Origem do custo** e clique em **Filtrar custos**. Entre as opções estão **OpenAI direta**, **Azure OpenAI**, **Endpoint personalizado ou conta separada** e **Origem desconhecida**. O filtro de origem se aplica ao detalhamento e ao seu CSV. **Tipo de consumo** distingue execuções, suítes de teste e embeddings.

**Exportar recorte (CSV)** baixa todas as linhas do detalhamento no período, com o recorte de recurso e os filtros aplicados na tabela. O arquivo inclui `origem_do_custo`, `custo_conhecido_usd`, `eventos` e `eventos_sem_preco`. Se parte dos eventos estiver sem preço, o valor na tabela recebe a indicação **parcial**. Se nenhum preço for conhecido, a tabela mostra **Desconhecido** e o valor fica em branco no CSV. A coluna **Cobertura** mostra quantos eventos têm preço.

Quando uma execução reúne custos de várias origens, o detalhamento separa os valores se puder conferir a soma com o custo total registrado. Os tokens ficam em branco nas linhas em que só existe a contagem da execução inteira. Veja no [manual de custos](../10-custo-e-orcamento/README.md#conciliação) como a origem registrada também é usada na conciliação.

### Resultados

`GET /api/v1/results` e `/results/export` somam o período (dias UTC, até 366), sem nenhum texto de conversa.

| Número | Como é contado |
|---|---|
| Conversas | Sessões distintas com execução no período; o total não repete a sessão que passou por dois recursos |
| Custo por conversa | Consumo do recurso dividido pelas conversas, com o das etapas somado ao workflow. Com chamada sem preço, sai como **parcial** |
| Satisfação | Boas sobre o total de avaliações de **quem perguntou**. A revisão da equipe aparece à parte |
| Sem atendente | Conversas de canal em que ninguém assumiu e o agente não pediu atendente. Não existe fora do canal |
| Temas | Bases de conhecimento usadas nas respostas, com as perguntas que cada uma não respondeu |

- **Número pequeno:** com menos de 10 avaliações ou conversas de canal, a taxa some e fica só a contagem.
- **`channel_activity`** guarda, por conversa e dia, se houve atendente, sem dado pessoal: a conversa apagada pela retenção continua contada.
- **Temas** não usam modelo: são as bases, porque classificar cada conversa custaria por conversa. Instância sem base não tem temas.

### OTLP

```mermaid
flowchart LR
    S[Spans do AgentOS] --> B[BatchSpanProcessor]
    B --> FE["FilteringExporter<br/>sem conteúdo, sessão em HMAC"]
    FE --> Q[("otlp_batch<br/>um lote por trace")]
    Q --> D["Entrega com idempotency-key<br/>SKIP LOCKED"]
    D --> C[Coletor da empresa]
```

- Os mesmos spans do banco vão também para o coletor. O processador é ligado uma vez por processo, porque o `TracerProvider` é global.
- **Filtro:** sem `OTEL_EXPORT_CONTENT`, só atributos operacionais. Sempre tira usuário e sessão (a sessão vira um HMAC), o texto do erro e os links.
- **Fila no banco:** o lote filtrado é gravado em `otlp_batch` antes de enviar. Falhas temporárias (429, 500, 502, 503, 504 e rede) são reavaliadas com espera crescente de 5 segundos a 5 minutos, por até 24 horas. Recusas 401, 403 e 404 mantêm os lotes na fila e podem gerar o evento de alerta `otlp.rejected`. Respostas inválidas encerram o lote. Exclusão de titular e retenção apagam os lotes do trace.
- **Destino:** cada lote leva um HMAC do endpoint, dos cabeçalhos e da política de conteúdo. Lotes de uma configuração anterior ficam **isolados** e não vão para o destino novo, para não mandar dados de uma conta com a credencial de outra.

### Log, request-id e health

- **Log:** uma linha JSON por evento, com `request_id`. Campos de diagnóstico brutos (`error`, `traceback`) são descartados; da exceção sobra só o tipo. Tudo passa pela máscara de dado pessoal.
- **Request-id:** o `X-Request-ID` do cliente só vale se for `[A-Za-z0-9-]{1,64}`; senão a API gera um.
- **`/health`:** versão, revisão, migration, banco, Redis e idade do poller. 503 só com o banco fora; `degraded` com Redis fora ou poller parado há mais de 10 minutos. A rota é pública (no painel, `/api/health`), então o estado lido vale por 5 segundos e só uma leitura roda por vez; quem chega durante ela recebe o último estado. Leitura presa por mais de 30 segundos vira 503 com `db: timeout`.

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Gravação do run | `api/app/agents/tracking.py` |
| Modelo e consultas | `api/app/models/run.py`, `api/app/repositories/run.py` |
| Lista, métricas por config | `api/app/routers/runs.py` |
| Avaliação | `api/app/feedback.py`, `api/app/routers/feedback.py`, `api/app/models/feedback.py`; migration `0086`; `run-feedback.tsx` |
| Conversa inteira | `api/app/routers/sessions.py`, `api/app/repositories/conversation.py`; `web/src/app/sessoes/[id]/` |
| Árvore | `api/app/routers/traces.py`, `api/app/trace_storage.py` |
| Analytics | `api/app/routers/metrics.py`, `api/app/analytics_range.py`, `api/app/repositories/analytics_costs.py` |
| Resultados | `api/app/routers/results.py`, `api/app/repositories/results.py`, `api/app/channels/activity.py`; `web/src/app/resultados/` |
| Operação e saúde do OTLP | `api/app/routers/operations.py` |
| Fila | `api/app/background.py`, `job_queue.py`, `routers/job_queue.py` |
| OTLP | `api/app/telemetry.py`, `otlp_queue.py`; migrations `0063` a `0065` |
| Log e health | `api/app/logging_config.py`, `api/app/main.py`, `routers/health.py` |
| Poller | `api/app/alerts.py` (`poll_once`), `api/app/evals/scheduler.py` (`run_forever`) |
| Painel | `runs-panel.tsx`, `run-trace.tsx`, `metrics-panel.tsx`, `metrics-charts.tsx`, `queue-panel.tsx`, `otlp-queue-panel.tsx`; `web/src/app/{analytics,fila,operacao}/` |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0020](../../adr/0020-fila-duravel.md) | Fila durável do Agno no Postgres, uma tentativa, Redis opcional | Celery ou RQ; fila no Redis; mais tentativas (ferramenta não idempotente) |
| [0037](../../adr/0037-operacao-fila-conciliacao-e-avisos.md) | Fila só para o owner, repetição manual e automática só no agente marcado | `/queue` do AgentOS direto; repetir todo agente |
| [0043](../../adr/0043-traces-por-otlp-e-casos-por-csv.md) | OTLP/HTTP como segundo destino, sem conteúdo por padrão | Trocar o banco pelo OTLP (a árvore depende dele); coletor embutido; gRPC |
| [0054](../../adr/0054-avaliacao-e-resultados.md) | Avaliação por run, uma por pessoa, com origem e comentário mascarado | Nota de 1 a 5; tabela por canal |
| [0011](../../adr/0011-times-versionados.md), [0013](../../adr/0013-guardrails-por-agente.md), [0031](../../adr/0031-controle-de-custo-no-run.md), [0040](../../adr/0040-liberacao-gradual-de-versao.md) | Um run por time; `blocked` fora da taxa de erro; `stop_reason`; `version_id` | — |

A fila do OTLP no banco, o isolamento por destino e o tratamento de recusas estão no [ADR-0043](../../adr/0043-traces-por-otlp-e-casos-por-csv.md).

## 7. Problemas e bugs que resolvemos

### Taxa de erro sempre zero

- **Sintoma:** fora do seed, taxa de erro 0 e p50/p95 vazios.
- **Causa:** o post-hook do Agno só roda em run bem-sucedido, e a duração lia um atributo que não existe.
- **Solução:** o tracking envolve o `arun` e o `acontinue_run`.
- **Onde:** #67, Fase 11.

### O lifespan do AgentOS montado não rodava

- **Sintoma:** `/mcp` respondia 500 e o worker da fila não subia.
- **Causa:** o Starlette não roda o lifespan de um app montado dentro de outro.
- **Solução:** o lifespan do app externo entra no do AgentOS.
- **Onde:** #158, Fase 21.

### `TracerProvider` global travava a suíte

- **Sintoma:** depois de um teste com tracing, os seguintes mandavam spans para um container já derrubado e travavam.
- **Solução:** testes com tracing desligado e a captura real num subprocesso. É o mesmo motivo de o OTLP ser ligado uma vez por processo.
- **Onde:** #78.

### Lista de execuções lia a tabela inteira

- **Sintoma:** a cada 5 segundos, a lista e o consumo do workflow varriam `usage_event`.
- **Solução:** índices novos, criados com `CONCURRENTLY`. Pegadinha: o lock da migração numa transação aberta travava o `CONCURRENTLY`; ele passou a rodar em autocommit.
- **Onde:** Fase 44 e #344.

### Analytics contava etapas e a meia-noite duas vezes

- **Causa:** etapas de workflow entravam como conversas, e o fim do período era inclusivo.
- **Solução:** janela UTC `[início, fim)` e só execuções principais.
- **Onde:** #411.

### A conversa podia mostrar o texto de outra pessoa

- **Causa:** as rotas de run do Agno repassam ao `arun` todo campo do formulário que não conhecem, inclusive `run_id`. Um run que parava antes de o Agno gravar ficava com o id escolhido por quem chamou, e a página da conversa buscava o texto só por esse id.
- **Solução:** `run_id` entra na lista de campos que o Agno descarta, conferida por teste de contrato, e o texto só sai se a sessão e a pessoa do run gravado forem as do turno. O Agno grava como dono quem abriu a sessão: na thread do Slack e na integração com usuário final ele difere da pessoa do turno, e os dois casos são aceitos.
- **Onde:** Fase 67, `api/app/session_id.py` e `api/app/repositories/conversation.py`.

### OTLP vazava o texto do erro e a sessão

- **Causa:** o instrumentador do Agno põe `str(exceção)` no status, e a sessão de canal é o telefone.
- **Solução:** status só com o código e sessão em HMAC.
- **Onde:** #326, Fase 49.

### Spans perdidos com o coletor fora

- **Solução:** fila no Postgres com `idempotency-key`. A deduplicação depende de o coletor honrar a chave.
- **Onde:** #403.

### Lote voltava depois da exclusão do titular

- **Solução:** traces apagados ficam marcados em `otlp_erased_trace`, e a gravação de lote os ignora.
- **Onde:** #404.

### Uma URL de coletor, várias contas

- **Problema:** lotes gravados com a credencial da conta A iriam com a da conta B depois de trocar a configuração.
- **Solução:** destino por HMAC; os lotes antigos ficam isolados.
- **Onde:** #430.

### Falha de workflow aparecia duas vezes na caixa de entrada

- **Causa:** a etapa com erro e o workflow que ela derrubou são dois registros, e a lista mostrava os dois.
- **Solução:** a etapa sai da lista quando o workflow dela também falhou. A que falhou num fluxo que seguiu (`on_error` de pular) continua aparecendo, porque é o único sinal do problema.

## 8. Limitações conhecidas

- **Diagnóstico de erro:** o histórico e a árvore mostram ao owner o tipo da falha e o ID de requisição quando for um UUID. A mensagem permanece genérica para todos os papéis.
- **O poller depende da suíte agendada:** sem `EVAL_SCHEDULER_ENABLED`, não há repetição da fila, aviso de falha ou de pendência, cancelamento de decisão vencida nem retenção, e o `/health` não acusa.
- **OTLP:** o painel mostra lotes isolados; trocar a `JWT_PRIVATE_KEY` isola os pendentes; sem retenção ligada, as tabelas da fila crescem sem limite.
- **Fila:** só o owner vê; mostra os últimos 50 jobs.
- **Resultados de antes da Fase 62:** a conversa de canal que teve atendente conta assim em todos os dias dela, porque o dia da passagem não era guardado.
- **Sem atendente não é o mesmo que resolvido:** o cliente que desistiu também conta. A avaliação dele é o que diz se a resposta serviu.
- **Conversa inteira:** a fala do atendente não é um turno do agente e fica em **Conversas**. Conversa apagada pela retenção ou pelo titular perde o texto e deixa de abrir por aqui.
- **Execuções** por polling de 5 segundos, sem SSE. Workflow não tem aba Desempenho.
- **Duas janelas na aba Desempenho:** os cards usam janela móvel; os gráficos, dias UTC.
- **Métricas por agente** incluem os runs dele como etapa de workflow; o Analytics global, não.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_background_queue.py`, `test_job_queue.py`, `test_evals_operacao.py` | Run em background passa pela fila e é gravado; repetição do agente marcado; falha antiga não acorda no deploy |
| `api/tests/test_traces.py` | Árvore tipada, só para o dono ou owner, máscara nos spans, time com MCP em subprocesso |
| `api/tests/test_metrics_timeseries.py` | Dias UTC, dias vazios, teto do período, comparação, filtro por recurso |
| `api/tests/test_avaliacao.py` | Troca e corrida da avaliação, quem pode avaliar, máscara do comentário, titular e retenção |
| `api/tests/test_conversa_inteira.py`, `web/src/test/conversa-inteira.test.tsx` | Turnos em páginas, quem pode ver, texto mascarado e com teto, totais |
| `api/tests/test_resultados.py`, `test_atividade_de_canal.py`, `web/src/test/resultados.test.tsx` | Contas do período, número pequeno sem taxa, passagem para atendente, CSV sem fórmula |
| `api/tests/test_runs_blocked.py` | `blocked` com motivo e sem o dado |
| `api/tests/test_telemetry.py`, `test_evals_otel_e_csv.py` | Sem conteúdo por padrão, coletor fora não para o agente, reenvio depois de reiniciar, isolamento por conta |
| `api/tests/test_runtime_privacy.py`, `test_retencao.py` | Log e OTLP filtrados; lote de trace apagado não volta |
| `api/tests/test_health.py` | Banco fora, versão, migration e poller |
| `web/src/test/runs-panel.test.tsx`, `avaliacao.test.tsx`, `run-trace.test.tsx`, `analytics.test.tsx`, `operacao.test.tsx` | Painéis de execução, árvore, analytics e operação |
