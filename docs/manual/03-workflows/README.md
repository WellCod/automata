---
tags: [módulo, workflows]
adrs: [0014, 0022, 0023, 0028, 0038]
---

# 03 · Workflows por etapas

[← Mapa](../00-mapa.md) · depende de [01 · Agentes](../01-agentes/README.md)

## 1. O que é

Um **workflow** é um processo fixo, montado num editor visual, que encadeia agentes e times já publicados. Exemplo do seed da demo: uma triagem lê a mensagem, duas análises (técnica e financeira) rodam ao mesmo tempo, uma consolidação junta as duas e, se o cliente falou de reembolso, uma etapa extra entra.

A diferença para um [time](../02-times/README.md) é que ninguém decide o caminho na hora. Regras simples de texto ("contém", "começa com") escolhem os desvios, e a mesma entrada segue sempre o mesmo caminho. É o que se quer quando o processo é conhecido e precisa ser repetível e auditável.

O workflow é versionado como um agente: rascunho, publicação, rollback e modo teste. No modo teste, cada etapa aparece ao vivo. Uma etapa também pode **parar e esperar uma pessoa**: confirmar antes de rodar, aprovar ou corrigir a saída, ou decidir a cada volta de um laço. Cada decisão fica registrada.

## 2. Que problema resolve

- **Processo que não pode variar.** Num time, o líder decide a quem passar o caso; em atendimento regulado ou financeiro, isso é imprevisível demais. O workflow fixa a ordem.
- **Ação que precisa de aprovação.** Um estorno, um e-mail para o cliente ou uma resposta jurídica precisam de alguém conferindo antes. A revisão humana pausa o fluxo naquele ponto.
- **Custo e rastreio de várias chamadas.** Um processo com cinco agentes gera cinco execuções. O workflow agrupa todas num run só, com o consumo somado e a árvore de quem rodou o quê.
- **Configuração que quebra no meio.** Etapa apontando para um agente que não está publicado, regra sem valor, nome de etapa repetido: tudo é recusado ao salvar.

## 3. Como usar

### Montar o fluxo

1. Em **Workflows**, clique em **Novo workflow** e dê nome e descrição.
2. No editor, acrescente os nós:

   | Nó | O que faz |
   |---|---|
   | **Etapa** | Um agente ou time responde. Pode fixar uma versão ou seguir a vigente. Se falhar, para o fluxo ou segue, com até 3 tentativas. |
   | **Paralelo** | De 2 a 5 ramos recebem a mesma entrada ao mesmo tempo. |
   | **Condição** | Uma regra decide entre "então" e "senão". |
   | **Repetição** | Repete as etapas até a regra de parada ou o limite de voltas (até 10). |
   | **Roteador** | De 2 a 5 caminhos, cada um com uma regra; roda o primeiro que casa, ou o caminho padrão. |

3. Cada regra olha a **resposta da etapa anterior** ou a **mensagem original** do usuário: contém, não contém, começa com, vazia, não vazia, sempre.
4. Cada etapa escolhe o que recebe: a resposta anterior (padrão), a mensagem original ou um **texto montado** com `{entrada}`, `{anterior}` e `{etapa:Nome}` (a saída de uma etapa específica).
5. Em **Histórico da conversa nas etapas**, de 0 a 5, as etapas lembram as últimas trocas da mesma sessão.
6. Salve, teste e publique como num agente.

### Pôr uma pessoa no meio

Numa etapa do nível principal, ligue **Revisão humana**:

- **Antes de rodar:** a pessoa confirma ou recusa.
- **Depois da saída:** a pessoa aprova, recusa ou **edita a saída** (com o diff à vista); o texto corrigido segue para a próxima etapa sem nova chamada ao modelo.
- **Ao recusar:** encerra o fluxo, pula a etapa ou a refaz com o motivo da recusa no contexto.
- **Prazo** opcional, de 1 a 168 horas: vencido, o run é cancelado.

Num laço do nível principal com uma etapa só, a revisão pode ser **por volta**: a cada volta, a pessoa decide se segue ou pede outra, com um comentário.

A pendência aparece em **Aprovações** e no próprio modo teste. Cada pessoa vê as suas; o owner vê todas. O histórico de decisões (quem, quando, motivo, antes e depois) fica no run.

### Usar fora do painel

O workflow publicado entra num **token de integração** ([módulo 13](../13-integracoes/README.md)) e num **canal** de WhatsApp, Slack ou chat do site ([módulo 08](../08-conversas/README.md)). Com revisão humana, quem escreveu no canal recebe um aviso de que a resposta depende de uma conferência, e a resposta sai quando a decisão chegar.

## 4. Como funciona por dentro

### Do payload aos objetos do Agno

O workflow é um config com `kind=workflow`, guardado nas mesmas tabelas do agente. O payload não tem modelo e traz a seção `workflow`, com a árvore de nós e o `history_runs`.

A cada execução, a `WorkflowFactory` monta tudo do zero:

| Nó do payload | Objeto do Agno |
|---|---|
| `step` | `Step` (ou `MappedStep`, quando a entrada é original ou texto montado) |
| `parallel` | `Parallel` |
| `condition` | `Condition` com avaliador próprio |
| `loop` | `Loop` com condição de parada própria |
| `router` | `Router` com seletor próprio |

Cada etapa ganha uma instância **nova** de agente ou time, montada pela mesma factory do [módulo de Agentes](../01-agentes/README.md#uma-conversa-do-clique-à-resposta). Reaproveitar a instância faria ramos paralelos dividirem estado e conexão MCP.

### Regras sem CEL

O Agno avalia condições em CEL, mas sem o pacote `cel-python` toda expressão vira `False` em silêncio. E uma linguagem de expressão é programação dentro de um painel feito para quem não programa. As regras são próprias: `kind`, `source` e `value`, comparados sem diferenciar maiúscula e espaço nas pontas.

### O run do workflow e os das etapas

```mermaid
flowchart TB
    W["Run do workflow<br/>agent_run (sem tokens próprios)"]
    W --> S1["Etapa: triagem<br/>agent_run + usage_event"]
    W --> P["Paralelo"]
    P --> S2["Etapa: técnica"]
    P --> S3["Etapa: financeira"]
    W --> S4["Etapa: consolidação"]
```

- O `TrackedWorkflow` fixa o `run_id` antes de o Agno começar e o publica numa `ContextVar`.
- Cada etapa grava o próprio run com `parent_run_id` apontando para o do workflow. Os ramos paralelos rodam em tasks que herdam o contexto, então também apontam.
- O consumo do workflow é a soma das etapas, calculada na leitura. O analytics não conta nada duas vezes.

### Orçamento do fluxo

O workflow tem orçamento mensal próprio, na aba **Métricas**. Com bloqueio, ele é conferido antes do início e antes de cada etapa, em qualquer posição e na retomada. Estourou no meio, o fluxo para ali e o run fica `blocked`, com a etapa gravada. Detalhes no [módulo 10](../10-custo-e-orcamento/README.md#orçamento-de-workflow).

### Etapa com erro para o fluxo

Dentro de condição, roteador e paralelo vale a mesma regra (`FlowStep`): o Agno engoliria a exceção e o run terminaria como sucesso. Etapa marcada para seguir repassa a resposta anterior, e um desvio em que nada roda (condição falsa sem "senão", roteador sem caminho) também: a resposta é a mesma com e sem stream. Se nenhuma etapa se aplicar à mensagem, a resposta é um aviso fixo.

No Agno, uma etapa que termina com erro **não** interrompe nada: a próxima recebe a mensagem de erro como se fosse resposta. Aqui, o agente da etapa levanta `StepFailed` quando termina em erro ou bloqueio, e aí `on_error` e `max_retries` passam a valer. Quando o fluxo para, o `TrackedWorkflow` transforma a falha num run com status de erro, em vez do 500 que a rota do AgentOS devolveria.

### Revisão humana

```mermaid
sequenceDiagram
    participant W as Workflow
    participant DB as agent_run
    participant A as Aprovações (painel)
    W->>DB: pausa: status=paused, pending_steps
    A->>DB: lista as pendências (as suas; owner vê todas)
    A->>W: continue (confirmar, recusar ou editar)
    W->>DB: review_log += decisão, quem decidiu
    W->>W: retoma
```

- A revisão vira o `HumanReview` do Agno. Quando ele pausa, o tracking grava `status=paused` e um resumo em `pending_steps`: etapa, momento, mensagem, os primeiros 4 mil caracteres da saída e o prazo.
- A decisão passa pela rota `continue` do próprio AgentOS. Antes de retomar, `record_reviews` grava no `review_log` quem decidiu, lido do token, e o "antes" vindo da pendência gravada, nunca do corpo da requisição.
- O prazo é conferido por um laço da API a cada 60 s, que cancela o run vencido e registra `timeout`. O Agno só confere o prazo quando alguém tenta continuar.

- O `agent_run` segue `paused` enquanto o `continue` roda. O vencimento não cancela um run decidido há menos de uma hora: sem isso, uma decisão no último minuto podia ser vencida no meio da retomada.

### Limites conferidos ao salvar

- Nome de etapa único na árvore inteira, porque o Agno indexa saídas por nome.
- No máximo 3 níveis de aninhamento e 30 etapas.
- O fluxo não pode terminar num paralelo, porque a saída seria só a do último ramo.
- Revisão só no nível principal. Laço com revisão precisa ter exatamente uma etapa.
- Toda etapa aponta para um agente ou time com versão publicada. A versão que vai rodar não pode ter ferramenta com confirmação humana.
- Workflow não aceita modelo, controle do run, memória, saída estruturada nem compactação próprios.

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Schema dos nós e regras de estrutura | `api/app/schemas/workflow.py` |
| Validação ao salvar e publicar | `api/app/services/config.py` (`_workflow_errors`, `_workflows_following`) |
| Montagem, regras, roteador, entrada por etapa | `api/app/agents/workflow_factory.py` |
| Run do workflow, `StepFailed`, pendências | `api/app/agents/tracking.py` |
| Registro das decisões e prazo | `api/app/agents/reviews.py`, `api/app/agents/review_timeout.py` |
| Aprovações e histórico de decisões | `api/app/routers/approvals.py`, `api/app/routers/traces.py` |
| Consumo somado das etapas | `api/app/repositories/run.py` (`child_consumption`) |
| Painel: páginas | `web/src/app/workflows/`, `web/src/app/aprovacoes/page.tsx` |
| Painel: editor, modo teste e revisão | `workflow-editor.tsx`, `workflow-test-panel.tsx`, `step-review-actions.tsx`, `review-history.tsx` em `web/src/components/` |
| Painel: árvore e progresso | `web/src/lib/workflow-tree.ts`, `web/src/lib/workflow-progress.ts` |
| Workflow de exemplo | `api/app/seed.py` (`seed_workflow`) |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0014](../../adr/0014-workflows-por-etapas.md) | Workflow versionado sobre agentes e times publicados, regras próprias, montado do zero a cada request, etapa com erro para o fluxo | CEL; roteador por modelo (já é o time no modo rotear); seguir no erro como o Agno |
| [0022](../../adr/0022-suite-de-workflow-e-bloqueio.md) | Suíte de testes para workflow (módulo Testes) | — |
| [0023](../../adr/0023-revisao-humana-no-workflow.md) | Revisão por etapa no payload, pendência resumida no run, decisão pela rota `continue` do AgentOS | Rota própria de aprovação (repetiria a autorização e criaria corrida); revisão dentro de contêineres |
| [0028](../../adr/0028-revisao-humana-completa.md) | Saída editada, revisão por volta de laço e registro das decisões no próprio run | Tabela de auditoria separada; autor vindo do corpo (forjável) |
| [0057](../../adr/0057-workflow-para-fora-e-webhook-de-saida.md) | Workflow em token de integração e em canal | Guardar a espera na memória do processo que pausou |
| [0038](../../adr/0038-workflow-e-suite.md) | Roteador por regras, entrada por etapa, histórico | Roteador por CEL ou pelo modelo |

## 7. Problemas e bugs que resolvemos

### Workflow publicado em outra réplica dava 404

- **Causa:** a sincronização das factories entre réplicas olhava `/agents` e `/teams`, não `/workflows`.
- **Onde:** Fase 60.

### O Agno segue depois de uma etapa com erro

- **Sintoma:** a etapa seguinte recebia o texto do erro como se fosse a resposta, e o fluxo terminava "com sucesso".
- **Causa:** no Agno, `on_error` só age quando há exceção, e uma etapa com erro termina normalmente.
- **Solução:** a etapa levanta `StepFailed`; o `TrackedWorkflow` transforma a falha num run com erro em vez de deixar a rota devolver 500.
- **Onde:** #110, Fase 15, [ADR-0014](../../adr/0014-workflows-por-etapas.md).

### Texto interno do Agno virava a resposta

- **Sintoma:** com condição falsa sem "senão", quem chamava sem stream recebia `Condition X not met - skipped N steps`. Numa etapa com falha, `Step X failed`, e o run ficava como sucesso.
- **Causa:** condição e roteador do Agno devolvem um texto próprio quando nada roda, só sem stream; e condição, roteador e paralelo engolem a exceção da etapa.
- **Solução:** `FlowCondition` e `FlowRouter` repassam a resposta anterior; `FlowStep` cumpre o `on_error` em qualquer nível, com a única exceção que os contêineres repassam. Um teste compara a resposta com e sem stream.
- **Onde:** Fase 60.

### Stream terminava sem resposta

- **Sintoma:** no fluxo em que a única etapa falha e está marcada para seguir, a resposta vinha com o aviso fixo sem stream e vazia com stream.
- **Causa:** o stream só trocava o texto do Agno, e não o conteúdo vazio.
- **Solução:** a mesma condição nos dois caminhos do `TrackedWorkflow`.
- **Onde:** Fase 60.

### Editar a saída cortava o texto

- **Sintoma:** aprovar com edição uma saída longa mandava para a próxima etapa só os primeiros 4.000 caracteres.
- **Causa:** a edição substitui a saída inteira, e a tela só recebia o começo.
- **Solução:** a tela recebe até 20 mil caracteres; acima disso, dá para aprovar ou recusar, não editar.
- **Onde:** Fase 60.

### `{etapa:Nome}` depois de um laço trazia a primeira volta

- **Causa:** a busca parava na primeira saída com o nome, e o laço guarda todas as voltas.
- **Solução:** a busca vem de trás para a frente. Citar uma etapa que ainda não rodou é recusado ao salvar.
- **Onde:** Fase 60.

### Etapas rodando sem usuário

- **Sintoma:** as execuções das etapas ficavam anônimas.
- **Causa:** o Agno usa o `user_id` da instância do workflow, não o do run.
- **Solução:** a factory passa `user_id` do contexto ao montar o workflow.
- **Onde:** #110.

### Regra depois de um paralelo lia o resumo, não a resposta

- **Sintoma:** uma condição depois de um paralelo nunca casava.
- **Causa:** depois de um contêiner, o Agno põe no lugar da resposta uma frase-resumo do tipo "o paralelo terminou".
- **Solução:** a regra lê a resposta da etapa mais funda do último contêiner.
- **Onde:** Fase 15, coberto por um teste próprio.

### Revisão dentro de condição não pausava

- **Sintoma:** com revisão numa etapa dentro de uma condição, o fluxo seguia sem esperar ninguém.
- **Causa:** o Agno não pausa etapa dentro de condição.
- **Solução:** a revisão passou a ser aceita só no nível principal, e a escrita recusa o resto.
- **Onde:** Fase 24, durante os #175 a #178.

### Pausa no modo teste gravada como sucesso

- **Sintoma:** desde a Fase 24, um run do modo teste pausado aparecia como `success`, sem pendência em Aprovações.
- **Causa:** no stream em primeiro plano, o evento `WorkflowPaused` é montado pela rota do AgentOS fora do gerador que o tracking acompanha.
- **Solução:** o tracking trata `StepPaused` e `StepOutputReview` como pausa e lê as pendências do run gravado.
- **Onde:** #214, Fase 30.

### Registro de decisões forjável

- **Sintoma:** o "antes" da edição e o nome da etapa vinham do corpo da requisição; dois `continue` ao mesmo tempo perdiam uma decisão; o `continue` em background ficava sem autor.
- **Solução:** tudo sai da pendência gravada no run, o registro é acrescentado num único UPDATE e é gravado antes de o background começar.
- **Onde:** #231, Fase 33.

### Texto da etapa com substituição dupla

- **Sintoma:** um `{anterior}` digitado pelo usuário virava a saída interna de outra etapa.
- **Causa:** o texto montado era substituído em duas passadas.
- **Solução:** substituição numa passada só.
- **Onde:** #291, Fase 43.

### O prazo da revisão nunca vencia

- **Sintoma:** pendências vencidas ficavam para sempre em Aprovações.
- **Causa:** o Agno só confere `timeout_at` quando alguém chama o `continue`.
- **Solução:** um laço da API cancela os runs vencidos a cada 60 s.
- **Onde:** #296, Fase 44.

### Etapa de workflow caía no canário

- **Sintoma:** cada run de um workflow sorteava de novo a versão das etapas.
- **Solução:** só o agente e o líder do time seguem o canário; o workflow recebe 422 se alguém tentar.
- **Onde:** #325, Fase 49.

### Retomada interrompida deixava o run pausado para sempre

- **Sintoma:** se a conexão de quem aprovou caísse durante o `continue`, o run seguia `paused` e a pendência voltava a Aprovações.
- **Causa:** o tracking gravava o cancelamento sem o id do run, porque o Agno ainda não tinha devolvido resposta.
- **Solução:** o cancelamento usa o id recebido na chamada.
- **Onde:** `api/app/agents/tracking.py`, Fase 63.

## 8. Limitações conhecidas

- **Revisão humana:** só no nível principal; laço com revisão só com uma etapa; nada dentro de paralelo, condição ou roteador.
- **Ferramenta com confirmação humana** não roda em workflow. A trava vale ao salvar e ao publicar o workflow, e também quando um agente, time ou membro que ele usa sem versão fixa publica, volta versão, liga canário ou promove.
- **O prazo só vence com o laço da API ligado** (`EVAL_SCHEDULER_ENABLED=true` e fora do modo replay). Sem ele, só o `continue` aplica o prazo.
- **Saída editada** de uma etapa com saída estruturada segue como texto, sem revalidação.
- **Regras por texto puro:** "não quero reembolso" casa com "contém reembolso", e "reembolsado" depende da grafia.
- **Etapa bloqueada por guardrail** faz o run do workflow ficar `error`, não `blocked`; o run da etapa fica `blocked`.
- **Retomada:** o `continue` usa a versão registrada na execução pausada, inclusive quando outra versão foi publicada depois de a revisão começar.
- **Cancelar um run pausado** pela rota do AgentOS não muda o run: ele só termina com a decisão ou com o prazo. Revisão sem prazo pode esperar para sempre.
- **Roteador no modo teste:** o progresso mostra o roteador e, abaixo dele, a etapa escolhida.
- **Editor:** lista até 100 agentes e 100 times como executores.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_workflow_payload.py` | Estrutura válida e inválida, regra sem valor, workflow sem modelo, referências e confirmação recusadas. |
| `api/tests/test_workflows.py` | Roda de verdade: sequência, paralelo, condição, laço, erro que para e que segue, revisão que pausa, recusa, edição, pausa no stream, revisão por volta. |
| `api/tests/test_workflow_roteador.py` | Roteador por caminho e pelo padrão, entrada original e texto montado. |
| `api/tests/test_evals_workflows.py` | Regras sobre respostas reais, inclusive os limites de negação e flexão; condição depois de paralelo. |
| `api/tests/test_evals_revisao_humana.py`, `test_evals_revisao_completa.py`, `test_reviews_log.py` | Mapeamento para o `HumanReview`, registro vindo do run, decisão por volta. |
| `api/tests/test_approvals_owner.py` | Cada um vê as próprias pendências; revisão vencida sai de Aprovações e cancela o run. |
| `web/src/test/workflow.test.tsx`, `workflow-run.test.tsx`, `workflow-review.test.tsx`, `review-complete.test.tsx` | Editor, progresso do stream, Aprovações, diff e edição. |

Para ver à mão sem chave de LLM, rode o seed da demo (veja o [`DEMO.md`](../../../DEMO.md)) e abra o workflow "Atendimento com triagem" no modo teste.
