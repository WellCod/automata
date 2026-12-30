---
tags: [módulo, custo, orçamento]
adrs: [0021, 0027, 0031, 0037, 0045, 0053, 0059, 0065]
---

# 10 · Custo e orçamento

[← Mapa](../00-mapa.md) · mede o que roda em [01 · Agentes](../01-agentes/README.md), [02 · Times](../02-times/README.md) e [09 · Execução](../09-execucao-e-observabilidade/README.md)

## 1. O que é

Toda chamada a um modelo de IA custa dinheiro. O Automata anota tokens e custo de cada execução. Quando o provedor informa só tokens, o que acontece com Anthropic e OpenAI, o custo sai da **tabela de preços**.

Sobre essa medição há seis controles:

| Controle | Vale para | O que faz |
|---|---|---|
| **Orçamento mensal** | Agente, time ou workflow | Avisa num percentual e, com bloqueio ligado, para de atender ao estourar |
| **Orçamento de quem chama** | Pessoa do painel ou token de integração | O mesmo, somando o gasto em todos os agentes |
| **Limite por pessoa** | Cada usuário final de uma integração, cada remetente de um canal | Barra só quem passou do limite no mês |
| **Teto da instância** | Todos os agentes juntos | Avisa em 80% e 100% e, com bloqueio ligado, para de atender em todos |
| **Teto por run** | Uma execução | Corta um laço caro de ferramentas no meio da conversa |
| **Limites de plano** | A instância | Número máximo de agentes e de usuários |

Os avisos (orçamento, erro e lentidão, base parada, servidor MCP que mudou, custo divergente) saem por webhook ou e-mail. Com chave de administrador da Anthropic ou da OpenAI, o Automata compara todo dia o custo que estimou com o que o provedor cobrou.

## 2. Que problema resolve

- **Conta surpresa no fim do mês.** Um agente com um laço de ferramentas ou um integrador mal comportado gasta em horas o orçamento do mês.
- **"Quanto custa este agente?"** Sem medir, não dá para decidir se vale trocar de modelo.
- **Cliente com plano.** Quem revende o Automata precisa limitar consumo e tamanho da instância por cliente.
- **A estimativa está certa?** A conciliação mostra se a tabela de preços está desatualizada.

## 3. Como usar

1. **Orçamento do agente, time ou workflow:** aba **Desempenho** (**Métricas** no time e no workflow) → **Orçamento do mês**. Valor em dólares por mês, percentual do aviso e bloqueio.
2. **Orçamento de uma pessoa ou de uma integração:** páginas **Usuários** e **Integrações** (owner). Integração nova já nasce com US$ 50 por mês e bloqueio ligado (`DEFAULT_INTEGRATION_BUDGET_USD`).
   Na integração e no canal (páginas **Integrações** e **Canais**) há também o **limite por pessoa no mês**: um valor só, que vale para cada uma.
3. **Teto por run:** **Controle do run** → custo máximo por execução, de US$ 0,01 a US$ 100.
4. **Teto da instância:** página **Saúde da instância** (owner) → **Teto de custo do mês**. Mostra o gasto, a previsão do mês e o bloqueio opcional.
5. **Avisos:** página **Alertas**. Cadastre um webhook (o segredo aparece uma vez) ou e-mail (exige `SMTP_*`) e escolha os eventos. Em **Quando avisar de erro e lentidão**, escolha a taxa de erro, o tempo de resposta, o mínimo de execuções e a janela. Um agente pode ter limite próprio, na aba **Desempenho** dele.
6. **Consumo.** Na aba **Uso** do agente, veja o consumo do recurso. No **Analytics**, abra **Detalhamento de custos**, selecione **Origem do custo** e clique em **Filtrar custos**. **Exportar recorte (CSV)** baixa todas as linhas filtradas, incluindo as que aparecem nas outras páginas da tabela. O CSV mensal continua disponível pela API em `GET /api/v1/usage/export`.
7. **Custo por conversa:** página **Resultados**, por recurso e no total ([módulo 09](../09-execucao-e-observabilidade/README.md#resultados)).
8. **Estimativa:** na prévia de publicação (aba **Versões**), o custo por chamada e a cada mil chamadas.
9. **Preços:** **Saúde da instância** → **Preços em uso** mostra o preço de cada modelo, de onde ele vem e os modelos em uso sem preço.
10. **Membros do time:** abra uma execução do time em **Execuções** para ver o consumo de cada membro.
11. **Reais:** com `BRL_PER_USD`, o painel mostra "US$ x (R$ y)" em parte das telas.

## 4. Como funciona por dentro

### O custo de um run

```mermaid
flowchart LR
    A[Run termina] --> M["RunMetrics.details<br/>tokens por modelo"]
    M --> C["run_cost<br/>informado ou tabela"]
    MB["Membros do time<br/>(módulo 02)"] --> S
    C --> S[Custo do run]
    S --> U[("usage_event<br/>config, usuário, run, modelo, mês")]
    L["Custos laterais<br/>HyDE, classificador, juiz, cross-encoder"] --> U
```

- **Custo informado vence:** se o provedor mandou custo, inclusive 0, vale o informado. Senão, tokens × preço da tabela (`api/app/pricing.py`).
- **Tabela de preços:** lista pública em dólar por milhão de tokens, com `EXTRA_MODELS` e `MODEL_PRICES` (JSON) por cima. Modelo sem preço não ganha valor inventado. Haiku 5.5 e GPT-6 custam mais em prompt longo (acima de 100 mil e 272 mil tokens): o custo é calculado a cada chamada, na faixa dela, e `MODEL_PRICES` vale para qualquer tamanho.
- **Por modelo:** cada entrada do `RunMetrics.details` é precificada pelo próprio modelo, então a reserva, a compressão e o resumo da compactação entram pelo preço certo. O `usage_event` guarda o modelo que respondeu.
- **Custos laterais:** chamadas fora do run do Agno (HyDE, cross-encoder, classificadores, exame de ferramenta, juiz da suíte) gravam um `usage_event` do agente com o mesmo `run_id` (`api/app/side_usage.py`). O cross-encoder custa por busca, não por token, e a transcrição de áudio do WhatsApp, por minuto ([módulo 08](../08-conversas/README.md#áudio-vira-texto)); os tetos do agente, de quem chama, da pessoa e da instância são conferidos antes dela.
- **Embedding** vai para uma tabela própria e fica fora do orçamento ([módulo 04](../04-conhecimento/README.md)).

- **Run interrompido** (cancelado ou com a conexão fechada): o consumo sai das mensagens do run. A chamada que estava em andamento entra por estimativa, de 4 caracteres por token, porque o provedor só informa o uso no fim.
- **Run retomado** depois de uma aprovação: grava só o que gastou depois da pausa, e a espera fica fora da duração.

### Orçamento

- O agente e o líder do time recebem, antes dos guardrails de entrada, o `BudgetGuardrail` (orçamento do config) e o `CallerBudgetGuardrail` (orçamento de quem chama).
- A conta é o gasto do mês (soma de `usage_event`), com cache de 30 segundos por processo. Gasto ≥ limite com bloqueio ligado barra o run com `budget_exceeded`, sem chamar o modelo ([módulo 05](../05-guardrails/README.md)).
- Mudar o limite vale no próximo run, sem publicar: o orçamento fica fora da versão, para o rollback não levá-lo junto.
- O orçamento de quem chama usa o id do usuário ou `integration:<id>`. Renovar a credencial não zera o gasto nem cria outro orçamento.

### Limite por pessoa

- `person_monthly_usd` na integração ou no canal. O `PersonBudgetGuardrail` confere depois dos outros orçamentos, com o mesmo `budget_exceeded`. Os tetos são cumulativos: basta um estourar.
- **Quem é a pessoa:** no canal, o remetente do webhook com assinatura conferida. Na integração, o `factory_input.end_user` que o sistema mandou com a credencial dele. A conversa e o modelo não mudam essa identidade.
- **Sem `end_user`** (e em toda chamada do `/mcp`, que não leva esse campo), o consumo cai num balde único da integração, com o mesmo limite. Omitir o campo não escapa do teto.
- **`usage_event.person_key`** guarda só um hash da integração ou do canal com a pessoa. Ele vai também nos custos laterais e nas etapas, por `ContextVar` (`api/app/spend_scope.py`).
- O gasto é lido no banco em todo run, sem cache, por um índice parcial com o custo incluído. Sem limite cadastrado, nada é lido.
- Quem foi barrado recebe uma frase sem valores, e o registro do bloqueio guarda só `scope: "person"`.
- **Titular e retenção:** a exclusão e a retenção apagam o hash dos meses fechados. O do mês corrente fica, para a exclusão não devolver o limite.

### Orçamento de workflow

- O gasto é a soma de tudo o que rodou dentro do fluxo (`usage_event.workflow_config_id`), com membros e custos laterais. O consumo continua no agente de cada etapa: nada conta em dobro no analytics nem no teto da instância.
- A conferência acontece antes do início e antes de **cada** etapa, também em condição, roteador, laço, paralelo e retomada. Estourou no meio, o fluxo para antes da próxima etapa, mesmo que ela esteja marcada para seguir em erro. O run fica `blocked` com `budget_exceeded` e o nome da etapa em `block_detail`.
- O orçamento do agente da etapa segue valendo junto.

### Consumo por membro

`agent_run.member_usage` guarda, no run do time, chamadas, tokens e custo de cada membro. É a parte que já está dentro do total, então não se soma de novo. A retomada junta as partes do mesmo membro.

### Tabela de preços

`GET /api/v1/models/price-table` lista os modelos da matriz, os do `EXTRA_MODELS` e os que gastaram no mês, com preço, origem (tabela, `EXTRA_MODELS` ou `MODEL_PRICES`) e se estão em uso. O que é cobrado por busca ou por minuto fica de fora: o preço está em `CROSS_ENCODER_PRICES` e `TRANSCRIPTION_PRICES`, e só muda com o código.

### Teto da instância

- Uma linha em `instance_budget`, com valor mensal e bloqueio. A conta é a mesma do orçamento por agente, somada em todos os configs, incluindo suítes e arquivados. Embeddings ficam fora.
- Com bloqueio, o `InstanceBudgetGuardrail` entra em todo agente e líder de time, depois dos outros dois orçamentos, com o mesmo cache de 30 segundos e a mesma exigência de preço. O juiz da suíte também para. Quem conversa recebe uma mensagem genérica; o aviso ao owner diz que o bloqueio vale para todos os agentes.
- **Previsão:** gasto do mês mais a média diária dos últimos 7 dias vezes os dias que faltam, em UTC. Instância com menos de 7 dias de consumo usa os dias que tem, no mínimo 1.
- Os avisos usam os eventos `budget.warning` e `budget.exceeded`, com `scope: "instance"` e `config_id` nulo: o destino que já recebe orçamento não precisa ser refeito. Mudar o valor do teto libera os avisos do mês de novo.

### Teto por run

O `CostCap` é o primeiro gancho de ferramenta. Antes de cada ferramenta, soma os tokens das respostas do modelo até ali (o histórico da conversa não conta: já foi cobrado nos runs dele) e precifica pelo modelo principal. Passou do teto: a ferramenta não roda, o run para com `stop_reason = run_cost_limit` e a resposta vazia ganha uma mensagem fixa.

### Teto do link de teste

O link de teste ([módulo 07](../07-testes-e-evals/README.md#link-de-teste)) tem teto próprio, somado em `usage_event.share_link_id`. O saldo vira o teto da resposta, que num time é **um só para o líder e os membros** (`ResponseCap`): antes de cada ferramenta, e delegar é uma ferramenta do líder, a conta soma todos. Um guardrail confere a soma do banco antes de cada agente, time ou etapa. O mesmo gasto conta no orçamento do agente e no da instância. No **Detalhamento de custos** ele aparece junto do das suítes, e o CSV mensal exclui os dois.

### Teto do chat do site

O canal `web` ([módulo 08](../08-conversas/README.md#chat-do-site)) tem teto mensal obrigatório, somado em `usage_event.channel_id`, com membros, etapas e custos laterais. São três barreiras:

1. **Reserva.** Antes de responder, com a linha do canal travada, a resposta reserva 1/8 do saldo livre, já descontadas as reservas das outras. Juntas, as reservas nunca passam do saldo. A resposta cancelada mantém a dela até o run terminar.
2. **Teto do run.** O reservado vira o teto daquela resposta, conferido antes de cada ferramenta e dividido entre o líder e os membros de um time. Vale o menor entre ele e o do agente.
3. **`ChannelBudgetGuardrail`.** Soma o banco de novo antes de cada agente, time e etapa. No teto, a pessoa recebe uma frase sem valores.

Modelo sem preço cadastrado é barrado, porque entraria como zero. O gasto conta também no orçamento do agente, no da instância e no por pessoa.

### Avisos

O poller roda a cada minuto e checa orçamentos, orçamentos de quem chama, erro e lentidão, bases e servidores MCP, jobs falhos, divergência de custo e pendência esperando uma pessoa ([aprovações](../06-ferramentas-mcp-e-aprovacoes/README.md#prazo-e-aviso) e [conversas](../08-conversas/README.md)). Cada aviso sai **uma vez por janela** (mês no orçamento, hora no pico), travado em `alert_sent`. Sem destino que assine o evento, nada é calculado.

**Erro e lentidão** (`errors.spike` e `latency.high`). Os padrões são 50% de erro em pelo menos 5 execuções nos últimos 15 minutos, com a lentidão desligada. O owner muda em `alert_threshold`: uma linha da instância e uma por exceção, que substitui **todos** os valores. A lentidão usa o p95 só das respostas: erro que volta rápido esconderia o problema. O aviso sai uma vez por hora, ou uma vez por janela quando ela passa de uma hora. Não há aviso de volta ao normal, como já era no pico de erro.

**Problema que dura dias** (`api/app/problem_alerts.py`). Base parada, sincronização falhando e contrato MCP que mudou ficam em `alert_episode`, com a lista do que já foi avisado. Só item novo gera aviso, e o que se resolveu sai da lista e pode avisar de novo.

| Evento | Sinal |
|---|---|
| `knowledge.stale` | Conteúdo além do prazo escolhido na base, no máximo um aviso por dia ([módulo 04](../04-conhecimento/README.md)) |
| `knowledge.sync_failing` | Conector ou página agendada com duas falhas seguidas |
| `mcp.changed` | Ferramenta **aprovada** que mudou de contrato ou sumiu da lista ([módulo 06](../06-ferramentas-mcp-e-aprovacoes/README.md)) |
| `audit_export.failing`, `audit_export.recovered` | Envio da trilha parado (5 falhas seguidas) e de volta, uma vez cada ([módulo 11](../11-acesso-e-seguranca/README.md#envio-contínuo-da-trilha)) |

### Origem e cobertura do custo

A migração `0073` adicionou `usage_event.billing_costs` para registrar os valores por origem e `embedding_usage.billing_source` para identificar a origem dos embeddings. Os registros anteriores à migração continuam disponíveis. O histórico sem atribuição aparece como **Origem desconhecida**. O detalhamento agrupa endpoints personalizados e contas separadas na mesma opção porque esses registros compartilham a classificação de origem externa.

Quando um evento contém várias origens, o detalhamento distribui o custo se a soma dos valores por origem coincidir com o total registrado. Se a soma divergir, preserva o total em **Origem desconhecida**. Nas linhas em que os tokens só estão disponíveis para o evento inteiro, a tabela mostra um traço e o CSV deixa a célula em branco.

A tabela indica **parcial** quando exibe a soma dos preços conhecidos e há eventos sem preço. Quando todos os preços da linha são desconhecidos, mostra **Desconhecido**. No CSV do recorte, `custo_conhecido_usd` fica em branco nesse caso. As colunas `eventos` e `eventos_sem_preco` permitem conferir a cobertura, e `origem_do_custo` identifica a classificação de cada linha.

### Conciliação

Com `ANTHROPIC_ADMIN_KEY` ou `OPENAI_ADMIN_KEY`, o poller consulta o custo informado pelo provedor no máximo uma vez por hora e grava os valores em `provider_cost`. A estimativa é agrupada por dia UTC e pela origem registrada na chamada. Assim, o mesmo modelo pode ter custos separados para OpenAI direta, Azure OpenAI e endpoints personalizados. A conciliação com fatura usa as contas diretas configuradas da OpenAI e da Anthropic.

Se o dia tem consumo de origem desconhecida ou a origem comparada tem eventos sem preço, a diferença fica em branco e o aviso não é gerado. Em dia fechado com pelo menos US$ 1 cobrado, atingir o limite de divergência, de 20% por padrão, gera `cost.divergence`.

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Preço e custo do run | `api/app/pricing.py` |
| Gravação do consumo | `api/app/agents/tracking.py`, `agents/member_usage.py`, `repositories/usage.py` |
| Custos laterais | `api/app/side_usage.py` |
| Orçamento do config | `api/app/budget.py`, `routers/budget.py` |
| Orçamento de quem chama | `api/app/caller_budget.py`, `routers/caller_budgets.py` |
| Teto da instância e previsão | `api/app/instance_budget.py`, `routers/instance.py` |
| Limite por pessoa | `api/app/person_budget.py`, `api/app/spend_scope.py` |
| Orçamento de workflow | `api/app/workflow_budget.py`, `agents/workflow_factory.py` (`FlowStep`), `agents/tracking.py` |
| Teto por run | `api/app/agents/run_cost.py` |
| Avisos | `api/app/alerts.py`, `problem_alerts.py`, `mailer.py`, `routers/alerts.py`, `routers/alert_thresholds.py` |
| Tabela de preços | `api/app/routers/models.py`, `pricing.py` |
| Conciliação | `api/app/reconciliation.py`, `models/provider_cost.py` |
| Consumo mensal e CSV mensal | `api/app/routers/usage.py` |
| Detalhamento de custos e CSV do recorte | `api/app/routers/metrics.py`, `api/app/repositories/analytics_costs.py` |
| Limites de plano | `services/config.py`, `services/user.py` (`PLAN_MAX_*`) |
| Migrations | `0002` (consumo), `0030` (orçamento), `0031`/`0048` (avisos), `0040` (`stop_reason`), `0041` (quem chama), `0047` (conciliação), `0052` (índices), `0073` (origem registrada), `0082` (teto da instância), `0088` (limite por pessoa, workflow, membros e limites de aviso) |
| Painel | `budget-section.tsx`, `caller-budget.tsx`, `cost-panel.tsx`, `reconciliation-panel.tsx`, `publish-preview.tsx`, `person-limit.tsx`, `price-table.tsx`, `alert-limits.tsx`, `web/src/app/alertas/`, `web/src/lib/instance.ts` (reais) |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0021](../../adr/0021-orcamento-e-alertas.md) | Custo pela tabela; orçamento mensal fora da versão; destinos de aviso da instância | API de uso do provedor (atraso de horas); orçamento na versão; webhook por agente |
| [0027](../../adr/0027-controle-do-run.md) | Custo somado por modelo, com o modelo que respondeu | — |
| [0031](../../adr/0031-controle-de-custo-no-run.md) | Teto por gancho de ferramenta; orçamento de quem chama em tabela própria | Cancelar no meio da chamada ao modelo (descartaria a resposta); orçamento por par usuário × agente |
| [0037](../../adr/0037-operacao-fila-conciliacao-e-avisos.md) | Conciliação diária para conferir, sem corrigir o estimado; aviso por e-mail | Atribuir o custo informado aos agentes (o relatório é da organização inteira) |
| [0045](../../adr/0045-prontidao-para-o-primeiro-cliente.md) | Orçamento padrão em integração nova | Só avisar (o aviso chega depois do gasto) |
| [0053](../../adr/0053-saude-e-teto-da-instancia.md) | Teto da instância com a mesma regra do orçamento por agente | — |
| [0065](../../adr/0065-orcamento-por-usuario-final-e-alertas.md) | Um limite só por pessoa; orçamento de workflow conferido a cada etapa; limites de aviso escolhidos | Orçamento cadastrado por pessoa; alerta por desvio estatístico |

## 7. Problemas e bugs que resolvemos

### Aviso de orçamento perdido no mês

- **Causa:** o aviso era marcado como mandado antes do envio. Se o destino estivesse fora do ar naquele minuto, ele não saía mais até o mês virar.
- **Solução:** a marca do mês só entra quando algum destino recebe. Sem entrega, tenta de novo na hora seguinte.
- **Onde:** Fase 60.

### O time gastava o saldo mais de uma vez

- **Sintoma:** no chat do site e no link de teste, uma resposta de time podia custar várias vezes o que foi reservado para ela.
- **Causa:** o teto da resposta era passado inteiro ao líder e a cada membro, e cada um só somava as próprias mensagens. A soma do banco não ajudava: o gasto só é gravado no fim do run.
- **Solução:** uma conta só (`ResponseCap`), com os runs do líder e dos membros.
- **Onde:** Fase 67.

### Modelo auxiliar sem preço escapava do bloqueio

- **Causa:** a exigência de preço do orçamento que bloqueia olhava só o modelo principal e os reservas. O resumo da conversa, o de ferramenta e os classificadores gastavam sem contar.
- **Solução:** `budget_model_ids` devolve todos os modelos que a versão pode chamar. Uma versão com auxiliar sem preço e orçamento bloqueante passa a ser barrada até o preço entrar em `MODEL_PRICES`.
- **Onde:** Fase 67.

### Resposta cancelada soltava a reserva antes da hora

- **Causa:** a reserva contava só mensagens em `processing`. A cancelada muda de status na hora, mas a chamada ao modelo continua e é cobrada.
- **Solução:** `cancel_requested` também conta, por até 6 minutos, para o processo que caiu não prender o saldo.
- **Onde:** Fase 67.

### Modelo sem preço

O painel sinaliza os modelos sem preço na versão ativa, incluindo os membros de um time, os modelos reserva e os auxiliares: resumo da conversa, resumo de ferramenta e classificadores. Com teto bloqueante, todos os modelos da composição escolhida para o run precisam de preço. Sem teto bloqueante, o custo exibido pode ser parcial.

### Custo vazio com provedor real

- **Sintoma:** custo, orçamento e analytics vazios com chave real; só a demo mostrava números.
- **Causa:** o Agno só preenche o custo quando o provedor informa, e Anthropic e OpenAI devolvem só tokens.
- **Solução:** tabela de preços.
- **Onde:** #165, Fase 22.

### O run do time contava só o líder

Ver [módulo 02](../02-times/README.md#o-run-do-time-contava-só-o-líder) (#437).

### Teto devolvia resposta vazia

- **Causa:** depois de parar num gancho de ferramenta, o Agno não chama o modelo de novo.
- **Solução:** o tracking põe a mensagem do teto.
- **Onde:** #234, Fase 34.

### Consumo em dobro na retomada e perdido no cancelamento

- **Sintoma:** aprovar uma ferramenta gravava de novo os tokens gastos antes da pausa. Fechar a conexão antes do fim não gravava nada, então o orçamento podia ser contornado.
- **Causa:** o Agno segue somando as métricas na retomada, e no cancelamento a saída com as métricas nunca chega ao tracking.
- **Solução:** a retomada grava a diferença; o run interrompido é contado pelas mensagens guardadas no `RunContext` (`app/agents/run_usage.py`).
- **Onde:** Fase 60.

### Retomada interrompida saía de graça e sem teto

- **Sintoma:** aprovar uma ferramenta e fechar a conexão gravava consumo zero, o teto por run não parava mais o agente, e retomar pelo id um agente que terminou em erro gravava de novo o que já tinha sido gravado.
- **Causa:** na retomada o Agno não chama o pre hook nem põe as mensagens no `RunContext` do agente, de onde saíam o consumo do run interrompido e o gasto do teto.
- **Solução:** `TrackedAgent.aget_tools` guarda a saída retomada, em que o Agno segue somando as métricas; no time, `TrackedTeam.acontinue_run` guarda o contexto do líder.
- **Onde:** Fase 60.

### O teto por run somava a conversa inteira

- **Sintoma:** em conversa longa, o agente parava cedo com a mensagem do teto.
- **Causa:** as mensagens do histórico trazem as métricas dos runs antigos.
- **Solução:** mensagem com `from_history` fica fora da conta.
- **Onde:** Fase 60.

### Relatórios em unidades diferentes

- **Pegadinha:** a Anthropic devolve centavos como texto; a OpenAI, dólares. Os dois só têm dia como menor intervalo.
- **Onde:** #266, Fase 40.

### Exclusão do titular liberava o orçamento

- **Sintoma:** quem estourou com bloqueio pedia a própria exclusão e voltava a gastar.
- **Causa:** a exclusão apagava o orçamento e trocava o id no consumo por um pseudônimo.
- **Solução:** o orçamento fica com o pseudônimo, e a soma considera os dois.
- **Onde:** #289, Fase 43.

### Poller e conciliação varriam a tabela

- **Causa:** `date(created_at)` no filtro não usava índice e rodava a cada minuto em cada réplica.
- **Solução:** filtro por intervalo, índices com `INCLUDE (cost)` e saída antecipada sem destino.
- **Onde:** #297 e #298, Fase 44.

### Divergência falsa por modelo sem preço

- **Causa:** evento sem preço contava como 0 no estimado.
- **Solução:** dia com evento sem preço não tem diferença nem aviso.
- **Onde:** #411.

### E-mail com STARTTLS sem conferir o certificado

- **Causa:** o `smtplib` não confere o certificado por padrão, e a senha do SMTP iria a quem estivesse no meio.
- **Solução:** contexto TLS padrão.
- **Onde:** #286, Fase 43.

### "Execuções" contava eventos de consumo

- **Sintoma:** o painel de custo do agente mostrava mais execuções do que as que aconteceram.
- **Causa:** classificador, HyDE e cross-encoder gravam um `usage_event` cada um, com o mesmo `run_id`, e a contagem era de eventos.
- **Solução:** o rollup conta `run_id` distintos, como o CSV mensal já fazia. O juiz da suíte entra nos tokens e no custo, mas não é uma execução do agente.

## 8. Limitações conhecidas

- **Estimativa do teto por run:** usa o preço do modelo principal. A estimativa é checada antes de chamadas de ferramentas e fica sem preço para modelos fora da tabela. Reserva, compressão, classificador e HyDE ficam fora dessa estimativa. O teto por run da versão vale para cada agente do time; só o saldo do link de teste e do chat do site é dividido entre eles. A checagem de preço do orçamento mensal vale também quando o run não chama ferramentas.
- **Run interrompido depois de uma retomada:** no agente, a chamada em andamento só entra na estimativa depois de entregar mais texto do que as chamadas terminadas informaram. No time, o membro que retomava e foi interrompido fica de fora.
- **Time que terminou em erro e é retomado só pelo id:** o que o líder gastou antes do erro é gravado de novo.
- **Orçamento checado antes do run:** um run longo passa do limite. O cache de 30 segundos é por réplica.
- **Previsão é média, não tendência:** um pico de um dia pesa por uma semana, e fim de semana parado derruba a média.
- **Teto da instância não corta run em andamento**, e o bloqueio com modelo sem preço para os agentes que usam esse modelo.
- **Cobertura de preço.** O valor parcial do detalhamento representa a soma disponível. Confira os eventos sem preço antes de usar o valor como total do recorte.
- **Limite por pessoa e orçamento de workflow não reservam valor:** execuções simultâneas leem o mesmo gasto e passam juntas. O excesso é, no máximo, o que já estava rodando, como nos outros orçamentos.
- **Teto do chat do site:** pode passar por uma chamada ao modelo por resposta em andamento, até `CHANNEL_MAX_CONCURRENT` (8) em cada processo. Em time, líder e membros dividem o teto da resposta. Em workflow, ele vale para cada etapa, e a soma do banco é refeita entre elas. Resposta à espera de revisão solta a reserva.
- **Teto do link de teste:** pode passar pelo custo das chamadas em andamento, até 3 respostas por link.
- **Integração que pausa antes de gastar:** o consumo depois da aprovação conta no agente e na integração, mas não no limite da pessoa, porque nada gravado até ali diz quem ela é. No canal isso não acontece.
- **Limite por pessoa depende do integrador:** se ele trocar o `end_user` da mesma pessoa, ela vira outra.
- **Consumo anterior à migração `0088`:** o do workflow foi atribuído no mês corrente. O por pessoa começa do zero.
- **Nova tentativa da mesma etapa** (`max_retries`) não confere o orçamento de novo.
- **Consumo por membro em run interrompido** traz só os membros que terminaram.
- **Escopo da fatura.** A conciliação compara a conta direta configurada. Para comparar apenas o gasto do Automata, use uma conta de cobrança dedicada à instância.
- **Avisos dependem do poller** da suíte (`EVAL_SCHEDULER_ENABLED`).
- **Clientes MCP por OAuth** não podem ter orçamento próprio.
- **Estimativa fixa** de 1.000 tokens de entrada e 300 de saída; no time, só o líder.
- **Reais em parte do painel:** orçamento, analytics e avisos ficam só em dólar.
- **Consumo de suítes.** O rollup e o orçamento mensal incluem as suítes. O CSV mensal as exclui. Em **Detalhamento de custos**, o filtro **Tipo de consumo** permite exportá-las separadamente.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_pricing.py`, `test_evals_orcamento.py` | Tabela, informado vence, sem preço não inventa, provedor com custo 0 |
| `api/tests/test_budget.py`, `test_caller_budget.py` | Estouro com bloqueio barra o run seguinte sem chamar o modelo; só o token estourado; exclusão não libera |
| `api/tests/test_orcamento_de_pessoa_e_workflow.py`, `test_integracao_renovavel.py`, `test_evals_canais.py` | Só a pessoa estourada é barrada, em REST, `/mcp`, fila e canal; fluxo que não começa ou para no meio em sequência, condição, laço, paralelo e retomada |
| `api/tests/test_alertas_com_limite.py` | Padrões de antes, exceção, p95 só das respostas, base parada e MCP sem repetir aviso, réplicas |
| `api/tests/test_consumo_e_precos_visiveis.py` | Parte de cada membro e tabela de preços com modelo em uso sem preço |
| `api/tests/test_instance.py` | Teto barra todos os agentes, previsão, avisos uma vez por mês e de novo com teto novo |
| `api/tests/test_auditoria_custo.py` | Modelos auxiliares na exigência de preço; `/health` com uma leitura por vez |
| `api/tests/test_run_cost.py`, `test_evals_controle_de_custo.py` | Teto com o Agent de verdade, corte na chamada certa, `stop_reason` |
| `api/tests/test_alerts.py`, `test_email_destination.py` | Aviso uma vez por janela, destino sem a URL, e-mail sem SMTP |
| `api/tests/test_reconciliation.py`, `test_migracao_0073_conciliacao.py` | Fatura, cobertura de preço, origem registrada e preservação do histórico |
| `api/tests/test_metrics_timeseries.py` | Filtro por origem, cobertura e CSV do recorte sem duplicar valores |
| `api/tests/test_usage.py`, `test_consumo_e_limites.py`, `test_consumo_dos_membros.py` | Rollup, CSV, limite de plano, consumo dos membros |
| `web/src/test/orcamento-e-alertas.test.tsx` | Limites, preços, limite por pessoa, texto do workflow e membros |
| `web/src/test/alerts.test.tsx`, `cost-control.test.tsx`, `analytics.test.tsx` | Orçamento, destinos, parada pelo teto, conciliação |
