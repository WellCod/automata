---
tags: [módulo, agentes]
adrs: [0002, 0004, 0006, 0008, 0011, 0019, 0027, 0029, 0031, 0034, 0040, 0041, 0045, 0068]
---

# 01 · Agentes

[← Mapa](../00-mapa.md)

O módulo central do Automata. Times, workflows, guardrails, testes e canais existem em cima de um agente versionado e da factory que o monta a cada conversa. Quem entende esta página entende metade do projeto.

## 1. O que é

Um **agente** é um assistente de IA configurado para uma tarefa: qual modelo usa (Claude, GPT), o que deve fazer (as instruções), que ferramentas pode chamar, que documentos pode consultar e que regras de segurança segue.

No Automata, o agente **não é código**. É uma configuração guardada no banco de dados, editada pelo painel por quem não programa. Cada vez que alguém salva, nasce uma **versão** nova, e nenhuma versão anterior é alterada. Quem decide qual versão atende os clientes é a **publicação**: publicar escolhe a versão, e voltar atrás (**rollback**) é só apontar de novo para uma versão anterior.

Antes de publicar, dá para conversar com o rascunho no **modo teste**. Depois de publicar, dá para liberar a versão nova aos poucos, para uma parte das conversas (**canário**), e comparar as duas antes de promover.

## 2. Que problema resolve

Num time que opera agentes em produção, as dores são sempre as mesmas:

- **Mudança sem volta.** Alguém ajusta uma instrução às 18h, a qualidade cai e ninguém sabe qual era o texto anterior. → Cada salvamento é uma versão imutável, e o rollback é instantâneo.
- **Publicar exige deploy.** Mudar um prompt não pode depender de um desenvolvedor subir código. → A versão publicada vale na próxima mensagem, sem reiniciar nada.
- **Configuração que quebra na conversa.** O prompt pede uma ferramenta que não está ligada; o modelo escolhido não suporta "pensamento estendido". → A API recusa a configuração ao salvar, antes de chegar a um cliente.
- **Troca de modelo arriscada.** Instruções escritas "para o Claude" degradam no GPT sem gerar erro. → As instruções são neutras de provedor, e o linter avisa quando não são.
- **Mudança grande de uma vez.** Uma versão nova vai para 100% dos clientes e, se estiver pior, todo mundo sente. → O canário manda uma fração das conversas para a versão nova e mostra a comparação.
- **Custo e laço sem controle.** Um modelo que insiste numa ferramenta que falha pode queimar o orçamento numa conversa. → Cada versão tem limite de chamadas, teto de custo e modelo reserva.

## 3. Como usar

### Criar e publicar o primeiro agente

1. Na lista de agentes, clique em **Novo agente** e dê nome e descrição. Numa instância vazia, a lista mostra agentes de exemplo (atendimento, suporte, análise financeira) que já vêm prontos para editar.
2. Na aba **Configuração**:
   - escolha o **modelo** (os que não têm chave do provedor configurada aparecem desabilitados);
   - escreva as **instruções** nas seções: persona, situação, tom, objetivo e limites;
   - ligue, se quiser, ferramentas MCP, bases de conhecimento e as capabilities do modelo (pensamento estendido, visão, saída estruturada).
3. Enquanto você edita, o painel mostra o **linter** (avisos sobre o texto) e a **estimativa de custo**.
4. Clique em **Salvar rascunho**. Se algo estiver errado, a mensagem diz o quê: modelo sem a capability pedida, ferramenta que não existe, base apagada.
5. Converse com o rascunho no **modo teste**, ao lado do formulário. Ele mostra as ferramentas chamadas e tem botão de parar.
6. Na aba **Versões**, clique em **Publicar**. A partir da próxima mensagem, as conversas usam a versão nova.

### Voltar atrás

Na aba **Versões**, escolha uma versão publicada antiga e clique em **Voltar para esta**. Se a versão antiga usa uma ferramenta MCP que não existe mais, o painel avisa e não deixa voltar.

### Liberar aos poucos (canário)

1. Na aba **Versões**, em **Canário**, escolha o percentual (até 50%) e a versão: o rascunho atual ou uma publicada.
2. A comparação mostra, para cada lado: conversas, taxa de erro, tempo de resposta (p50 e p95), custo médio e o resultado da última suíte de testes.
3. Quando estiver satisfeito, **Promover** torna o canário a versão vigente. **Desligar** volta tudo para a vigente.

Cada conversa fica numa versão só do começo ao fim: o sorteio é pela sessão, não por mensagem.

### Mostrar uma versão para quem não tem conta

A aba **Versões** cria um **link de teste**: um endereço com validade, limite de mensagens e teto de custo para alguém de fora conversar com o rascunho ou com uma versão publicada e comentar as respostas. O passo a passo está no [módulo 07](../07-testes-e-evals/README.md#link-de-teste-para-quem-não-tem-conta).

### Duplicar, arquivar e levar para outra instância

Os botões ficam no topo da página do agente, do time e do workflow.

- **Duplicar** cria "Nome (cópia)" com o rascunho de agora. Versões, orçamento, canais e integrações não vão junto.
- **Arquivar** tira de circulação: para de responder, sai das listas e deixa de contar no plano. O histórico fica. Se um time, workflow, canal, integração ou aprovação pendente depende dele, o painel recusa e diz qual. **Desarquivar** está na página do config e no fim da lista, em **Arquivados**.
- **Exportar** baixa um arquivo JSON com a versão ativa (sem publicação, o rascunho) e os agentes que ela usa. Ele leva as instruções; não leva segredo, endereço de servidor MCP nem conteúdo de base.
- **Importar**, na lista, mostra antes o que entra, o que já existe aqui e o que falta. Tudo entra como rascunho.

Ao publicar, a **nota da versão** é opcional e aparece na lista de versões e na trilha.

### Controlar custo e falhas (aba Configuração → Controle do run)

| Opção | O que faz |
|---|---|
| Limite de chamadas de ferramenta | Corta o laço de um modelo que insiste numa ferramenta que falha. Agente novo já nasce com 15. |
| Novas tentativas no provedor | Repete só a chamada ao modelo que falhou, nunca a ferramenta que já rodou. |
| Modelos reserva | Até dois, usados quando o principal cai ou responde 429. |
| Saída estruturada | O agente responde um objeto JSON validado contra um schema, em vez de texto. |
| Compressão de resultados | Resume resultados de ferramenta muito longos antes de seguirem no contexto. |
| Teto de custo por run | Encerra a conversa que passa do valor, com uma mensagem no lugar da resposta. |
| Novas tentativas em background | Só para agentes marcados como idempotentes, em execuções na fila. |

## 4. Como funciona por dentro

### Versionamento: dois ponteiros e linhas que nunca mudam

```mermaid
flowchart LR
    C["agent_config<br/>(o agente)"] -- current_version_id --> V3["v3 · publicada"]
    C -- draft_version_id --> V5["v5 · rascunho"]
    V1["v1 · rascunho antigo"]
    V2["v2 · publicada"]
    V4["v4 · rascunho antigo"]
```

- `agent_config` guarda os dados exibidos no editor e os ponteiros. O runtime e o catálogo usam o nome e a descrição gravados na versão. Salvar o rascunho não muda esses valores em produção, e a reversão recupera os da versão selecionada.
- `agent_config_version` guarda cada versão: o `payload` (toda a configuração, em JSONB), o número e o status (`draft` ou `published`).
- **Salvar rascunho** cria uma linha nova e move `draft_version_id` para ela.
- **Duas pessoas no mesmo rascunho:** `PUT /configs/{id}/draft` aceita `base_version_id`, a versão que o editor carregou (`null` se não havia nenhuma). Se o conteúdo mudou depois dela, a API responde 409 e nada é gravado. Publicar, ligar canário e reverter não contam como mudança. Sem o campo, a API salva sem conferir, para não quebrar quem já a usa.
- **Publicar** cria **outra** linha nova, com status `published`, copiando o payload, o nome e a descrição do rascunho; move `current_version_id` para ela e limpa o rascunho.
- **Rollback** só move `current_version_id` para uma versão publicada do mesmo agente.

Por isso os números de versão têm "buracos" aparentes: rascunhos também consomem número, e a primeira versão publicada costuma ser a v2.

O payload tem `schema_version`. Formatos antigos são convertidos na leitura, sem migração de dados: o payload v1, que tinha uma lista de ferramentas que nunca chegava ao agente, vira v2 ao ser lido.

### Validação ao salvar

Dois filtros, nesta ordem:

1. **O schema (pydantic) recusa com 422** o que está fora da faixa: descrição vazia, limite de ferramentas fora de 1–100, mais de dois modelos reserva, teto de custo fora de US$ 0,01–100, ferramenta com confirmação que não está liberada.
2. **O serviço junta todos os problemas numa mensagem só (400)**: capability que o modelo não suporta, servidor MCP ou ferramenta que não existe, base apagada, reserva igual ao modelo principal ou sem as capabilities ligadas, schema de saída caro demais de validar, compactação pedida num time.

O primeiro rascunho de um agente ou time novo recebe os **padrões seguros**: limite de 20 mil caracteres na mensagem, exame do resultado de ferramenta e no máximo 15 chamadas de ferramenta. Versão já publicada não muda.

### Uma conversa, do clique à resposta

```mermaid
sequenceDiagram
    participant P as Painel / sistema
    participant B as BFF (painel)
    participant M as Middlewares da API
    participant OS as AgentOS (Agno)
    participant F as Factory
    participant DB as Postgres
    participant L as Provedor (LLM)
    P->>B: POST /api/agents/{id}/runs
    B->>M: com o token da sessão
    M->>M: gera session_id, limite por chamador, revogação, trilha
    M->>OS: repassa
    OS->>F: build(contexto)
    F->>DB: lê a versão vigente (ou o canário, ou a versão pedida)
    F->>F: monta modelo, instruções, ferramentas, guardrails, limites
    F-->>OS: agente pronto
    OS->>L: chamada ao modelo
    L-->>OS: resposta
    OS->>DB: grava agent_run e usage_event (tokens, custo, versão)
    OS-->>P: resposta
```

A **factory** (`build`) é o coração do módulo:

1. **Qual versão.** Sem versão pedida, a vigente, ou o canário quando a sessão cai nele. Com `factory_input.version_id`, a versão pedida; só quem pode editar configuração pode pedir uma versão específica.
2. **Dona da versão.** A versão precisa pertencer a este agente. Sem isso, um rascunho do agente B rodaria com o custo contado no agente A.
3. **Piso da instância.** Os guardrails mínimos da instância entram aqui. Agente com ferramentas MCP ou bases recebe também as defesas contra injeção de prompt.
4. **Montagem.** Modelo com retry e reservas; instruções na ordem persona, situação, tom, objetivo e limites; ganchos de orçamento, guardrails e privacidade; histórico dos últimos 5 turnos da sessão; limites, compressão e schema de saída.

O agente montado é um `TrackedAgent`, que grava a execução (`agent_run`) e o consumo (`usage_event`) numa transação só, com a versão usada e o modelo que de fato respondeu.

### Publicar sem reiniciar

O AgentOS lê a lista de agentes a cada request, e o Automata mantém essa lista mutável. Três casos:

- **Agente que já existia:** nada a fazer. A factory lê o ponteiro da versão vigente a cada conversa.
- **Agente novo:** a rota de publicação chama `sync()` logo depois do commit e acrescenta a factory à lista.
- **Outras réplicas da API:** um middleware sincroniza a lista a cada 5 segundos nas rotas de agentes, times, MCP e configuração.

- **Agente arquivado:** a mesma sincronização tira a factory da lista. Entre uma e outra, `load_version` recusa o run.

### Arquivar e importar

- Quem cita um config (time, workflow, canal, integração) prende a linha dele com `get_config_to_link`, e arquivar trava a mesma linha para escrita. Um espera o outro: não dá para criar o vínculo e arquivar ao mesmo tempo.
- O arquivo exportado leva slug e nome dos servidores MCP e das bases, e a importação procura pelo **slug**. O que falta sai do rascunho com aviso, assim como ferramenta que não existe ou aguarda revisão. Os casos da suíte não vão no arquivo: saem em CSV na aba Testes.
- Membro ou etapa: um publicado de mesmo nome e tipo é aproveitado; sem nenhum, ou com mais de um, entra um rascunho novo. Publicar o time continua exigindo os membros publicados.
- A prévia faz a importação inteira e desfaz a transação, então mostra o mesmo que a importação faria.
- Versão fixada de membro e aprovadores designados não vão no arquivo: só existem na instância de origem. Se a política era só por pessoa, ela vai como "só o owner aprova", com aviso na importação.
- Depois de trocar os ids, a importação valida o payload de novo: arquivo com dois servidores ou duas bases de mesmo slug é recusado. Dois membros de mesmo nome continuam sendo dois.
- Desarquivar confere a versão vigente como na publicação: com um membro ou etapa ainda arquivado, responde 409 e diz qual.
- Arquivado não liga canário. A aprovação que impede arquivar é a que aparece em **Aprovações**; run de suíte parado numa ferramenta não conta.

### Modelos

A matriz fica no código:

| Modelo | Pensamento estendido | Saída estruturada | Visão |
|---|---|---|---|
| claude-fable-5-2, claude-opus-5-6, claude-sonnet-5-6, claude-haiku-5-5 | sim (sempre pensa) | sim | sim |
| gpt-6.3-astra, gpt-6.2-sol, gpt-6.1-terra, gpt-6-luna | não | sim | sim |
| claude-opus-4-7 | sim (adaptativo) | sim | sim |
| claude-sonnet-4-6 | sim (adaptativo) | sim | sim |
| claude-haiku-4-5 | não | sim | sim |
| gpt-4o (sai em 14/01/2027) | não | sim | sim |
| gpt-4o-mini (sai em 14/01/2027) | não | sim | sim |
| o3 (desligado em 11/12/2026) | não | sim | não |
| o3-mini (desligado em 23/10/2026) | não | sim | não |

- **Claude 5:** pensa sempre. "Pensamento estendido" só decide se o resumo do raciocínio aparece. Cada chamada pede `drop_block`: quando a janela, a compactação ou a memória mudam o histórico, a Anthropic descarta o raciocínio antigo em vez de responder 400. A saída vai até 16 mil tokens, com o raciocínio incluído.
- **GPT-6:** vai pela Responses API com `store=False`, para a conversa não ficar guardada na OpenAI.
- **Modelo com data para sair:** `GET /api/v1/models/shutdowns` devolve a data e o substituto. O painel não oferece o desligado e avisa quem o usa; a versão antiga continua abrindo.
- **Recusa do provedor:** vira uma frase na resposta, em vez de texto vazio.

- **Modelo fora da matriz** (lançamento novo, Azure OpenAI, endpoint compatível) entra pela variável `EXTRA_MODELS`, sem nova versão do Automata.
- **Prazo do provedor:** 120 s e uma nova tentativa do SDK.
- **Modo replay** (`DEMO_REPLAY=true`): o modelo é trocado por respostas gravadas em `api/fixtures/` (as perguntas de `roteiro.json` casam com a resposta e chamam a ferramenta do agente; as outras seguem um ciclo), e retry, reserva e compressão ficam desligados.

### Canário

- A sessão decide a versão: `sha256(config_id:session_id)` módulo 100, abaixo do percentual, cai no canário.
- O `session_id` de uma conversa nova é gerado por um middleware **antes** da factory. Sem isso, a primeira mensagem era sorteada à parte, e a conversa podia trocar de versão no segundo turno.
- Só o agente e o líder do time seguem o canário. Membros de time, etapas de workflow, suíte de testes e modo teste usam sempre a versão vigente ou a pedida.
- Publicar ou fazer rollback desliga o canário.

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Factory e montagem do agente | `api/app/agents/factory.py` |
| Gravação de run e consumo | `api/app/agents/tracking.py` |
| Lista de agentes sem restart | `api/app/agents/registry.py`, `api/app/main.py` |
| Modelos, capabilities e extras | `api/app/agents/models_map.py`, `capabilities.py`, `provider_models.py`, `shutdowns.py`, `extra_models.py` |
| Respostas gravadas (replay) | `api/app/agents/replay.py`, `api/fixtures/` |
| Preço e teto de custo | `api/app/pricing.py`, `api/app/agents/run_cost.py` |
| Saída estruturada | `api/app/agents/output_schema.py` |
| Canário | `api/app/agents/canary.py`, `api/app/routers/canary.py`, `api/app/session_id.py` |
| Versionamento | `api/app/services/config.py`, `api/app/repositories/config.py`, `api/app/models/config.py`, `api/app/schemas/config.py`, `api/app/routers/configs.py` |
| Duplicar, arquivar, exportar e importar | `api/app/routers/config_lifecycle.py`, `api/app/services/config_lifecycle.py`, `config_portability.py` |
| Linter de prompt | `api/app/linter/prompt.py`, `api/app/routers/linter.py` |
| Agentes de exemplo | `api/app/routers/templates.py`, `api/app/seed.py` |
| Painel: lista e editor | `web/src/app/page.tsx`, `web/src/app/agents/[id]/page.tsx` |
| Painel: componentes | `model-selector.tsx`, `lint-panel.tsx`, `run-controls-editor.tsx`, `output-schema-editor.tsx`, `versions-panel.tsx`, `publish-preview.tsx`, `canary-panel.tsx`, `test-panel.tsx`, `config-lifecycle.tsx`, `import-config.tsx`, `archived-configs.tsx` em `web/src/components/` |
| Painel: carga e salvamento do editor | `web/src/lib/use-config-editor.ts` |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0002](../../adr/0002-config-em-banco-proprio.md) | Configuração em tabelas próprias, agente montado pela factory a cada request | Usar o Studio do Agno como armazenamento; CRUD sem versão |
| [0004](../../adr/0004-painel-proprio.md) | Painel próprio | Entregar o Control Plane do Agno |
| [0006](../../adr/0006-instructions-agnosticas-de-provider.md) | Instruções sem termos de provedor; capabilities conferidas ao salvar | Um prompt por provedor; validar só na execução |
| [0008](../../adr/0008-demo-com-respostas-gravadas.md) | Demo com respostas gravadas | Demo com chave real |
| [0027](../../adr/0027-controle-do-run.md) | Seção `run` versionada: limite de ferramentas, retry no modelo, reservas, saída estruturada | Retry do agente inteiro, que repetiria ferramentas |
| [0029](../../adr/0029-chunking-por-base-e-compressao.md) | Compressão do resultado de ferramenta | — |
| [0031](../../adr/0031-controle-de-custo-no-run.md) | Teto por run por gancho de ferramenta | Parar no meio da chamada ao modelo |
| [0034](../../adr/0034-guardrails-da-instancia-e-classificador-na-saida.md) | Piso de guardrails da instância aplicado na factory | — |
| [0040](../../adr/0040-liberacao-gradual-de-versao.md) | Canário por sessão, promoção manual | Sorteio por mensagem; promoção automática por métrica |
| [0041](../../adr/0041-trilha-de-auditoria.md) | Trilha com o antes e o depois de publicar, reverter e mexer no canário | — |
| [0045](../../adr/0045-prontidao-para-o-primeiro-cliente.md) | Padrões seguros só no primeiro rascunho; rascunho testável antes da primeira publicação | — |
| [0055](../../adr/0055-ciclo-de-vida-da-configuracao.md) | Arquivar em vez de apagar; importação que só grava rascunho | Apagar de vez; importar por id |

## 7. Problemas e bugs que resolvemos

### Agente em modelo desligado, sem aviso

- **Sintoma:** agentes em `o3` e `o3-mini` falhavam em toda conversa, e o painel continuava oferecendo os dois.
- **Causa:** a matriz é escrita à mão, e a data de desligamento do provedor não estava em lugar nenhum.
- **Solução:** datas e substitutos no código, aviso no seletor e em **Saúde da instância**, e os modelos atuais na matriz.
- **Onde:** [ADR-0068](../../adr/0068-modelos-atuais-e-desligamento.md).

### Nenhum agente aparecia no AgentOS

- **Sintoma:** os agentes estavam publicados no banco, mas o AgentOS não conhecia nenhum.
- **Causa:** a lista de factories era criada vazia no boot e nunca preenchida.
- **Solução:** carregar as factories a partir dos configs publicados.
- **Onde:** #54, Fase 8.

### Publicar exigia reiniciar a API, e um agente rodava a versão de outro

- **Sintoma:** agente recém-publicado só respondia depois de reiniciar o container, e as métricas mostravam erro zero e tempo de resposta vazio.
- **Causa:**
  - o AgentOS montava a lista de agentes só no boot;
  - o gancho que gravava o run só rodava em sucesso;
  - o modo teste aceitava a versão de qualquer agente.
- **Solução:**
  - `sync()` depois de publicar, mais a sincronização a cada 5 s;
  - o `TrackedAgent` envolve a execução inteira e grava inclusive erro e cancelamento;
  - versão de outro agente passou a dar 400.
- **Onde:** #67, Fase 11.

### As conversas não tinham memória

- **Sintoma:** cada mensagem chegava sozinha ao modelo. "E o meu pedido?" não tinha contexto.
- **Causa:** no Agno, `add_history_to_context` é desligado por padrão, e nunca foi ligado.
- **Solução:** histórico dos últimos 5 turnos da sessão em todo agente e time.
- **Efeito colateral:** mais tokens de entrada por turno, que depois motivou a [compactação](../00-mapa.md) (módulo Conversas).
- **Onde:** #134, Fase 17.

### Retry que repetiria um estorno

- **Sintoma:** o risco apareceu no desenho, antes de virar incidente.
- **Causa:** o `Agent.retries` do Agno repete o run inteiro, inclusive ferramentas que já rodaram. Uma ferramenta MCP de estorno rodaria duas vezes.
- **Solução:** o retry da versão vira `Model.retries`, que repete só a chamada ao modelo. O `Agent.retries` nunca é usado.
- **Onde:** #207, Fase 29, [ADR-0027](../../adr/0027-controle-do-run.md).

### Salvar pelo painel apagaria configurações que ele não mostrava

- **Sintoma:** com a seção `run` nova na API, salvar pelo formulário antigo zeraria os limites.
- **Causa:** o formulário montava o payload só com os campos que exibia.
- **Solução:** o painel repassa as seções que não edita.
- **Risco de voltar:** toda seção nova do payload precisa ser repassada pelo formulário.
- **Onde:** #206.

### Schema de saída que travava a API

- **Sintoma:** um schema de 1,6 KB passava ao salvar e travava a suíte de testes.
- **Causa:** `allOf` em cadeia de `$ref` faz a validação explodir em tamanho.
- **Solução:** orçamento de expansão ao salvar (32 KB, 2 mil nós, 32 níveis) e prazo de 5 s fora do event loop ao validar.
- **Onde:** #228, Fase 33.

### Teto de custo devolvia resposta vazia

- **Sintoma:** a conversa que passava do teto terminava sem texto nenhum.
- **Causa:** depois do `StopAgentRun` levantado num gancho de ferramenta, o Agno encerra o laço e não chama o modelo de novo.
- **Solução:** o tracking põe a mensagem do teto no lugar da resposta, ou a emite no fim do stream.
- **Pegadinha:** o gancho precisa existir nas versões síncrona e assíncrona, porque cada cadeia do Agno descarta a outra.
- **Onde:** #234, Fase 34.

### Canário que trocava de versão no meio da conversa

- **Sintoma:** com o canário em 30%, até 42% das conversas mudavam de versão no segundo turno.
- **Causa:** o Agno monta o agente **antes** de gerar o `session_id` de uma conversa nova, então a primeira mensagem era sorteada sem sessão. Membros de time e etapas de workflow também sorteavam. E dois inícios de canário simultâneos publicavam duas versões.
- **Solução:**
  - o `SessionIdMiddleware` gera a sessão antes da factory;
  - só o agente e o líder seguem o canário;
  - as escritas do canário travam a linha do agente.
- **Onde:** #325, Fase 49.

### Duas versões com o mesmo número

- **Sintoma:** dois editores salvando ao mesmo tempo gravavam o mesmo número de versão.
- **Causa:** o número era `max + 1` sem trava.
- **Solução:** `FOR UPDATE` na linha do agente antes de numerar e índice único `(config_id, version_number)`; a migration 0061 renumera os repetidos que já existiam.
- **Onde:** #345, Fase 53.

### O rascunho não rodava no modo teste antes da primeira publicação

- **Sintoma:** agente recém-criado dava 404 no modo teste.
- **Causa:** a lista do AgentOS só incluía agentes com versão publicada.
- **Solução:** a lista inclui também agentes com rascunho.
- **Onde:** #335, Fase 51.

### Provedor travado segurava a conversa por até meia hora

- **Sintoma:** um provedor que aceitava a conexão e não respondia deixava o run parado por muito tempo.
- **Causa:** os SDKs esperavam 600 s com duas novas tentativas.
- **Solução:** 120 s e uma nova tentativa em todo modelo. Um prazo em volta do run inteiro foi descartado porque cortaria o stream.
- **Onde:** #337, Fase 51.

### Opus 4.7 recusava o pensamento estendido

- **Sintoma:** agente com Opus 4.7 e pensamento estendido ligado falhava com 400.
- **Causa:** o Opus 4.7 só aceita o modo adaptativo e recusa `budget_tokens`.
- **Solução:** adaptativo no Opus 4.7 e no Sonnet 4.6; orçamento de tokens só em modelos extras que ainda o aceitam.
- **Onde:** #383.

### Versão antiga com ferramenta que não existe mais

- **Sintoma:** voltar para uma versão antiga, ou promover um canário, ativava uma versão que usava ferramenta MCP já removida do catálogo.
- **Solução:** rollback, início, aumento e promoção do canário revalidam o catálogo MCP ao vivo e respondem 409 com o motivo.
- **Onde:** #418 a #420.

### Dois editores salvavam por cima um do outro

- **Sintoma:** duas pessoas (ou duas abas) abriam o mesmo rascunho, e quem salvava por último apagava o trabalho da outra sem aviso. A publicação já conferia, o salvamento não.
- **Solução:** `base_version_id` no salvamento e 409 quando o conteúdo mudou. A comparação é pelo conteúdo, e não só pelo id: publicar copia o rascunho para uma versão nova, e isso não apaga a edição de ninguém.
- **No painel:** o editor manda a versão que está na tela, e não a última que a consulta trouxe, que se atualiza por baixo do formulário em edição. No conflito o texto continua na tela, e **Descartar e recarregar** traz o que a outra pessoa salvou.
- **Onde:** `ConfigService.check_draft_base`, `web/src/lib/use-config-editor.ts`.

### Agente em uso podia ser arquivado

- **Sintoma:** salvar um time e arquivar um membro ao mesmo tempo dava certo nos dois, e o time parava de responder.
- **Causa:** a trava da linha estava na leitura dos membros para o MCP, e não na validação do vínculo. O teste conferia só a função que trava, não o salvamento.
- **Solução:** a validação do time prende os membros, e o teste passa pelo salvamento de verdade.
- **Onde:** `ConfigService._team_errors`.

### Nome longo demais dava erro interno

- **Sintoma:** nome de agente, time ou workflow com mais de 255 caracteres respondia 500.
- **Causa:** a coluna tem 255 posições e o schema não limitava. Os outros cadastros já limitavam, com a mensagem em inglês.
- **Solução:** `ResourceName` (`api/app/schemas/names.py`) em todos os cadastros, com 422 e a mensagem em português.

## 8. Limitações conhecidas

- **Matriz de modelos no código.** Modelo novo exige `EXTRA_MODELS` ou uma versão nova do Automata, e o mesmo vale para os preços e as datas de desligamento. GPT-6 por `EXTRA_MODELS` vai pela Chat Completions, que não combina ferramenta com raciocínio.
- **Linter só avisa.** Não roda ao salvar nem ao publicar, e casa por pedaço de palavra: "claude" dentro de um nome próprio também dispara o aviso.
- **Teto de custo aproximado.** Usa o preço do modelo principal e deixa de fora reserva, compressão, classificador e membros de time. Pode passar do teto pelo custo de uma chamada.
- **Canário:**
  - até 50% e promoção manual;
  - não existe em workflow;
  - runs anteriores ao canário não guardam a versão;
  - corpo de requisição que não é formulário, ou acima de 10 MB, fica sem sessão gerada, e a primeira mensagem é sorteada à parte.
- **Estimativa de custo fixa.** A prévia supõe 1.000 tokens de entrada e 300 de saída por chamada.
- **Publicar revalida só o MCP.** Modelo e capabilities são conferidos ao salvar o rascunho, não de novo ao publicar.
- **Conflito de rascunho só para quem informa a base.** Cliente da API que não manda `base_version_id` ainda sobrescreve sem aviso.
- **Arquivar não interrompe** uma conversa em andamento: o run que já começou termina.
- **Arquivar tira os links de teste do ar**, e desarquivar devolve os que ainda valem.
- **Autor da versão.** As rotas gravam `panel` como autor; quem fez de fato fica na trilha de auditoria.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_config_service.py` | Publicar cria versão nova; rollback só move o ponteiro. |
| `api/tests/test_rascunho_e_nomes.py` | Salvar sobre rascunho mudado por outra pessoa dá 409; publicar e reverter não; nome acima de 255 é 422. |
| `api/tests/test_ciclo_de_vida.py` | Cópia sem versões; arquivado fora das listas e do run; recusa com a lista de quem usa; arquivo sem URL de servidor; importação aproveita, avisa ou desfaz tudo. |
| `api/tests/test_padroes_seguros.py` | Agente novo nasce com defesas; número de versão é único. |
| `api/tests/test_factory_runtime.py` | Versão de outro agente recusada; publicar sem restart grava o run; conversa leva os turnos anteriores; rollback bloqueado por ferramenta removida. |
| `api/tests/test_registry.py` | Sincronização da lista, TTL e banco fora do ar. |
| `api/tests/test_thinking.py` | Pensamento adaptativo na matriz e orçamento só no extra. |
| `api/tests/test_prazos_de_provedor.py` | Prazo de 120 s e uma nova tentativa. |
| `api/tests/test_controle_do_run.py`, `test_evals_controle_do_run.py` | Limite de ferramentas, retry só da chamada ao modelo, 429 cai na reserva, credencial errada não troca de modelo, saída como objeto. |
| `api/tests/test_run_cost.py`, `test_evals_controle_de_custo.py` | Teto encerra o run com resposta e motivo gravado. |
| `api/tests/test_canary.py`, `test_evals_canario.py` | Sorteio estável por sessão, teto de 50%, líder segue o canário, modo teste usa a versão pedida. |
| `api/tests/test_contrato_agno.py` | Os internos do Agno que o app usa continuam existindo. |
| `web/src/test/ciclo-de-vida.test.tsx` | Arquivar recusado, cópia, importação com prévia e conflito de rascunho na tela. |
| `web/src/test/versions-panel.test.tsx`, `canary-panel.test.tsx`, `test-panel.test.tsx`, `model-selector.test.tsx` | Publicar, reverter, canário, modo teste e seletor de modelo no painel. |

Para conferir à mão sem chave de LLM, suba a API em modo replay (veja o [`DEMO.md`](../../../DEMO.md)), crie um agente, salve, teste, publique e faça rollback.
