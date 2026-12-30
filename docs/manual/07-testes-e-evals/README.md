---
tags: [módulo, evals, testes]
adrs: [0015, 0016, 0018, 0021, 0022, 0027, 0038, 0040, 0043, 0059, 0064]
---

# 07 · Testes e evals

[← Mapa](../00-mapa.md) · vale para [01 · Agentes](../01-agentes/README.md), [02 · Times](../02-times/README.md) e [03 · Workflows](../03-workflows/README.md)

## 1. O que é

Cada agente, time ou workflow pode ter uma **suíte de casos de teste**. Um caso é uma mensagem e o que precisa ser verdade na resposta: "contém o número do protocolo", "chamou a ferramenta de consulta", "foi bloqueado por dado pessoal", "um juiz dá nota 7 ou mais para a cordialidade".

A suíte roda em segundo plano contra o **rascunho** ou a **versão no ar** e mostra o que passou, falhou ou não foi avaliado, com o custo da execução.

Com o **gate** ligado, só dá para publicar o rascunho com a suíte inteira verde. A suíte também pode rodar **agendada** e avisar um canal quando o estado muda, ou ser disparada pelo CI de outro sistema.

Os casos podem ser escritos à mão, nascer de conversas reais (com dados pessoais mascarados) ou vir de uma planilha CSV.

> Este módulo é a suíte **do produto**, que o usuário monta no painel. Os testes do código do Automata (pytest, Vitest, Playwright) aparecem na seção 9 de cada módulo.

## 2. Que problema resolve

- **Mudar o prompt e quebrar outra coisa.** Ajustar a instrução para resolver um caso pode estragar três outros. A suíte mostra a regressão antes de publicar.
- **Publicar no escuro.** Sem gate, qualquer editor publica um rascunho que nunca foi testado.
- **O mundo muda por fora.** A base foi reindexada, o modelo do provedor mudou, um servidor MCP saiu do ar. A suíte agendada pega isso mesmo sem ninguém publicar nada.
- **Testar mexe em sistema de verdade.** Um caso de cancelamento cancelaria um pedido a cada execução. O caso pode fixar a resposta da ferramenta, e aí o servidor não é chamado.
- **Escolher modelo no palpite.** A mesma suíte roda em até 4 modelos e mostra acerto, custo e tempo de cada um.
- **Casos de teste realistas dão trabalho.** Transformar uma conversa real problemática em caso leva um clique.
- **O cliente precisa experimentar antes de ter conta.** Um link de teste abre uma versão para quem está fora, e o comentário dele vira caso.

## 3. Como usar

1. Abra o agente na aba **Testes** (no time e no workflow, a aba se chama **Suíte**).
2. Clique em **Novo caso**: nome, mensagem, turnos anteriores (opcional) e de 1 a 5 checagens.

   | Checagem | Pergunta que responde |
   |---|---|
   | **Texto** | A resposta contém, não contém, começa com, está vazia ou não? Em workflow, pode olhar uma etapa |
   | **Ferramentas** | O agente chamou estas ferramentas (e, se permitido, outras)? |
   | **Juiz** | Um modelo, lendo o critério, aprova ou dá nota acima do mínimo? |
   | **Bloqueio** | O guardrail barrou, e pela regra esperada? (sempre sozinha) |
   | **Schema** | A resposta valida contra o JSON Schema da versão? |
   | **Etapas** | O workflow passou por estas etapas (e só por elas, se exclusivo)? |

   Em **Respostas simuladas**, escolha as ferramentas MCP que este caso não deve chamar de verdade e escreva o que elas devolveriam. No juiz, **roda N vezes** repete o caso e aprova com mais da metade.
3. Em **Rodar**, escolha rascunho ou vigente e, se houver caso com juiz, o modelo do juiz. A tela diz quantas ferramentas reais vão ser executadas e quantas podem alterar dados. Os resultados aparecem caso a caso.
   Em **Comparar modelos**, marque de 2 a 4 modelos: a suíte roda uma vez em cada um, sem mudar o rascunho.
4. **Comparar** mostra, entre duas execuções, o que regrediu, o que foi corrigido e o que é novo.
5. Marque **Exigir suíte verde no rascunho para publicar** para ligar o gate. A tela de publicação mostra a suíte do rascunho e permite **rodar só um teste** que falhou.
6. Em **Agendamento**, escolha um horário (a cada 6 horas, todo dia às 8h…) e, se quiser, um **webhook** de aviso. O segredo do webhook aparece uma vez. Se a suíte chamar de verdade alguma ferramenta que pode alterar dados, o proprietário precisa aceitar a lista antes.
7. Para criar casos de conversas: no histórico de execuções, abra um run e clique em **Virar caso de teste**, ou use **Sugerir das conversas** na aba de testes para receber até 10 sugestões de uma vez. Nada é salvo sem revisão.
8. Para planilha: **Exportar CSV** e **Importar CSV**, com prévia antes de gravar.

### Link de teste para quem não tem conta

1. Na aba **Versões**, clique em **Criar link de teste** (owner e editor).
2. Escolha a versão, o título que o visitante vai ver, a validade (até 30 dias), o limite de mensagens, o teto de custo e, se quiser, uma senha.
3. A tela lista as ferramentas que alteram dados de verdade e pede a confirmação. As que precisam de aprovação ficam fora do link. A versão que só o owner pode publicar também só ele pode pôr num link.
4. Copie o endereço: ele não aparece de novo. A senha vai por outro canal.
5. **Ver conversas** mostra as mensagens, e **Só com comentário** filtra as comentadas. **Virar caso de teste** leva a mensagem à suíte.
6. **Revogar** corta na hora, inclusive a resposta que estava sendo escrita.

O link fica na versão escolhida. Se o rascunho mudar depois, crie outro.

## 4. Como funciona por dentro

```mermaid
flowchart LR
    P["POST /configs/{id}/eval-runs"] --> CR["create_run<br/>trava o config, resolve a versão, copia os casos"]
    CR --> BG["BackgroundTasks: execute"]
    BG --> C["Por caso: instância nova da versão<br/>Case do Agno"]
    C --> A["arun_cases do Agno<br/>sequencial, 120 s por caso"]
    A --> RES[("eval_result")]
    A --> RUN[("agent_run e usage_event<br/>com eval_run_id")]
    SCH["Poller a cada 60 s<br/>SKIP LOCKED"] --> CR
    RES --> N["notify: aviso na mudança de estado"]
```

### Casos fora da versão

Os casos ficam em `eval_case`, ligados ao config e **fora da versão**: o rascunho não consegue afrouxar o próprio teste. Até 50 casos por config, nome único, até 5 checagens, no máximo uma de cada tipo entre ferramentas, juiz, etapas e schema (o `Case` do Agno tem um campo para cada).

As checagens aceitas dependem do tipo: agente e time aceitam texto, ferramentas, juiz, bloqueio e schema; workflow aceita texto, juiz e etapas.

### Uma execução

1. `create_run` trava o config, resolve a versão (alvo pedido, senão rascunho, senão vigente), confere o juiz e recusa se já houver execução ativa (409). Grava o `eval_run` com uma **cópia congelada** dos casos.
2. A rota responde 202 e agenda a execução em `BackgroundTasks`.
3. Para cada caso, o runner monta uma **instância nova** da versão pedida, pela mesma factory do agente, do time ou do workflow. Com turnos anteriores, o caso ganha sessão própria e os turnos rodam antes do turno avaliado.
4. `arun_cases` do Agno roda os casos em sequência, com 120 s por caso. As checagens viram o `ReliabilityEval` (ferramentas), o `AgentAsJudgeEval` (juiz) e scorers próprios (texto, bloqueio).
5. Ao fim de cada caso, um gancho grava o `eval_result` e renova o batimento (`heartbeat_at`).
6. Os runs de teste levam `eval_run_id` e ficam fora das conversas e das métricas, mas o custo entra no consumo.
7. No fim, o consumo do juiz é gravado e a execução vira `completed`, com a contagem de aprovados, reprovados e não avaliados.

### Não avaliado e veredito

Uma checagem que não pôde rodar (juiz no modo demo, versão sem schema) fica **não avaliada**. Não conta como aprovação: o `verdict` só é `passed` com a execução concluída, ao menos um caso e todos aprovados.

### Gate

`agent_config.require_passing_evals`, fora da versão. Publicar com o gate ligado e o rascunho sem execução verde responde 409. A execução precisa ser da suíte como ela está agora: caso criado, editado ou apagado depois dela também barra. Vale também para o canário a partir do rascunho. Rollback não passa pelo gate.

### Ferramenta simulada

`eval_case.tool_responses` guarda `{ferramenta: resposta}`, até 10 por caso, pelo nome que o agente vê (`<slug>_<ferramenta>`).

- A troca acontece em `build_mcp_tools` (`app/mcp/client.py`), no lugar da ida ao servidor. Prefixo, ganchos, exame do resultado, confirmação humana e checagens são os de sempre. Vale também para membro de time e etapa de workflow.
- Quando todas as ferramentas liberadas de um servidor estão simuladas, nem a conexão é aberta: a suíte roda com o servidor fora do ar.
- As respostas só chegam ao montar a instância da suíte (`SuiteOverrides`). A conversa real não tem por onde recebê-las.
- O nome precisa existir no rascunho ou na vigente (422): com o nome errado, a ferramenta de verdade seria chamada. Se a versão mudar e deixar de usar a ferramenta, a tela avisa.
- Ferramenta com confirmação continua parando o caso, simulada ou não, e por isso não conta como real.

`GET /configs/{id}/eval-tools` diz o que é real e o que pode alterar dados. Só conta como "só de leitura" o que o servidor declara em `readOnlyHint`, lido em **Testar conexão**; sem declaração, a ferramenta conta como capaz de alterar. A declaração é do servidor e ninguém a confere.

### Aceite na agenda

- A agenda ligada exige o aceite do owner quando alguma ferramenta real pode alterar dados. O aceite guarda a lista exata; se ela mudar, deixa de valer.
- A conferência se repete em cada horário, porque a lista muda sem ninguém tocar na agenda (caso novo, versão publicada, ferramenta liberada).
- Sem aceite, a suíte não roda: a agenda fica com `blocked_at`, aparece na **Caixa de entrada** e sai um aviso `suite.failing` com o motivo `acceptance_required`, uma vez, para os destinos da instância e o webhook. Os próximos horários seguem sendo tentados, e o aceite basta para ela voltar.
- **Agenda de antes deste recurso** segue a mesma regra: se chama ferramenta que altera dados, para no próximo horário e avisa. Para resolver, aceite a lista, simule as respostas ou, se a ferramenta só lê, teste a conexão para o Automata ler a declaração.
- Execução manual e por token de integração só informam, sem exigir aceite.

### Comparação de modelos

`POST /configs/{id}/eval-model-comparisons` cria uma execução por modelo, ligadas por `eval_run.comparison_id`, e roda uma depois da outra. São `eval_run` comuns, então resultado, custo e orçamento funcionam igual. O filtro `WHOLE_SUITE` as deixa fora do histórico, da trava, do estado da suíte, da regressão e do aviso.

A versão é a mesma; só o modelo é trocado em memória, e o modelo reserva é desligado, para o resultado ser do modelo comparado. Modelo desconhecido, sem chave ou sem algo que a versão usa é recusado antes de rodar.

### Repetição do juiz

`repeat` na checagem de juiz, de 1 a 5. O caso inteiro roda de novo, com instância e sessão novas, porque a resposta também varia. Passa com **mais da metade**; empate não passa. Todas as checagens contam em cada vez. As notas ficam em `attempts`, dentro da checagem, e o custo de todas entra na execução. Ferramenta real é chamada em cada vez.

### Agendamento e aviso

- O poller sobe no lifespan do app externo, com `EVAL_SCHEDULER_ENABLED` e fora do modo demo, e roda a cada 60 s.
- Pega até 10 agendamentos vencidos com `FOR UPDATE SKIP LOCKED`, então duas réplicas não disparam o mesmo horário.
- Intervalo mínimo de 1 h, conferido em 48 horários seguidos.
- Execução sem batimento há 15 min vira `failed`, no boot e a cada rodada.
- Só execução agendada avisa, e só na mudança de estado: `suite.regressed`, `suite.failing` ou `suite.recovered`. Falha seguida de falha não avisa.
- O aviso vai aos destinos da instância (página Alertas) e ao webhook do agendamento, assinado com HMAC em `X-Automata-Signature`, com até 3 tentativas.

O **estado da suíte** que aparece nas listas é `running`, `passing`, `failing` ou `regressed`; este último só quando a última execução agendada perdeu um caso que passava na anterior.

### CI de outro sistema

Um token de integração emitido com a suíte de um config ganha `evals:<id>:read` e `evals:<id>:run`. O CI dispara a execução, consulta até o `verdict` sair de `pending` e decide. O exemplo com `curl` está no `api/README.md`.

### Caso a partir de conversa

A sugestão lê a conversa no Agno, mascara a entrada e o contexto com todos os tipos de dado pessoal (mais os padrões próprios do agente e do piso), pega até 5 turnos anteriores e propõe as checagens: resposta não vazia, as ferramentas que rodaram sem erro e um critério de juiz de rascunho. Nada é gravado até o usuário salvar. Run bloqueado só vira caso depois de alguém marcar o bloqueio como indevido ([módulo 05](../05-guardrails/README.md)); o caso vem sem critério de juiz, porque não houve resposta. Conversa com avaliação ruim ([módulo 09](../09-execucao-e-observabilidade/README.md)) também vem sem critério: a resposta que desagradou não serve de referência, e a sugestão pede que o editor escreva o que a certa precisa ter. A checagem de bloqueio só conta regra que barrou de fato: regra em observação não a satisfaz.

### CSV

Uma linha por caso, separador `;` ou `,` detectado, UTF-8 ou cp1252. A importação é **tudo ou nada**: com `dry_run` devolve o relatório; sem ele, qualquer erro recusa o arquivo inteiro. Repetição do juiz e respostas simuladas têm colunas próprias (`repeticoes` e `simulacoes`, esta em JSON). A exportação põe apóstrofo em célula que começa com `=`, `+`, `-` ou `@`, para o Excel não executar fórmula.

### Link de teste

```mermaid
flowchart LR
    V["Página /teste/ID<br/>segredo depois do #"] -->|cookie só do link| B["BFF /api/share/ID"]
    B -->|X-Share-Visitor| P["API /share/ID<br/>fora do JWT"]
    P --> L[("share_link<br/>trava e desconta")]
    P --> A["Versão fixa montada pela factory<br/>sem memória e sem aprovação"]
    A --> R[("agent_run e usage_event<br/>com share_link_id")]
```

- **Versão fixa.** O link guarda o id da versão, e membros e etapas que seguem a vigente são fixados na criação. Piso de guardrails, bases e orçamentos continuam os atuais.
- **Visitante.** A abertura troca o segredo do endereço por um id e um token gerados no servidor. O run usa `share:<link>:<visitante>` como usuário e uma sessão por visitante.
- **Limites.** A mensagem é descontada com a linha do link travada, antes do run. O custo é o consumo gravado, conferido ao receber a mensagem, antes de cada agente, time ou etapa e entre as chamadas de ferramenta. Num time, líder e membros dividem o saldo ([módulo 10](../10-custo-e-orcamento/README.md#teto-do-link-de-teste)). A vaga de resposta é renovada enquanto a mensagem espera ou roda.
- **Corte.** Durante a resposta, a API relê o link a cada meio segundo. Revogado, cancela o run e não entrega o texto.
- **Fora dos números.** `is_conversation`, em `AgentRun` e `UsageEvent`, tira suíte e link das conversas, da satisfação, dos alertas e dos resultados. Consulta nova sobre conversas usa essa condição, e não `eval_run_id`.

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Criação, juiz, resolução da versão, reteste | `api/app/evals/service.py` |
| Execução, scorers, execução presa | `api/app/evals/runner.py` |
| Medidor de consumo do juiz | `api/app/evals/judge.py` |
| Gate, comparação e estado | `api/app/evals/gate.py`, `compare.py` |
| Agendamento e aviso | `api/app/evals/scheduler.py`, `notify.py`, `webhook.py` |
| Sugestão, workflow, CSV | `api/app/evals/suggest.py`, `workflow_case.py`, `csv_cases.py` |
| Rotas | `api/app/routers/evals.py` (`eval-cases`, `eval-runs`, `eval-settings`, `eval-schedule`, `eval-status`) |
| Modelo, schema e repositório | `api/app/models/eval.py`, `schemas/eval.py`, `repositories/eval.py` |
| Comparação de modelos | `api/app/evals/models.py` |
| Ferramentas reais e nomes simulados | `api/app/evals/real_tools.py`; troca da resposta em `api/app/mcp/client.py` |
| Marca dos runs de teste | `api/app/agents/tracking.py` (`current_eval_run`), `api/app/spend_scope.py` (`current_share_link`) |
| Link de teste: criação, segredo e limites | `api/app/share/links.py`, `budget.py` |
| Link de teste: resposta ao visitante e titular | `api/app/share/chat.py`, `subject.py` |
| Link de teste: rotas | `api/app/routers/share_links.py` (equipe), `share_public.py` (visitante) |
| Migrations | `0019` a `0027`, `0029` (webhook), `0053` (batimento), `0062` (reteste), `0084` (simulação, comparação e aceite), `0090` (link de teste) |
| Painel | `web/src/components/eval-suite-panel.tsx`, `eval-case-form.tsx`, `eval-schedule-section.tsx`, `eval-webhook.tsx`, `eval-csv.tsx`, `eval-model-comparison.tsx`, `suite-tools.tsx`, `publish-preview.tsx`, `runs-panel.tsx`, `share-links.tsx`, `share-chat.tsx`; `web/src/lib/eval-checks.ts` |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0015](../../adr/0015-evals-por-agente.md) | Casos fora da versão, rodados pela suíte do Agno em background; juiz com modelo escolhido e medido; runs de teste fora das conversas; gate opcional | `POST /eval-runs` do AgentOS (uma entrada por chamada, sem versão); casos no payload; runner próprio; gate sempre ligado |
| [0016](../../adr/0016-evals-continuos.md) | Alvo por apelido; token de integração por config; poller próprio com `SKIP LOCKED`; turnos anteriores; sugestão sempre revisada e mascarada | Scheduler do AgentOS; cron do sistema; salvar sugestão sem revisão |
| [0018](../../adr/0018-avisos-de-regressao.md) | Webhook por agendamento, assinado, só na mudança de estado | E-mail; avisar toda falha; outbox com retry longo |
| [0022](../../adr/0022-suite-de-workflow-e-bloqueio.md) | Checagem de bloqueio lida do registro do run; workflow por um adaptador | Bloqueio pelo texto da mensagem; runner próprio para workflow |
| [0038](../../adr/0038-workflow-e-suite.md) | Turnos anteriores em workflow, texto numa etapa, sugestões em lote | Gravar o lote direto |
| [0043](../../adr/0043-traces-por-otlp-e-casos-por-csv.md) | CSV tudo ou nada, com prévia | Gravação parcial; JSON |
| [0059](../../adr/0059-link-de-teste.md) | Link para uma versão fixa, com validade, limites e identidade própria do visitante | Conta provisória; link que segue a vigente |
| [0064](../../adr/0064-suite-sem-efeito-e-varios-modelos.md) | Resposta simulada por caso, aceite da agenda, até 4 modelos e repetição do juiz | Servidor MCP falso geral; gravar e repetir respostas reais |
| [0021](../../adr/0021-orcamento-e-alertas.md), [0027](../../adr/0027-controle-do-run.md), [0040](../../adr/0040-liberacao-gradual-de-versao.md) | Avisos nos destinos da instância; checagem de schema; gate também no canário | — |

## 7. Problemas e bugs que resolvemos

### Link de teste com uma versão que o editor não pode publicar

- **Causa:** publicar, voltar versão e canário recusam ao editor uma versão que dispensa a confirmação de uma ferramenta. Criar o link não conferia essa regra, e a ferramenta rodava sem aprovação a pedido de um visitante.
- **Solução:** a mesma regra (`require_mcp_version_policy`) vale na criação, e a prévia já mostra o motivo.
- **Onde:** Fase 67.

### Link que sobrevivia à conta de quem o criou

- **Causa:** desativar a conta encerrava as sessões, mas o endereço e a senha do link abrem o agente sem conta.
- **Solução:** desativar a conta ou passá-la a leitor revoga os links que ela criou. A criação confere a conta de novo com a linha presa, para o link não nascer logo depois do corte.
- **Onde:** Fase 67.

### Link revogado enquanto a mensagem esperava vaga

- **Sintoma:** com o link revogado, uma mensagem já aceita ainda chamava o modelo e gastava.
- **Causa:** a revogação era conferida ao aceitar a mensagem e depois que o run começava, mas não na saída da fila.
- **Solução:** link e visitante são conferidos de novo antes de montar o agente.
- **Onde:** Fase 67.

### Mais de três respostas do mesmo link ao mesmo tempo

- **Causa:** a vaga de cada resposta vencia 4 minutos depois de a mensagem ser aceita, mesmo ainda na fila. Com o processo cheio, a contagem recomeçava, e respostas demais rodavam sobre o mesmo saldo.
- **Solução:** a vaga é renovada até a resposta terminar. O prazo só vale para o processo que cai.
- **Onde:** Fase 67.

### Orçamento do juiz

Antes de chamar o modelo do juiz, a suíte verifica o limite bloqueante da configuração e o gasto acumulado. Caso falte preço ou orçamento, o juiz não chama o modelo.

### O caso com contexto não fazia diferença

- **Sintoma:** os turnos anteriores do caso não mudavam a resposta.
- **Causa:** o Agno vem com `add_history_to_context=False` e a factory nunca ligava. Era o mesmo bug das conversas reais, que não tinham memória.
- **Solução:** o agente leva os últimos 5 turnos, e o runner da suíte liga o banco do Agno no agente, que não passa pela `AgentFactory`.
- **Onde:** #134, Fase 17.

### Juiz sem modelo ia para a OpenAI, sem medir

- **Causa:** sem modelo, o `AgentAsJudgeEval` usa um da OpenAI, e o Agno não devolve o consumo do juiz.
- **Solução:** o modelo é sempre passado, e `judge.py` embrulha a chamada para gravar o consumo. O mesmo medidor serve ao HyDE das bases.
- **Onde:** #121, Fase 16.

### Bloqueio virava erro

- **Causa:** no Agno, o bloqueio é erro, e o scorer só roda em run completo.
- **Solução:** o veredito vem do registro de bloqueios do run; o scorer reprova quem respondeu. Bloqueio por orçamento não conta, e bloqueio num turno de contexto é limpo antes do turno avaliado.
- **Onde:** #171, Fase 23.

### O `Case` do Agno não aceita workflow

- **Solução:** o adaptador `WorkflowUnderTest`, que roda o workflow e devolve um `RunOutput` com as etapas.
- **Pegadinha:** os turnos anteriores precisam chamar o workflow direto, porque o adaptador é um gerador.
- **Risco:** se o Agno passar a exigir um `Agent` de verdade, a suíte de workflow quebra.
- **Onde:** #172 e #272.

### Schema de saída travava a API

- **Sintoma:** 1,6 KB de `allOf` com `$ref` em cadeia levava mais de 2 min para validar `{}`, dentro do event loop.
- **Solução:** limites de custo na escrita e validação numa thread com prazo de 5 s.
- **Onde:** #228, Fase 33.

### Uma réplica que subia derrubava a suíte da outra

- **Causa:** no boot, toda execução em andamento virava falha.
- **Solução:** batimento; falha só depois de 15 min sem sinal.
- **Onde:** #299, Fase 44.

### A trava aceitava suíte verde de antes de os casos mudarem

- **Sintoma:** com a suíte verde, dava para criar um caso que reprovaria e publicar sem rodar de novo.
- **Causa:** a trava olhava só a versão, e os casos ficam fora dela.
- **Solução:** compara os casos congelados na execução com os atuais.
- **Onde:** Fase 60.

### Queda da API escondia a regressão

- **Sintoma:** depois de uma suíte interrompida, a regressão seguinte não mandava aviso. Uma execução já dada como interrompida também podia voltar a "concluída".
- **Causa:** o aviso comparava com a interrompida, que não é verde, e concluía que o estado não tinha mudado.
- **Solução:** a interrompida fica fora da comparação e não manda aviso; só execução na fila começa, e só execução ativa pode ser encerrada.
- **Onde:** Fase 60.

### Suíte do time instável

- **Causa:** membros e etapas sorteavam o canário a cada run.
- **Solução:** canário só no agente e no líder da conversa; a suíte usa a versão pedida.
- **Onde:** #325, Fase 49.

### CSV travava a API e aceitava fórmula

- **Sintoma:** 100 mil linhas travavam a API; a exportação podia levar fórmula do Excel; campo grande dava 500.
- **Solução:** importação no threadpool, teto antes de ler as linhas, apóstrofo nas fórmulas e erro por linha.
- **Onde:** #326, Fase 49.

### O poller não rodava

- **Causa:** o Starlette não roda o lifespan do AgentOS montado dentro do app.
- **Solução:** o poller sobe no lifespan do app externo.
- **Onde:** #133 e #158.

### Teste de agendamento com data fixa

- **Sintoma:** um teste passou a falhar sozinho em 2026-11-04.
- **Causa:** o `compute_next_run` do Agno nunca devolve horário no passado (no mínimo agora + 1 s), e o teste usava uma data fixa que ficou para trás.
- **Onde:** #234, Fase 34.

## 8. Limitações conhecidas

- **O juiz não é determinístico.** Repetir reduz o acaso, mas multiplica custo e tempo do caso. No modo demo ele não roda, e caso só com juiz fica não avaliado (o que basta para o gate barrar).
- **O gate valida a configuração, não as dependências:** base reindexada, servidor MCP ou membro que segue a vigente só são cobertos pela execução agendada.
- **Uma execução por config por vez**, casos em sequência, 120 s por caso, 60 s por turno de contexto.
- **Execução manual e por token roda dentro da API**, fora da fila durável. Se a API cair, a execução vira falha depois de 15 min, sem retomada.
- **Só ferramenta MCP é simulada.** Busca na base, memória e outras ferramentas internas rodam de verdade.
- **A resposta simulada é fixa:** é a mesma em toda chamada daquele caso, sem depender dos argumentos, e é sempre de sucesso (sem erro simulado).
- **Execução manual ou pelo CI chama ferramenta real sem pedir aceite;** a tela só informa.
- **Comparação de modelos:** agente e time (no time, só o líder troca), sem agendamento e sem workflow. Se a API cair no meio, o que não terminou vira falha, como em qualquer execução.
- **Workflow:** sem sugestão de caso, sem token de integração, sem checagens de ferramentas e de bloqueio; caso que chega a uma revisão humana termina em erro.
- **Aviso:** só de execução agendada, só na mudança de estado, 3 tentativas.
- **O painel agenda só a vigente e no fuso de São Paulo**; a API aceita rascunho e outro fuso.
- **O reteste de um caso** vale só para o rascunho e só aparece na tela de publicação.
- **Retenção:** se `CONVERSATION_RETENTION_DAYS` estiver ligado, os detalhes das execuções encerradas expiram. A limpeza remove entradas, respostas, mensagens de erro e detalhes livres das checagens. Preserva os vereditos, contagens, tempos, tokens e custos. Para retestar depois da expiração, execute a suíte novamente.
- **Os casos não vão no arquivo exportado do agente** nem na cópia; use o CSV.
- **Link de teste:**
  - até 3 respostas ao mesmo tempo por link, e o teto de custo pode passar pelo valor das chamadas em andamento;
  - o endereço vale para quem o tiver, então repassar o link repassa o acesso (a senha e a revogação limitam);
  - uma conversa por navegador, sem recomeçar, e a resposta chega inteira;
  - workflow com revisão humana não tem link, e o comentário de workflow não vira caso;
  - sem `CLIENT_IP_HEADER` no painel não há limite por IP, só por link.
- **Nome de caso:** o formulário diferencia maiúscula de minúscula, a importação CSV não.
- A máscara troca o valor por um rótulo (`[CPF removido]`): caso que dependia do valor exato precisa de ajuste à mão.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_eval_cases.py` | CRUD, checagens inválidas, papéis, isolamento entre configs, limite |
| `api/tests/test_eval_runs.py` | Ponta a ponta com Postgres e modelo fixo: execução, rascunho por padrão, reteste, juiz obrigatório e medido, gate, comparação, `verdict`, contexto, bloqueio, workflow, lote |
| `api/tests/test_eval_schedule.py` | Um disparo por horário, duas réplicas sem duplicar, regressão no estado |
| `api/tests/test_eval_webhook.py`, `test_evals_avisos.py` | Cadastro, assinatura, aviso só na mudança, corpo para Slack, Teams e Discord |
| `api/tests/test_evals_suite.py` | Scorer de texto, montagem do `Case`, gate só com suíte completa e verde (sem banco nem LLM) |
| `api/tests/test_evals_continuos.py` | Cron e fuso, escopo por recurso, `verdict` não aprova não avaliado, sugestão mascarada |
| `api/tests/test_evals_suite_workflow.py`, `test_evals_workflow_e_suite.py` | Checagens por tipo, etapas, turnos e texto numa etapa |
| `api/tests/test_suite_sem_efeito.py` | Servidor MCP falso que conta as chamadas: simulada não chega nele no agente, no membro e na etapa; aceite, bloqueio e aviso da agenda; comparação fora da trava; maioria, empate e custo das repetições |
| `api/tests/test_csv_cases.py`, `test_evals_otel_e_csv.py` | Formato do CSV; ida e volta; planilha com erros não grava nada |
| `api/tests/test_link_de_teste.py` | Papéis, segredo fora do banco, do log e da trilha, versão fixa em agente, time e workflow, isolamento entre visitantes e links, limites com pedidos simultâneos, corte no meio da resposta, fora dos números, comentário que vira caso, titular e retenção |
| `web/src/test/share-links.test.tsx`, `share-chat.test.tsx`, `share-route.test.ts` | Aceite das ferramentas, endereço mostrado uma vez, página do visitante, cookie só do link e nada interno na resposta |
| `web/src/test/eval-suite.test.tsx`, `eval-csv.test.tsx`, `workflow-suite.test.tsx`, `suite-sem-efeito.test.tsx` | Painel da suíte, CSV, suíte de workflow, simulação, aceite e comparação |

O seed da demo cria 4 casos no agente "Atendimento ao Cliente" e 2 no workflow de exemplo.

### Os evals do próprio repositório

Os arquivos `api/tests/test_evals_*.py` são cenários de confiabilidade do código e rodam em todo PR (`pytest -m "not nightly"`). `test_evals_nightly.py` usa LLM de verdade e roda todo dia às 03:00 UTC (`.github/workflows/evals-nightly.yml`).
