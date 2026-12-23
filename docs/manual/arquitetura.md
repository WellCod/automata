# Arquitetura e funcionamento interno

Como as peças se encaixam e por que cada uma é assim. As decisões estão no [índice de ADRs](../adr/README.md).

## Visão geral

```mermaid
flowchart LR
    subgraph Browser
        UI[Painel Next.js]
    end
    subgraph web["web/ (Next.js, server-side)"]
        BFF["Route Handlers (BFF)<br/>cookie httpOnly → Bearer<br/>CSRF por Origin"]
    end
    subgraph api["api/ (FastAPI + AgentOS)"]
        R["Rotas próprias /api/v1<br/>configs, runs, métricas,<br/>bases, MCP, usuários"]
        OS["AgentOS (Agno)<br/>/agents /teams /workflows<br/>/mcp (server mode)"]
        F["Factories por request<br/>agente · time · workflow"]
        T["RunTracking<br/>agent_run · usage_event"]
        W["Workers<br/>fila de background ·<br/>suítes agendadas ·<br/>conectores e conciliação"]
    end
    PG[("PostgreSQL 17<br/>config versionada, runs,<br/>metering, pgvector")]
    RD[("Redis<br/>rate limit · cancelamento<br/>entre réplicas")]
    LLM["Provedores<br/>Anthropic · OpenAI"]
    MCP["Servidores MCP<br/>externos"]
    EMB["Embeddings<br/>Voyage · OpenAI"]
    HOOK["Avisos<br/>webhook · e-mail"]
    IDP["Provedor de identidade<br/>OIDC (opcional)"]
    IW["Worker de ingestão<br/>fila no banco"]
    OF["Filtro de spans"]
    OQ["Fila OTLP<br/>lotes no PostgreSQL"]
    OC["Coletor OTLP<br/>configurado"]

    UI --> BFF --> R & OS
    R -. "login SSO" .-> IDP
    OS --> F --> T --> PG
    R --> PG
    R --> RD
    F --> LLM & MCP & EMB
    W --> F
    W --> PG
    W --> RD
    W --> HOOK
    IW --> PG & EMB
    OS -. "OTLP habilitado" .-> OF
    OF --> OQ --> OC
```

O painel nunca fala direto com a API: todo acesso passa por Route Handlers server-side, e o token fica num cookie httpOnly. A API tem dois lados. As rotas próprias, em `/api/v1`, gerenciam configuração, execuções, métricas, bases, servidores MCP e usuários. As rotas do AgentOS executam agentes, times e workflows; o Automata não as modifica, só registra nelas o que foi publicado. Dois laços rodam dentro da API, sem serviço à parte: o worker da fila de background, do próprio Agno, e o poller das suítes agendadas, que também sincroniza conectores, lê a conciliação e dispara os avisos. A ingestão roda num worker separado, com fila no banco, ligado por padrão no compose de produção; sem ele (`INGEST_WORKER=false`), roda dentro da API ([ADR-0039](../adr/0039-conectores-e-worker-de-ingestao.md)).

Com a exportação OTLP habilitada, o Automata filtra os spans, grava os lotes no PostgreSQL e entrega ao coletor configurado. Se o envio falhar temporariamente, a fila tenta de novo. [Fluxo de observabilidade](09-execucao-e-observabilidade/README.md#otlp).

## Configuração versionada e factory por request

`agent_config` guarda os ponteiros `current_version_id` e `draft_version_id`. `agent_config_version` guarda o payload em JSONB. Agente, time e workflow usam a mesma tabela, diferenciados por `kind`.

```text
rascunho ──publicar──▶ v3 (publicada, imutável) ◀── current_version_id
                       v2 (publicada)
                       v1 (publicada)            rollback = mover o ponteiro
```

- **Publicar cria uma versão nova.** Nome e descrição ficam gravados na versão, junto à configuração. Editar o rascunho preserva o catálogo da versão ativa, e o rollback restaura os metadados da versão escolhida.
- **O payload tem `schema_version`.** Formatos antigos são convertidos na leitura, por um validator do pydantic, sem migração de dados.
- **O agente não é um objeto em código.** `AgentFactory`, `TeamFactory` e `WorkflowFactory` do Agno reconstroem tudo a cada request a partir da versão vigente: modelo, instruções, tools MCP, buscas nas bases e guardrails como `pre_hooks` e `post_hooks`. Com `version_id` no `factory_input`, a mesma factory roda um rascunho, que é como o modo teste funciona. A versão precisa pertencer ao config, senão um rascunho de B rodaria com o custo contado em A.
- **Publicar não exige restart.** O AgentOS lê listas mutáveis de agentes, times e workflows a cada request. Publicar registra a factory na hora, e outros workers sincronizam por um middleware com TTL de 5 s.
- **Memória da conversa.** O agente leva ao modelo os últimos 5 turnos da sessão, lidos do banco que o `AgentFactory` injeta. Com a compactação ligada na versão, a janela passa a ir até um limite de tokens (16 mil por padrão, contra 150 mil do Agno), e o que sobra vira um resumo feito pelo modelo do próprio agente. O consumo do resumo entra no run ([ADR-0019](../adr/0019-compactacao-de-conversa.md)).
- **Lifespan do AgentOS.** O AgentOS fica montado dentro do app que tem `/login` e `/health`, e o Starlette não roda lifespan de app montado. O app externo entra no lifespan do AgentOS de propósito: sem isso, o servidor MCP respondia 500 e o worker da fila não subia.

## Execução em background

Um run pedido com `background=true` vira uma linha na fila durável do Agno, no Postgres da instância ([ADR-0020](../adr/0020-fila-duravel.md)). Um worker por réplica reivindica a linha e roda o agente pelo mesmo factory dos runs síncronos.

- **Sobrevive a deploy.** Run aceito termina ou falha com motivo. Nunca fica `PENDING` para sempre.
- **Uma tentativa por padrão.** O agente pode ter chamado uma tool com efeito antes de cair, e rodar de novo sozinho repetiria o efeito. Só o agente marcado como idempotente no controle do run volta sozinho para a fila, até 2 vezes; os outros voltam pelo clique na página Fila ([ADR-0037](../adr/0037-operacao-fila-conciliacao-e-avisos.md)).
- **15 minutos por execução** e 429 acima de mil pendentes.
- **Redis opcional.** Com `REDIS_URL`, cancelar e acompanhar o stream funcionam de qualquer réplica.
- **Trabalho aceito não fica preso.** Mensagem de canal que ficou no meio quando a API caiu volta a rodar, e pedido de titular parado há mais de 1 hora é retomado. O provedor de modelo tem 120 s para responder e uma nova tentativa: os SDKs esperavam 600 s com duas, e um provedor travado segurava cada run por até 30 minutos.

## Rastreamento e consumo

Hooks de pós-execução do Agno não rodam em erro nem em cancelamento. Por isso, o mixin `RunTracking` envolve `arun` e `acontinue_run`, nos modos coroutine e stream, e grava em `agent_run` (status, duração, erro, tools pendentes, regra de bloqueio) e em `usage_event` (tokens, custo, período) numa transação só.

- **Status:** `success`, `error`, `cancelled`, `paused` (aguardando confirmação humana) e `blocked` (guardrail).
- **Times:** só o run do time é gravado, com o consumo do líder e o dos membros. O Agno não soma os membros nas métricas do run do time (só nas da sessão), então cada membro anota o próprio consumo num gancho de saída, e o custo de cada um sai pelo preço do próprio modelo.
- **Workflows:** o `TrackedWorkflow` fixa o `run_id` antes de rodar e o publica numa `ContextVar`. Cada etapa grava esse id como `parent_run_id`, inclusive os ramos paralelos, que rodam em tasks que herdam o contexto. O consumo do workflow é a soma das etapas, e o analytics não conta nada duas vezes.

## Workflows

A árvore do payload (`step`, `parallel`, `condition`, `loop`) vira `Step`, `Parallel`, `Condition` e `Loop` do Agno, montados do zero a cada request. Três decisões saíram de comportamentos do Agno ([ADR-0014](../adr/0014-workflows-por-etapas.md)):

- **Uma instância nova por etapa.** Com a mesma instância, ramos paralelos compartilhariam estado e conexão MCP.
- **Etapa com erro levanta `StepFailed`.** No Agno, a etapa seguinte receberia a mensagem de erro como se fosse resposta. Com a exceção, `on_error` e `max_retries` passam a valer. Quando o fluxo para, o `TrackedWorkflow` converte a falha num run com status de erro, em vez do 500 que a rota devolveria.
- **Regras próprias em vez de CEL.** Sem o pacote `cel-python`, o Agno avalia toda expressão como `False` em silêncio. Além disso, expressão é linguagem de programação dentro de um painel para quem não programa. Depois de um paralelo, a regra lê a resposta do último ramo, não a frase-resumo que o Agno põe no lugar.

Limites validados na escrita: 3 níveis de aninhamento, 30 etapas, nomes únicos e o fluxo não termina num paralelo. Agente com tool de confirmação humana não entra em workflow, porque o fluxo não pausa no meio.

## RAG

```mermaid
flowchart LR
    D[PDF · DOCX · MD · CSV<br/>JSON · URL · texto] --> C["Chunking recursivo<br/>2000 caracteres, overlap de 10%"]
    C --> E["Embedder medido<br/>Voyage voyage-3.5 ou<br/>OpenAI text-embedding-3-small"]
    E --> V[("PgVector<br/>tabela kb_‹id› por base<br/>busca híbrida, português")]
    Q[Pergunta do usuário] --> A[Agente]
    A -- "tool buscar_‹slug›" --> V
    V -- "trechos + documento de origem" --> A
```

- **Pgvector no Postgres que já existe.** Cada base tem sua tabela vetorial, com dimensão fixada pelo embedder escolhido na criação, e busca híbrida (vetor + texto) configurada para português. Nada de serviço vetorial à parte ([ADR-0012](../adr/0012-bases-de-conhecimento.md)).
- **Ingestão em background.** O estado de cada documento fica em `knowledge_content`. O primeiro trecho é embedado antes do insert, para que chave inválida ou cota estourada vire mensagem de falha legível; depois do insert, os trechos são contados. Documento preso em "processando" por mais de 30 min vira falha no boot. DOCX, XLSX e PPTX são zip, e o que passa de 200 MB descomprimido é recusado antes de abrir. Com `INGEST_WORKER=true`, a API só grava o trabalho em `ingest_job` e um worker separado (`python -m app.knowledge.worker`, serviço `ingest-worker`, ligado por padrão no compose de produção) processa, então PDF grande e sincronização de cem arquivos não ocupam a CPU que atende os runs.
- **Uma tool por base.** O agente recebe `buscar_<slug>`, e a descrição da base diz quando usar. A tool devolve trechos com documento e fonte, e as instruções mandam citar o documento e tratar o trecho como **dado, não instrução**, uma defesa contra injeção vinda de documento.
- **Corte por base.** Cada base escolhe como o conteúdo vira trecho: o corte recursivo de sempre, um trecho por título de markdown, por parágrafos ou tamanho fixo, com a sobreposição ajustável. Na aba Configuração da base, a prévia mostra como um texto colado seria cortado, sem gravar nada e sem custo, e o reprocessamento reindexa a base com o corte salvo, avisando o que precisa ser reenviado. Arquivo e texto guardam o original para isso ([ADR-0029](../adr/0029-chunking-por-base-e-compressao.md)).
- **Estratégia por base.** O reranker do Agno entra na nossa busca: MMR, para trechos relevantes e diferentes entre si, ou recência, pela data da linha. Com reranker, a busca pede um lote maior de candidatos e reordena contra a pergunta. O HyDE, opcional, busca com uma resposta hipotética escrita por um modelo escolhido na base, com os tokens gravados no consumo do agente que buscou ([ADR-0017](../adr/0017-estrategia-de-recuperacao.md)).
- **Custo de embedding no metering.** `MeteredEmbedder` conta tokens de ingestão e de busca, com um cache curto para não pagar duas vezes pela mesma consulta.
- **Demo sem chave.** No modo replay, um embedder local determinístico indexa e busca por palavra em comum.

![Prévia de corte por títulos com três trechos](../img/corte.png)

## Evals por agente

Os casos viram `Case`s do runner de suíte do próprio Agno (`agno.eval.suite`), que roda um por vez com timeout e checa tools esperadas (`ReliabilityEval`), critério do juiz (`AgentAsJudgeEval`) e um `Scorer` próprio para as regras de texto ([ADR-0015](../adr/0015-evals-por-agente.md)).

- **Mesmo agente de produção.** Cada caso ganha uma instância nova, montada pela mesma factory dos runs reais a partir da versão testada: mesmas tools, bases e guardrails. A execução é em background, e cada resultado é gravado assim que o caso termina.
- **Runs de teste não são conversas.** Uma `ContextVar` marca `agent_run.eval_run_id` e `usage_event.eval_run_id`. Esses runs ficam fora do histórico, das aprovações e das métricas; o custo continua no metering, separado como custo de testes.
- **Juiz com modelo nosso e medido.** Sem modelo explícito, o Agno cairia num modelo da OpenAI. O modelo do juiz é escolhido entre os que têm saída estruturada e embrulhado num medidor que soma os tokens dele no consumo da execução. No modo demo, o juiz aparece como "não avaliado" em vez de fingir aprovação.
- **Gate sem hash.** Cada rascunho salvo já é uma versão nova, então o resultado vale para aquele `version_id` e nenhum outro. Caso não avaliado não conta como aprovado, e rollback segue livre.
- **Agendamento com poller próprio.** Um laço na API reivindica os agendamentos vencidos com `SELECT … FOR UPDATE SKIP LOCKED`, e duas réplicas não duplicam a execução. O scheduler do AgentOS ficou de fora: o token interno dele não cobre as rotas próprias ([ADR-0016](../adr/0016-evals-continuos.md)).
- **Caso com contexto.** Os turnos anteriores do caso rodam no `setup` do `Case`, na mesma sessão, e só a última resposta é checada. É o que permite transformar uma conversa real em caso, com dados pessoais mascarados.
- **Aviso só na mudança.** Depois de cada execução agendada, a API compara com a anterior e chama o webhook só quando a suíte regride, passa a falhar ou volta a passar. O corpo é assinado com HMAC ([ADR-0018](../adr/0018-avisos-de-regressao.md)).

## MCP

- **Cliente de servidores externos.** Só streamable-http. Os headers de autenticação ficam cifrados com Fernet. Há proteção contra SSRF: só https, DNS resolvido e IP privado, loopback e link-local recusados, salvo hosts liberados por variável. A conexão é estrita: servidor fora do ar faz o run falhar com o motivo, em vez de o agente responder sem as tools ([ADR-0010](../adr/0010-servidores-mcp-externos.md)).
- **Confirmação humana.** Tools marcadas viram `requires_confirmation_tools` no Agno. O run pausado guarda as tools pendentes em `agent_run.pending_tools`, aparece em Aprovações e continua pela rota de continue do AgentOS.
- **Servidor MCP.** Em modo OAuth, o `/mcp` valida access tokens RS256 do provedor configurado, com validade de até 5 minutos por padrão e audiência exclusiva da própria URL. A autorização por ferramenta usa os escopos cadastrados no Automata por cliente OAuth. Instalações sem configuração OAuth usam o modo legado com JWT da API ([ADR-0009](../adr/0009-superficie-de-integracao.md)).

## Estrutura do repositório

```
api/
  app/
    agents/       factories, rastreamento, workflows, modelos, memória do usuário, replay
    evals/        runner da suíte (agente, time e workflow), juiz, gate, agendamento, avisos e sugestão de caso
    guardrails/   regras de entrada e saída
    knowledge/    embedders, ingestão e worker, conectores e filtro, reindexação, busca com reranker, HyDE e filtros, tools
    mcp/          cliente MCP, proteção de saída (SSRF)
    routers/      rotas próprias /api/v1
    services/     regras de negócio e validação na escrita
  alembic/        migrações gerenciadas pelo Alembic
  fixtures/       respostas gravadas do modo replay
  tests/          pytest, integração e evals
web/
  src/app/        páginas e Route Handlers (BFF)
  src/components/ editor de workflow, suíte de testes, modo teste, painéis
  src/lib/        client gerado do OpenAPI, SSE, progresso do workflow
  e2e/            Playwright
deploy/           Caddyfile (perfil tls) e imagem do backup diário
scripts/          bootstrap do dev, operação da instância (instance.sh) e deploy da demo
docs/
  adr/            registros de decisão de arquitetura
  legal/          minutas de DPA, sub-operadores, incidentes e uso aceitável
  roadmap.md      fases, auditorias e critérios de aceite
  manual/         um módulo por funcionalidade, mais arquitetura, segurança e testes
  *.md            guia de uso, rotas da integração, atualização, restauração e troca de chaves
DESIGN.md         sistema visual do painel
DEMO.md           demo local sem chave de LLM
```
