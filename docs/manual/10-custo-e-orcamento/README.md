---
tags: [módulo, custo, orçamento]
adrs: [0021, 0027, 0031, 0037, 0045]
---

# 10 · Custo e orçamento

[← Mapa](../00-mapa.md) · mede o que roda em [01 · Agentes](../01-agentes/README.md), [02 · Times](../02-times/README.md) e [09 · Execução](../09-execucao-e-observabilidade/README.md)

## 1. O que é

Toda chamada a um modelo de IA custa dinheiro. O Automata anota tokens e custo de cada execução. Quando o provedor informa só tokens, o que acontece com Anthropic e OpenAI, o custo sai da **tabela de preços**.

Sobre essa medição há quatro controles:

| Controle | Vale para | O que faz |
|---|---|---|
| **Orçamento mensal** | Agente ou time | Avisa num percentual e, com bloqueio ligado, para de atender ao estourar |
| **Orçamento de quem chama** | Pessoa do painel ou token de integração | O mesmo, somando o gasto em todos os agentes |
| **Teto por run** | Uma execução | Corta um laço caro de ferramentas no meio da conversa |
| **Limites de plano** | A instância | Número máximo de agentes e de usuários |

Os avisos (orçamento, pico de erro, custo divergente) saem por webhook ou e-mail. Com chave de administrador da Anthropic ou da OpenAI, o Automata compara todo dia o custo que estimou com o que o provedor cobrou.

## 2. Que problema resolve

- **Conta surpresa no fim do mês.** Um agente com um laço de ferramentas ou um integrador mal comportado gasta em horas o orçamento do mês.
- **"Quanto custa este agente?"** Sem medir, não dá para decidir se vale trocar de modelo.
- **Cliente com plano.** Quem revende o Automata precisa limitar consumo e tamanho da instância por cliente.
- **A estimativa está certa?** A conciliação mostra se a tabela de preços está desatualizada.

## 3. Como usar

1. **Orçamento do agente ou time:** aba **Desempenho** → **Orçamento**. Valor em dólares por mês, percentual do aviso e bloqueio.
2. **Orçamento de uma pessoa ou de um token:** páginas **Usuários** e **Integrações** (owner). Token de integração novo já nasce com US$ 50 por mês e bloqueio ligado (`DEFAULT_INTEGRATION_BUDGET_USD`).
3. **Teto por run:** **Controle do run** → custo máximo por execução, de US$ 0,01 a US$ 100.
4. **Avisos:** página **Alertas**. Cadastre um webhook (o segredo aparece uma vez) ou e-mail (exige `SMTP_*`) e escolha os eventos.
5. **Consumo:** aba **Uso** do agente, **Analytics** da instância, e exportação em CSV por mês.
6. **Estimativa:** na prévia de publicação (aba **Versões**), o custo por chamada e a cada mil chamadas.
7. **Reais:** com `BRL_PER_USD`, o painel mostra "US$ x (R$ y)" em parte das telas.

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
- **Tabela de preços:** lista pública em dólar por milhão de tokens, com `EXTRA_MODELS` e `MODEL_PRICES` (JSON) por cima. Modelo sem preço não ganha valor inventado.
- **Por modelo:** cada entrada do `RunMetrics.details` é precificada pelo próprio modelo, então a reserva, a compressão e o resumo da compactação entram pelo preço certo. O `usage_event` guarda o modelo que respondeu.
- **Custos laterais:** chamadas fora do run do Agno (HyDE, cross-encoder, classificadores, exame de ferramenta, juiz da suíte) gravam um `usage_event` do agente com o mesmo `run_id` (`api/app/side_usage.py`). O cross-encoder custa por busca, não por token.
- **Embedding** vai para uma tabela própria e fica fora do orçamento ([módulo 04](../04-conhecimento/README.md)).

### Orçamento

- O agente e o líder do time recebem, antes dos guardrails de entrada, o `BudgetGuardrail` (orçamento do config) e o `CallerBudgetGuardrail` (orçamento de quem chama).
- A conta é o gasto do mês (soma de `usage_event`), com cache de 30 segundos por processo. Gasto ≥ limite com bloqueio ligado barra o run com `budget_exceeded`, sem chamar o modelo ([módulo 05](../05-guardrails/README.md)).
- Mudar o limite vale no próximo run, sem publicar: o orçamento fica fora da versão, para o rollback não levá-lo junto.
- O orçamento de quem chama usa o id do usuário ou `integration:<id>`.

### Teto por run

O `CostCap` é o primeiro gancho de ferramenta. Antes de cada ferramenta, soma os tokens das respostas do modelo até ali e precifica pelo modelo principal. Passou do teto: a ferramenta não roda, o run para com `stop_reason = run_cost_limit` e a resposta vazia ganha uma mensagem fixa.

### Avisos

O poller roda a cada minuto e checa orçamentos, orçamentos de quem chama, pico de erro (15 minutos com pelo menos 5 runs e metade com erro), jobs falhos e divergência de custo. Cada aviso sai **uma vez por janela** (mês no orçamento, hora no pico), travado em `alert_sent`. Sem destino que assine o evento, nada é calculado.

### Conciliação

Com `ANTHROPIC_ADMIN_KEY` ou `OPENAI_ADMIN_KEY`, o poller busca, no máximo uma vez por hora, o custo dos últimos 3 dias e grava em `provider_cost`. O estimado soma `usage_event` e embedding por provedor (pelo prefixo do modelo) e dia. Dia fechado com diferença acima de 20% e pelo menos US$ 1 cobrado gera `cost.divergence`. Dia com evento sem preço não tem diferença calculada.

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Preço e custo do run | `api/app/pricing.py` |
| Gravação do consumo | `api/app/agents/tracking.py`, `agents/member_usage.py`, `repositories/usage.py` |
| Custos laterais | `api/app/side_usage.py` |
| Orçamento do config | `api/app/budget.py`, `routers/budget.py` |
| Orçamento de quem chama | `api/app/caller_budget.py`, `routers/caller_budgets.py` |
| Teto por run | `api/app/agents/run_cost.py` |
| Avisos | `api/app/alerts.py`, `mailer.py`, `routers/alerts.py` |
| Conciliação | `api/app/reconciliation.py`, `models/provider_cost.py` |
| Consumo e CSV | `api/app/routers/usage.py` |
| Limites de plano | `services/config.py`, `services/user.py` (`PLAN_MAX_*`) |
| Migrations | `0002` (consumo), `0030` (orçamento), `0031`/`0048` (avisos), `0040` (`stop_reason`), `0041` (quem chama), `0047` (conciliação), `0052` (índices) |
| Painel | `budget-section.tsx`, `caller-budget.tsx`, `cost-panel.tsx`, `reconciliation-panel.tsx`, `publish-preview.tsx`, `web/src/app/alertas/`, `web/src/lib/instance.ts` (reais) |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0021](../../adr/0021-orcamento-e-alertas.md) | Custo pela tabela; orçamento mensal fora da versão; destinos de aviso da instância | API de uso do provedor (atraso de horas); orçamento na versão; webhook por agente |
| [0027](../../adr/0027-controle-do-run.md) | Custo somado por modelo, com o modelo que respondeu | — |
| [0031](../../adr/0031-controle-de-custo-no-run.md) | Teto por gancho de ferramenta; orçamento de quem chama em tabela própria | Cancelar no meio da chamada ao modelo (descartaria a resposta); orçamento por par usuário × agente |
| [0037](../../adr/0037-operacao-fila-conciliacao-e-avisos.md) | Conciliação diária para conferir, sem corrigir o estimado; aviso por e-mail | Atribuir o custo informado aos agentes (o relatório é da organização inteira) |
| [0045](../../adr/0045-prontidao-para-o-primeiro-cliente.md) | Orçamento padrão em token novo | Só avisar (o aviso chega depois do gasto) |

## 7. Problemas e bugs que resolvemos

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

## 8. Limitações conhecidas

- **Teto aproximado:** usa o preço do modelo principal e deixa de fora reserva, compressão, classificador, HyDE e membros. Sem ferramenta, não há checagem. Modelo sem preço nunca para.
- **Orçamento checado antes do run:** um run longo passa do limite. O cache de 30 segundos é por réplica.
- **Custo parcial sem marca:** entradas sem preço são ignoradas, e o run mostra só a soma das conhecidas.
- **Workflow sem orçamento próprio:** a API recusa com 422 e o consumo cai no orçamento do agente de cada etapa.
- **Conciliação** só para modelos com prefixo da Anthropic ou da OpenAI, e só bate com chave exclusiva da instância.
- **Avisos dependem do poller** da suíte (`EVAL_SCHEDULER_ENABLED`).
- **Clientes MCP por OAuth** não podem ter orçamento próprio.
- **Estimativa fixa** de 1.000 tokens de entrada e 300 de saída; no time, só o líder.
- **Reais em parte do painel:** orçamento, analytics e avisos ficam só em dólar.
- **"Consumo do mês" com três definições:** o rollup e o orçamento incluem a suíte; o CSV não; o analytics separa.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_pricing.py`, `test_evals_orcamento.py` | Tabela, informado vence, sem preço não inventa, provedor com custo 0 |
| `api/tests/test_budget.py`, `test_caller_budget.py` | Estouro com bloqueio barra o run seguinte sem chamar o modelo; só o token estourado; exclusão não libera |
| `api/tests/test_run_cost.py`, `test_evals_controle_de_custo.py` | Teto com o Agent de verdade, corte na chamada certa, `stop_reason` |
| `api/tests/test_alerts.py`, `test_email_destination.py` | Aviso uma vez por janela, destino sem a URL, e-mail sem SMTP |
| `api/tests/test_reconciliation.py` | Centavos e paginação, provedor pelo prefixo, aviso uma vez |
| `api/tests/test_usage.py`, `test_consumo_e_limites.py`, `test_consumo_dos_membros.py` | Rollup, CSV, limite de plano, consumo dos membros |
| `web/src/test/alerts.test.tsx`, `cost-control.test.tsx`, `analytics.test.tsx` | Orçamento, destinos, parada pelo teto, conciliação |
