---
tags: [módulo, times]
adrs: [0011, 0013, 0019, 0027, 0029, 0031, 0034, 0035, 0040, 0045]
---

# 02 · Times multi-agente

[← Mapa](../00-mapa.md) · depende de [01 · Agentes](../01-agentes/README.md)

## 1. O que é

Um **time** é um grupo de agentes já publicados comandado por um **líder**. O líder tem modelo e instruções próprios e, a cada pedido, decide a quem passar o trabalho: um especialista em pagamentos, outro em logística, outro em cadastro.

O líder escolhe lendo a **descrição** de cada agente. Por isso a descrição de um agente que vai entrar num time funciona como um contrato: descrição vaga é delegação errada.

O time é versionado como o agente: rascunho, publicação, rollback, canário, suíte de testes e métricas. Cada membro segue a versão vigente do agente ou fica preso a uma versão escolhida. No modo teste, o painel mostra o rastro: a quem o líder delegou e que ferramentas o membro chamou.

## 2. Que problema resolve

- **Um agente que faz tudo faz tudo mal.** Instruções enormes, muitas ferramentas e muitas bases num agente só confundem o modelo. Dividir em especialistas e deixar um líder rotear mantém cada agente simples.
- **Reaproveitar o que já está publicado.** O especialista em pagamentos que atende sozinho no WhatsApp é o mesmo que entra no time, sem cópia.
- **Atualizar um especialista sem mexer no time.** Com o membro seguindo a vigente, publicar o agente já atualiza o time. Quando é preciso estabilidade, fixa-se a versão.

## 3. Como usar

1. Publique antes os agentes que vão ser membros, com uma **descrição** clara do que cada um faz e do que não faz.
2. Em **Times**, clique em **Novo time** e dê nome e descrição.
3. Configure o **líder**: modelo, instruções e, se quiser, ferramentas MCP e bases próprias dele.
4. Escolha o **modo**:

   | Modo | Como o líder trabalha |
   |---|---|
   | **Coordenar** | Divide a tarefa, delega a quem precisar e junta as respostas. |
   | **Rotear** | Escolhe um membro e devolve a resposta dele sem reescrever. |
   | **Consultar todos** | A mesma tarefa vai a todos os membros, em paralelo, e o líder consolida. |
   | **Tarefas** | Monta uma lista de tarefas e acompanha até concluir, com um máximo de iterações. |

5. Acrescente os **membros** (de 1 a 20). Para cada um, deixe "seguir a vigente" ou fixe uma versão publicada.
6. Clique em **Verificar**, no **Linter** abaixo do formulário, para conferir se o líder tem como escolher bem.
7. Salve, converse no modo teste (o rastro de delegação aparece abaixo da resposta) e publique.

Memória do usuário, guardrails, controle do run e canário funcionam no time como no agente e valem **no líder**.

## 4. Como funciona por dentro

O time é um config com `kind=team`, nas mesmas tabelas do agente. O payload traz a seção `team` (modo, membros, máximo de iterações); o resto do payload (modelo, instruções, ferramentas, bases, guardrails, `run`) é do líder.

```mermaid
flowchart TB
    R["POST /teams/{id}/runs"] --> TF["TeamFactory.build"]
    TF --> L["Líder<br/>load_version(time, canary=True)"]
    TF --> M1["Membro A<br/>load_version(agente, versão fixa ou vigente)"]
    TF --> M2["Membro B"]
    L --> T["TrackedTeam<br/>modelo, instruções, ferramentas e guardrails do líder"]
    M1 --> T
    M2 --> T
    T -- delegate_task_to_member --> M1
    T --> DB[("um agent_run e um usage_event<br/>no id do time")]
```

1. **Montagem.** A `TeamFactory` carrega a versão do time (o líder segue o canário) e a de cada membro (sem canário). Cada membro é montado pela mesma factory do [módulo de Agentes](../01-agentes/README.md#uma-conversa-do-clique-à-resposta), com as instruções, ferramentas e guardrails da própria versão.
2. **Delegação.** O líder chama a ferramenta nativa do Agno `delegate_task_to_member` (ou `delegate_task_to_members`, no modo consultar todos). A descrição de cada membro vira o `role` que o líder lê para decidir.
3. **Guardrails.** O líder aplica os dele à mensagem do usuário; cada membro aplica os seus à tarefa que recebeu. Os bloqueios de todos vão para um único registro, o do líder, e aparecem no run do time.
4. **Ferramentas MCP.** As do líder e as dos membros são conectadas antes do run, de forma estrita: servidor fora do ar faz o run falhar com o motivo.
5. **Gravação.** O `TrackedTeam` grava **um** run, com o id do time e o consumo do líder somado ao dos membros, que cada membro anota num coletor ao terminar. Membros não ganham run próprio. Os eventos dos membros chegam no mesmo stream, marcados com `agent_id`, e o tracking os ignora para decidir o desfecho.

O mesmo time é montado também pela suíte de testes, pelos canais (WhatsApp e Slack) e quando é etapa de um [workflow](../03-workflows/README.md).

### Validação ao salvar

- **Schema (422):** de 1 a 20 membros, sem repetição; máximo de iterações de 1 a 50; modo entre os quatro.
- **Serviço (400):** membro que não existe; membro que é outro time (time dentro de time não é suportado); membro sem versão publicada; versão fixada que não é publicada ou não é daquele agente; compactação de conversa no time.
- **Ao publicar, voltar versão, ligar canário e promover:** os membros e as ferramentas MCP deles são conferidos de novo, porque podem ter mudado desde o rascunho. E um time com membro que tem ferramenta de confirmação humana não pode ser etapa sem versão fixa de um workflow publicado, nem o membro pode ganhar a confirmação depois.

### Linter de delegação

O líder escolhe o membro pelo nome e pela descrição. Além das regras do [módulo de Agentes](../01-agentes/README.md), o linter lê a versão que o time usaria de cada membro e avisa:

| Código | Quando |
|---|---|
| `member-without-description` | Descrição vazia ou que só repete o nome |
| `member-repeated-name` | Dois membros com o mesmo nome |
| `member-same-description` | Descrições iguais, sem contar acento, caixa e espaço |
| `member-similar-description` | 70% ou mais das palavras em comum, com pelo menos 4 palavras em cada |
| `member-not-mentioned` | As instruções do líder citam outros membros pelo nome, mas não este |

As regras são fixas, sem modelo: o mesmo time dá sempre os mesmos avisos. Como no agente, o linter só avisa.

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Schema da seção `team` | `api/app/schemas/config.py` (`TeamSettings`, `TeamMember`) |
| Validação | `api/app/services/config.py` (`_team_errors`) |
| Montagem | `api/app/agents/factory.py` (`load_team`, `make_team_factory`, `team_from`) |
| Gravação do run | `api/app/agents/tracking.py` (`TrackedTeam`), `api/app/agents/member_usage.py` (consumo dos membros) |
| Memória do time | `api/app/agents/memory.py` |
| Quem usa este agente | `api/app/services/dependencies.py`, `api/app/repositories/config.py` (`teams_using`) |
| Painel | `web/src/app/times/`, `web/src/components/team-members-picker.tsx`, `test-panel.tsx` (rastro de delegação) |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0011](../../adr/0011-times-versionados.md) | Time na mesma tabela de configs, membros por referência, vigente por padrão | Tabelas próprias; persistência de times do Agno; membro sempre fixado; time dentro de time |
| [0013](../../adr/0013-guardrails-por-agente.md) | Líder protege a mensagem do usuário; cada membro, a tarefa que recebe | — |
| [0019](../../adr/0019-compactacao-de-conversa.md) | Compactação só no agente: o `Team` do Agno não tem | — |
| [0035](../../adr/0035-memoria-e-conversa-em-time.md) | Memória do usuário no time, separada por `team_id`; membros sem memória própria | Memória por membro; memória dividida entre agente e time |
| [0027](../../adr/0027-controle-do-run.md), [0031](../../adr/0031-controle-de-custo-no-run.md) | Limite de ferramentas, retry, reservas e teto de custo valem no líder | Limite por membro |
| [0040](../../adr/0040-liberacao-gradual-de-versao.md) | Canário vale para o líder; membros na vigente ou fixada | Sorteio por membro |

## 7. Problemas e bugs que resolvemos

### Membro sem preço no orçamento do time

O teto bloqueante valida os modelos do líder e dos membros antes do run. A checagem inclui os modelos reserva das versões selecionadas. O painel sinaliza os modelos sem preço na composição ativa.

### Membro sorteava o canário

- **Sintoma:** a suíte de testes do time dava resultados diferentes a cada execução.
- **Causa:** cada membro sorteava o canário do próprio agente a cada run.
- **Solução:** só o líder segue o canário; os membros carregam a versão vigente ou a fixada.
- **Onde:** #325, Fase 49.

### Bloqueio de membro invisível

- **Sintoma:** quando um membro barrava a tarefa por guardrail, o run do time não mostrava o bloqueio.
- **Causa:** cada membro montava um registro de bloqueios próprio, que ninguém gravava.
- **Solução:** líder e membros escrevem no mesmo registro, o do líder.
- **Onde:** #350, Fase 53.

### Time sem memória da conversa

- **Sintoma:** cada mensagem chegava sozinha ao líder.
- **Causa:** `add_history_to_context`, desligado por padrão no Agno, nunca tinha sido ligado.
- **Solução:** o líder leva os últimos 5 turnos da sessão, como o agente.
- **Onde:** #134, Fase 17.

### O run do time contava só o líder

- **Sintoma:** o custo, o orçamento e o analytics de um time ficavam abaixo do real. Num teste com um líder de 20 tokens e um membro de 1.000, o run do time registrou 20.
- **Causa:** o ADR-0011 partiu da premissa de que o run do time no Agno já soma os membros. Não soma: o Agno guarda as métricas de cada membro em `member_responses` e só as acumula nas métricas da sessão. No stream, a saída final ainda vem da sessão gravada, que por padrão nem guarda os membros.
- **Solução:** cada membro anota o próprio consumo num coletor do run, por um gancho de saída que roda com stream e sem, e o tracking do time soma tokens e custo, este pelo preço do modelo de cada membro. O gancho é o primeiro da lista, antes do guardrail de saída que pode barrar.
- **Onde:** #437, achado ao escrever este manual.

### Run interrompido gravado com o id do membro

- **Sintoma:** quem fechava a conversa durante a vez de um membro deixava o run do time com um id que não existe na sessão dele.
- **Causa:** o tracking guardava o `run_id` do último evento do stream, e os eventos dos membros chegam no mesmo stream.
- **Solução:** só evento do próprio time define o id e a sessão do run.
- **Onde:** 2026-12-22.

### Sessão e desfecho trocados pelos eventos dos membros

- **Sintoma:** no modo teste, a conversa seguinte ia para a sessão de um membro; o run do time podia terminar com o status de um membro.
- **Causa:** os eventos dos membros chegam no mesmo stream do time, com a sessão do membro.
- **Solução:** o painel só guarda a sessão de evento sem `agent_id`, e o `TrackedTeam` ignora eventos com `agent_id` para decidir o desfecho.

## 8. Limitações conhecidas

- **Teto de custo por run olha só o líder:** o consumo dos membros entra no run e no orçamento, mas não no teto.
- **Membro que termina em erro ou é cancelado** não anota o consumo parcial no run do time.
- **Sem time dentro de time.**
- **Compactação:** o líder mantém a janela de 5 turnos. A configuração de compactação de um agente vale nas conversas diretas dele. Dentro de um time, o membro segue sem compactar a sessão compartilhada.
- **Membros não têm orçamento, canário, memória nem run próprio** dentro do time. A parte de cada um no consumo aparece na execução do time ([módulo 10](../10-custo-e-orcamento/README.md#consumo-por-membro)).
- **Configurações do membro valem dentro do time:** limite de ferramentas, teto, reservas e saída estruturada da versão do membro são aplicados quando ele roda no time.
- **Máximo de iterações** só tem efeito no modo tarefas, mas o painel mostra o campo em todos os modos.
- **Editor do time** não tem estimativa de custo nem editor de schema de saída (só pela API).
- **Confirmação humana em ferramenta de membro:** o time inteiro pausa, e a decisão sai em Aprovações ou no modo teste, com o nome do membro. Ver [Ferramentas MCP e aprovações](../06-ferramentas-mcp-e-aprovacoes/README.md#confirmação-e-continue).
- **Não há time de exemplo** no seed nem nos modelos prontos.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_factory_runtime.py` | O líder delega ao membro, que usa uma ferramenta MCP; só o time tem run; membro inválido recusado; turnos anteriores; compactação recusada. |
| `api/tests/test_canary.py`, `test_evals_canario.py` | Membro fica na vigente; o líder segue o canário. |
| `api/tests/test_controle_do_run.py` | Limite e compressão chegam ao líder. |
| `api/tests/test_baixos_agentes.py`, `test_runs_blocked.py` | Bloqueio de membro no registro do líder; o líder bloqueia. |
| `api/tests/test_memory.py`, `test_evals_memoria_time.py` | Memória do time separada da do agente, por `team_id`. |
| `api/tests/test_evals_canais.py` | Um time responde no Slack. |
| `web/src/test/team.test.tsx` | Seletor de membros com versão fixa; modo teste com rastro de delegação. |

`api/tests/test_consumo_dos_membros.py` confere que o run do time grava o consumo e o custo do líder e do membro, com stream e sem.
