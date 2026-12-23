---
tags: [módulo, mcp, aprovações]
adrs: [0010, 0011, 0014, 0026, 0027, 0030, 0044, 0045, 0049, 0050]
---

# 06 · Ferramentas MCP e aprovações

[← Mapa](../00-mapa.md) · usado por [01 · Agentes](../01-agentes/README.md) e [02 · Times](../02-times/README.md) · protegido por [05 · Guardrails](../05-guardrails/README.md)

## 1. O que é

**MCP** (Model Context Protocol) é um padrão para um sistema oferecer "ferramentas" a um modelo de IA. O CRM da empresa, por exemplo, pode oferecer `buscar_cliente` e `abrir_chamado`. O modelo decide quando chamar; o sistema executa.

No Automata, o owner **cadastra os servidores MCP** da empresa, com a credencial guardada cifrada. Em cada agente ou time, quem edita **escolhe quais ferramentas** de cada servidor ele pode usar e quais exigem **confirmação humana**.

Uma ferramenta com confirmação pausa a conversa antes de agir. Alguém aprova ou recusa na página **Aprovações** ou no modo teste, e só então a conversa segue.

Se o servidor cair, o run falha com o motivo em vez de seguir sem a ferramenta. Se uma ferramenta mudar de formato, só ela fica bloqueada até o owner revisar: o agente recebe o motivo ao tentar usá-la, e as outras continuam.

## 2. Que problema resolve

- **Agente que só conversa não resolve.** Para consultar um pedido ou abrir um chamado, o agente precisa agir nos sistemas da empresa.
- **Ação sensível sem supervisão.** Estornar um pagamento ou cancelar um contrato não pode depender só do modelo. A confirmação põe uma pessoa no meio.
- **O servidor muda por fora.** Quem mantém o CRM renomeia um campo ou muda o que a ferramenta faz. Sem revisão, o agente passaria a chamar algo diferente do que foi aprovado.
- **Endereço interno.** Um cadastro malicioso poderia apontar para a rede interna (SSRF). A API só conecta em endereço público.

## 3. Como usar

### Cadastrar um servidor (owner)

1. Em **MCP** no menu, clique em **Novo servidor**.
2. Dê nome, **slug** (vira o prefixo das ferramentas: `crm_buscar_cliente`), URL e, se precisar, headers de autenticação.
3. Salve e clique em **Testar conexão**. As ferramentas novas aparecem na revisão. O proprietário aprova cada contrato antes de liberar a ferramenta em um agente.

### Liberar ferramentas num agente

1. Na configuração do agente, seção **Ferramentas MCP**, marque o servidor.
2. Marque cada ferramenta que o agente pode usar. Ao liberar uma, a caixa **confirmar** já vem marcada: o proprietário pode desmarcar as ferramentas autorizadas a rodar sem supervisão.
3. Salve e teste.

### Aprovar ou recusar

1. Quando o agente chama uma ferramenta com confirmação, o run fica **pausado**.
2. No modo teste, o cartão de aprovação aparece na própria conversa. Fora dele, em **Aprovações** no menu.
3. Aprovada, a ferramenta roda; recusada, o modelo recebe a recusa e responde de acordo. Nos dois casos o mesmo run termina como `success`.

O owner vê e decide todas as pendências; os demais, as dos próprios runs e as que foram designados para decidir.

Para exigir outra pessoa, o owner escolhe **Pessoas designadas** em **Controle do run**: qualquer editor ou nomes específicos, e se quem pediu fica impedido de aprovar. Quem pediu continua vendo o cartão, sem os botões.

### Revisar ferramentas novas ou alteradas

1. Ao testar a conexão, ferramentas novas e contratos alterados aparecem como **aguardando revisão**, e o resultado diz quantas foram encontradas e quantas estão aprovadas. Uma ferramenta com contrato alterado fica bloqueada no runtime.
2. A mudança também aparece sem teste nenhum, assim que um agente usa o servidor: em **MCP**, na **Caixa de entrada** e ao lado da ferramenta na configuração do agente.
3. O owner abre a revisão: vê o contrato aprovado e o novo, o diff campo a campo e quais agentes, times e workflows são afetados.
4. Aprova a mudança, ou deixa como está até o servidor voltar ao contrato antigo.

## 4. Como funciona por dentro

```mermaid
flowchart TB
    S["Cadastro<br/>mcp_server (headers cifrados)"] --> D["Descoberta<br/>observed_tools"]
    D --> A["Revisão do proprietário<br/>tools_snapshot"]
    A --> P["Payload do agente<br/>mcp_servers: server_id, tools, require_confirmation"]
    P --> F["factory: MCPTools por servidor<br/>include_tools, requires_confirmation"]
    F --> C["tracking: connect_strict antes do run<br/>IP conferido e contrato conferido"]
    C --> R{Chamada de ferramenta}
    R -->|sem confirmação| X[Executa, conferindo o contrato de novo]
    R -->|com confirmação| PA["run paused<br/>agent_run.pending_tools"]
    PA --> CT["POST .../continue<br/>consome pendência atomicamente"]
    CT --> X
```

### Cadastro

- Router `routers/mcp_servers.py`. Ler exige `mcp_servers:read`; escrever, `mcp_servers:write`, que só o owner tem.
- `check_mcp_url` recusa usuário e senha na URL, query e fragmento; exige https (http só para host em `MCP_ALLOWED_HOSTS`); exige que o host resolva só para IP global.
- Os headers são cifrados com Fernet (`MCP_SECRETS_KEY`); só os nomes ficam legíveis. A resposta nunca devolve os valores.
- Trocar a URL apaga o catálogo. Trocar a origem com headers salvos e sem headers novos é recusado, para a credencial não ir a outro servidor.

### Descoberta

`POST /mcp-servers/{id}/discover` (exige `configs:write`) conecta, lista as ferramentas e fecha. O **catálogo observado** (`observed_tools`) guarda o resultado. Ferramentas novas e contratos alterados aguardam revisão do proprietário. A aprovação grava o contrato no **retrato aprovado** (`tools_snapshot`) e no histórico. O contrato é o sha256 do nome, da descrição e do schema de entrada. A declaração `readOnlyHint` do servidor é guardada ao lado (`read_only`), fora do contrato: serve só para a [suíte](../07-testes-e-evals/README.md) saber o que pode alterar dados, e mudar não pede revisão.

### O vínculo no payload

Cada vínculo é `{server_id, tools, require_confirmation}`. A seleção é explícita: `tools: null` é recusado e, no runtime, não libera nada. Vínculo sem `require_confirmation` recebe confirmação em todas as ferramentas liberadas. Apenas o proprietário pode criar novas dispensas de confirmação. Em time, o vínculo é do líder; os membros trazem os próprios.

Ter MCP liga no agente as defesas de conteúdo de terceiros do [módulo de Guardrails](../05-guardrails/README.md#montagem) e acrescenta às instruções um aviso de que o resultado de ferramenta é dado, não instrução.

### Conexão no run

1. `RunTracking._connect_mcp` conecta todos os servidores do agente (e, no time, dos membros) **antes** do run.
2. `connect_strict` transforma qualquer falha em `McpUnavailable`, e o run termina em erro com `error_type="mcp_unavailable"`. O cliente vê só o nome do servidor; o detalhe vai para o log.
3. O cliente HTTP (`guarded_mcp_client`) conecta no IP já conferido e valida o TLS pelo nome, o que fecha o DNS rebinding.
4. Depois do handshake, cada função é comparada com o contrato aprovado. A que mudou continua na lista do modelo, com o schema aprovado, mas chamá-la devolve só o aviso de revisão: nada vai ao servidor e nenhuma confirmação é pedida. O contrato encontrado é gravado em `observed_tools` (`app/mcp/observed.py`), sem aprovar nada. O modelo recebe uma descrição gerada pelo Automata e a estrutura dos parâmetros. As anotações externas ficam disponíveis na revisão. Em cada chamada, `_guard_entrypoint` lista as ferramentas de novo e confere outra vez, porque o servidor pode mudar no meio do run ou durante uma aprovação.

### Confirmação e continue

O Agno pausa antes de executar. O tracking grava em `pending_tools` as ferramentas com confirmação pendente e o run fica `paused`.

Em time, a ferramenta pode ser de um **membro**. O Agno não a lista em `tools`: ela vem no requisito (`requirements`), com o membro e o run dele. A pendência guarda essa origem em `requirement`, o cartão diz qual membro pediu, e a rota de times recebe a decisão no campo `requirements` (a de agentes recebe em `tools`).

A decisão vai para a rota nativa do AgentOS `POST /agents|teams/{id}/runs/{run_id}/continue`. O `ContinueGuardMiddleware` recusa com 409 uma decisão REST que não corresponda a `pending_tools`. No runtime compartilhado com o MCP, a decisão precisa corresponder à pendência do run, e o Automata reconstrói a chamada com os dados gravados. A retomada conecta os servidores MCP e só então consome a pendência, em uma única transação, inclusive entre réplicas. Servidor fora do ar responde 424 (no stream, `mcp_unavailable`), nada roda e a pendência continua. Depois de consumida ela não volta, mesmo se o run quebrar: a ferramenta pode ter executado. Continue de run pausado sem nenhuma decisão é recusado com 409. A retomada usa a versão em que o run pausou, mesmo que outra tenha sido publicada depois. Outra decisão para a mesma pendência é recusada. Antes de executar, os argumentos ainda passam pelos termos bloqueados e pela máscara de dado pessoal.

### Aviso de servidor que mudou

Quem assina `mcp.changed` em **Alertas** recebe um aviso quando uma ferramenta **aprovada** muda de contrato ou some da lista, com o nome do servidor e a contagem. O texto da ferramenta vem de terceiros e não vai no aviso.

- O sinal é o catálogo observado, que os runs e o teste de conexão já gravam. O poller não abre conexão própria: servidor fora do ar viraria aviso falso.
- Ferramenta nova, que ninguém aprovou, não avisa: nenhum agente a usa.
- Ferramenta liberada que sumiu é gravada pelo run que falhou por causa dela (`record_missing`). Lista vazia não conta, porque costuma ser o servidor subindo.
- A mesma mudança não se repete; outra mudança, ou a mesma depois de resolvida, avisa de novo.

### Prazo e aviso

**Quem decide** ([ADR-0050](../../adr/0050-aprovador-designado.md)). Sem `run.approvers`, decide quem pediu ou o owner. Com ele, os designados e o owner; `block_requester` tira quem pediu. A política é gravada na pendência, e só o owner a muda. O `ApproverMiddleware` confere, responde 403 a quem não pode e apresenta o dono do run ao AgentOS quando a decisão é de outra pessoa. O designado recebe só o desfecho, nunca a conversa. Em time, vale a política do líder e, sem ela, a do membro dono da ferramenta. A revisão de etapa de workflow não tem designado.

A aprovação vence em 72 horas por padrão (`run.approval_timeout_hours`, em **Controle do run**; de 1 a 720 horas, ou desligada). O prazo é gravado na pendência no momento da pausa e aparece no cartão. Vencida, o poller cancela o run com `stop_reason=approval_timeout`, a ferramenta não roda e o registro de decisões guarda o vencimento. Em time, vale o prazo do líder.

Quem quer ser avisado assina `approval.waiting` em **Alertas**: sai um aviso por pendência que passa de `PENDING_ALERT_MINUTES` (15 por padrão), com o nome do agente e o tempo de espera, sem dado da conversa.

### Revalidação ao ativar uma versão

Rollback e canário de versão já publicada fazem uma descoberta ao vivo (`version_mcp_issues`) e recusam com 409 se faltar servidor, ferramenta, catálogo ou se houver ferramenta aguardando revisão. Em time, as ferramentas dos membros entram na conferência, e publicar o time confere as deles pelo catálogo gravado. Reduzir ou desligar o canário fica livre. O painel avisa antes, por `GET /configs/{id}/versions/{vid}/mcp-check`.

### Regras na escrita

- Nome e slug únicos (409); slug `^[a-z][a-z0-9_]{1,30}$`; timeout de 1 a 120 s.
- Só streamable-http; sem stdio nem SSE.
- Confirmação só dentro das ferramentas liberadas; servidor repetido no payload é recusado (422).
- Servidor inexistente, ferramenta fora do catálogo ou pedida antes da descoberta: 400.
- Agente com confirmação não entra como etapa de workflow, porque o fluxo não pausa no meio. Pôr no ar (publicar, voltar versão, ligar ou promover canário) uma versão com confirmação que já é etapa sem versão fixa, direto ou como membro de um time, é recusado.
- Num canal (WhatsApp, Slack, chat do site), ferramenta com confirmação passa a conversa ao atendente. Workflow com ferramenta sob confirmação em alguma etapa não entra em canal nem em token de integração. Já a revisão humana de etapa entra: a resposta sai pelo canal depois da decisão em Aprovações ([módulo 08](../08-conversas/README.md#workflow-com-revisão-humana)).

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Cliente, conexão estrita, descoberta | `api/app/mcp/client.py` |
| Contrato e comparação | `api/app/mcp/contracts.py` |
| Contrato visto no run, gravado para o painel | `api/app/mcp/observed.py` |
| Saída para a internet (SSRF) | `api/app/mcp/egress.py` (também usado por conectores, webhooks e canais) |
| Cadastro, revisão, impacto e histórico | `api/app/routers/mcp_servers.py`, `models/mcp_server.py`, `schemas/mcp_server.py` |
| Vínculo e validação | `api/app/schemas/config.py` (`McpServerBinding`), `services/config.py` (`_mcp_errors`, `version_mcp_issues`) |
| Montagem e run | `api/app/agents/factory.py` (`_mcp_tools_for`), `agents/tracking.py` (`_connect_mcp`, `_pending_tools`) |
| Aprovações e continue | `api/app/routers/approvals.py`, `api/app/continue_guard.py`, `api/app/approvers.py`, `api/app/agents/paused_version.py` |
| Aviso de servidor que mudou | `api/app/problem_alerts.py` |
| Prazo e aviso de pendência | `api/app/agents/review_timeout.py`, `api/app/waiting_alerts.py` |
| Migrations | `0008` (servidor), `0009` (`pending_tools`), `0066` (catálogo observado), `0067` (histórico de revisões) |
| Painel | `web/src/app/mcp/`, `mcp-server-form.tsx`, `mcp-tools-selector.tsx`, `mcp-tool-review.tsx`, `mcp-contract-diff.tsx`, `web/src/app/aprovacoes/`, `test-panel.tsx` |

O `/mcp` do próprio Automata, que expõe os agentes a outros sistemas, é do módulo de Integrações.

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0010](../../adr/0010-servidores-mcp-externos.md) | Servidor como cadastro próprio, fora da versão; só streamable-http; headers cifrados; SSRF ao salvar e ao conectar; o run falha se não conectar | Servidor dentro do payload; stdio; segredo em texto; seguir sem as ferramentas, como o Agno faz |
| [0011](../../adr/0011-times-versionados.md) | Em time, o MCP do payload é do líder; membros trazem os seus | — |
| [0014](../../adr/0014-workflows-por-etapas.md) | Agente com confirmação não entra em workflow | Pausar o workflow no meio da etapa |
| [0027](../../adr/0027-controle-do-run.md) | Retry só do provedor, nunca do agente: ferramenta MCP não é idempotente | `Agent.retries` |
| [0030](../../adr/0030-guardrails-por-modelo.md), [0045](../../adr/0045-prontidao-para-o-primeiro-cliente.md) | Resultado de ferramenta examinado e delimitado; defesas ligadas por padrão | — |
| [0044](../../adr/0044-canais-de-conversa-e-atendente.md) | Run pausado num canal passa a conversa ao atendente | — |
| [0026](../../adr/0026-rotacao-de-chaves.md) | Chave anterior e comando que recifra os headers | Recadastrar os servidores |
| [0049](../../adr/0049-prazo-e-aviso-de-pendencia.md) | Aprovação vence em 72 h, também em versão já publicada; aviso único por pendência | Prazo só em agente novo; vencer como recusa; repetir o aviso |
| [0050](../../adr/0050-aprovador-designado.md) | Aprovador designado por agente, gravado na pendência; o owner decide sempre | Rota própria de decisão; acesso de administrador ao designado |

A confirmação humana (#73) e a revisão de contrato (#422–#427) não têm ADR próprio.

## 7. Problemas e bugs que resolvemos

### Agente rodava sem as ferramentas

- **Sintoma:** com o servidor fora do ar, o agente respondia como se a ferramenta não existisse.
- **Causa:** o `MCPTools.connect()` do Agno engole a exceção.
- **Solução:** `connect_strict` chama o `_connect` interno e levanta `McpUnavailable`. `test_contrato_agno.py` garante que o método interno continua existindo.
- **Onde:** #70, Fase 12.

### 401 do servidor cancelava a request inteira

- **Sintoma:** credencial errada derrubava a request em vez de virar erro do run.
- **Causa:** o task group do cliente streamable-http cancela a task que conectou.
- **Solução:** `connect_strict` compara o contador de cancelamento antes e depois e desfaz o cancelamento que veio do cliente, repassando só o externo.
- **Onde:** #70.

### Handshake falho deixava a sessão aberta

- **Causa:** no Agno 3.2.1 o `initialize()` engole o erro e `_connect` volta sem exceção.
- **Solução:** se a sessão não ficou inicializada, fecha e levanta `McpUnavailable`.
- **Onde:** #393, 2026-11-24.

### `tool_name` contornava a confirmação

- **Sintoma:** o modelo executava outra ferramenta do servidor enquanto a confirmação mostrava o nome declarado.
- **Causa:** bug do Agno até a 2.8.7.
- **Solução:** atualização para o Agno 2.9.0.
- **Onde:** #128, 2026-10-21.

### Aprovação forjada

- **Sintoma:** quem iniciou o run podia "aprovar" outra ferramenta ou outros argumentos.
- **Causa:** o Agno troca a ferramenta gravada pela do formulário casando só pelo `tool_call_id`.
- **Solução.** REST e MCP conferem a decisão contra `pending_tools` no runtime e usam a chamada gravada. A checagem REST no middleware permanece como validação antecipada.
- **Onde:** #347 (Fase 53) e #404.

### DNS rebinding

- **Causa:** a checagem e a conexão resolviam o DNS separadamente; endereço CGNAT também passava.
- **Solução:** conexão no IP conferido e `is_global`. O cliente MCP, que ficou como risco aceito na Fase 28, ganhou o mesmo pino no #403.
- **Onde:** #201 (Fase 28) e #403.

### Ferramenta nova entrava sozinha no agente

- **Sintoma:** `tools: null` liberava tudo, então uma ferramenta acrescentada ao servidor chegava ao agente sem ninguém escolher.
- **Solução:** seleção explícita, com confirmação por padrão.
- **Onde:** #417, 2026-12-02.

### Rollback ativava versão com ferramenta removida

- **Causa:** a validação usava o catálogo gravado, que estava velho.
- **Solução:** descoberta ao vivo no rollback e no canário.
- **Onde:** #418–#420.

### Aprovação de time dava 404

- **Sintoma:** na página Aprovações, aprovar ou recusar a ferramenta de um time falhava.
- **Causa:** o cartão mandava o continue sempre para `/agents/{id}/runs/{run_id}/continue`; time pausa pela rota de times do AgentOS.
- **Solução:** o cartão escolhe `/teams` ou `/agents` pelo tipo da pendência, e o link vai para a página certa.
- **Onde:** achado ao escrever este manual (2026-12-06).

### Ferramenta de membro pausava o time sem ninguém poder decidir

- **Sintoma:** o time ficava `paused` e nada aparecia em Aprovações nem no modo teste. Aprovar a ferramenta do próprio líder respondia 200 e pausava de novo.
- **Causa:** a pendência era lida só de `output.tools`, que não traz a chamada do membro. E o painel mandava a decisão em `tools`, campo que a rota de times do AgentOS ignora.
- **Solução:** a pendência sai de `output.requirements`, com o membro e o run de origem; o painel manda `requirements` no time; decisão de time em `tools` é recusada com 422 em vez de sumir.
- **Onde:** 2026-12-22.

### Aprovação que nunca vencia

- **Sintoma:** aprovação esquecida ficava em Aprovações para sempre, e aprovar semanas depois executava a ação fora de contexto.
- **Causa:** só a revisão de etapa de workflow tinha prazo; o Agno não tem prazo de confirmação de ferramenta.
- **Solução:** prazo na seção `run`, 72 horas por padrão, vencido pelo mesmo poller das etapas. Entre o vencimento e a rodada, o guard recusa a decisão.
- **Onde:** [ADR-0049](../../adr/0049-prazo-e-aviso-de-pendencia.md).

### Run em background parado para aprovação não podia ser decidido

- **Sintoma:** decidir em Aprovações respondia 409. Com aprovador designado, ninguém conseguia, e o run só saía pelo prazo.
- **Causa:** o job pausado continua dono do run, e o Agno só aceita o continue também em background. Por esse caminho o run voltava na versão vigente e sem o nome de quem decidiu.
- **Solução:** o `ApproverMiddleware` encerra o job pausado (`settle_paused_job`, do Agno) quando quem decide pode decidir, e o continue segue o caminho comum. A aprovação continua sendo consumida uma vez só, em `claim_approvals`.
- **Onde:** `release_paused` em `api/app/job_queue.py`.

### Aprovação vencida voltava com prazo novo

- **Sintoma:** chamar o continue sem decisão num run já vencido devolvia a pendência do time a Aprovações, com outro prazo inteiro, e ela podia ser aprovada. No agente, o run cancelado virava sucesso.
- **Causa:** o vencimento muda só o `agent_run`; na sessão do Agno o run segue pausado, e o guard só barrava o continue sem decisão de run `paused`.
- **Solução:** `refuse_undecided` recusa também o run cancelado por `approval_timeout`.
- **Onde:** [ADR-0049](../../adr/0049-prazo-e-aviso-de-pendencia.md).

### Owner via a pendência e não conseguia decidir

- **Sintoma:** o owner aprovava em Aprovações a ferramenta pedida por outra pessoa e recebia 409; em etapa de workflow, 404.
- **Causa:** o AgentOS lê a sessão com o usuário do token, e a sessão é de quem pediu.
- **Solução:** o `ApproverMiddleware` confere o direito e apresenta o dono do run à rota, só para a decisão. A trilha fica com quem decidiu.
- **Onde:** [ADR-0050](../../adr/0050-aprovador-designado.md).

### Aprovar retomava o agente em outra versão

- **Sintoma:** publicar uma versão nova enquanto uma aprovação esperava fazia o agente retomar com outro prompt e outras ferramentas. Se a ferramenta tinha saído, a aprovação não tinha efeito.
- **Causa:** a factory do agente e a do time montavam a versão vigente também no `continue`. Só o workflow voltava na versão que pausou.
- **Solução:** `app/agents/paused_version.py` lê a versão gravada no run pausado, rascunho do modo teste inclusive. No time, a pendência guarda também a versão de cada membro.
- **Onde:** 2026-12-22.

### Servidor fora do ar gastava a aprovação

- **Sintoma:** aprovar com o servidor MCP fora do ar fazia o cartão sumir como se tivesse dado certo, sem a ferramenta rodar.
- **Causa:** a pendência era consumida antes da conexão, e a falha virava run com erro e HTTP 200.
- **Solução:** conectar antes de consumir; a tela mostra o motivo e mantém o cartão. De quebra, o continue sem decisão deixou de passar: num time ele pausava de novo e trazia de volta uma aprovação já consumida, que rodaria a mesma ferramenta outra vez.
- **Onde:** 2026-12-22.

### Ferramenta com o mesmo nome e outro comportamento

- **Sintoma:** o servidor mudava o schema de uma ferramenta e o agente seguia chamando sem revisão.
- **Solução:** contrato por hash, conferido na conexão e a cada chamada, com revisão do owner.
- **Onde:** #422–#427.

### Contrato alterado derrubava todos os runs, e o painel não mostrava

- **Sintoma:** o servidor mudava uma ferramenta, e todo agente ligado a ele passava a falhar, mesmo sem usá-la. O painel continuava dizendo que estava tudo certo até alguém clicar em **Testar conexão**.
- **Causa:** a conferência recusava a conexão inteira, e só a descoberta gravava o que o servidor mostrava.
- **Solução:** só a ferramenta alterada fica bloqueada, com o motivo devolvido ao modelo, e o run grava o contrato observado. A regra de segurança não mudou: contrato não aprovado nunca executa nem chega ao modelo.
- **O que não pode voltar:** tirar a ferramenta da lista em silêncio, porque o agente responderia como se ela nunca tivesse existido.

### Primeiro teste dizia "0 tools encontradas"

- **Causa:** a mensagem contava só as ferramentas aprovadas, e no primeiro teste nenhuma está.
- **Solução:** encontradas e aprovadas em separado (`web/src/lib/mcp-tool-status.ts`).

## 8. Limitações conhecidas

- **Na suíte, o caso pode fixar a resposta da ferramenta** (ADR-0064), e o servidor não é chamado. Em conversa real isso não existe.
- **Uma conexão por run**, sem pool; cada chamada de ferramenta faz uma listagem a mais para conferir o contrato (latência não medida).
- **Ferramenta nova** entra aprovada no retrato sem revisão, mas só chega a um agente se alguém liberar.
- **Publicar** e canário a partir do rascunho validam pelo catálogo gravado, sem descoberta ao vivo; o runtime barra depois.
- **Designado por agente, não por ferramenta:** outro agente com a mesma ferramenta e sem a política segue o padrão, e um time que fixa uma versão antiga do membro usa a política dela.
- **Ferramenta removida do servidor** ainda derruba o run inteiro, porque o Agno recusa a conexão quando falta uma ferramenta liberada.
- **Contrato que muda durante a pausa:** a decisão é consumida e a ferramenta responde com o aviso de revisão, sem executar. É preciso pedir de novo depois da revisão.
- **Mudança sem uso não aparece:** o painel e o aviso só sabem dela quando um agente roda ou alguém testa a conexão.
- **Run iniciado com `background=true`:** depois da decisão ele termina na própria request, fora da fila. Se a API cair nesse meio tempo, não há nova tentativa automática, como em qualquer run aprovado.
- **Aprovação em bloco:** na página Aprovações, a decisão vale para todas as ferramentas pendentes do run.
- **Viewer** vê as próprias pendências, mas não pode decidir.
- **Excluir um servidor** é bloqueado quando há recursos vinculados e a interface mostra quais são.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_mcp_servers.py` | SSRF na escrita, cifra dos headers, CRUD sem segredo, só owner cadastra, descoberta, histórico de revisões |
| `api/tests/test_egress.py` | Só endereço global; rebinding barrado; conexão no IP conferido |
| `api/tests/test_factory_runtime.py` | Ferramenta chamada e ferramenta fora da lista; servidor fora do ar vira erro; pausa e retomada; continue com argumento trocado recusado; contrato alterado bloqueia só a ferramenta que mudou e aparece no painel sem teste; rollback e canário barram ferramenta removida |
| `api/tests/test_aprovacoes_e_times.py` | Com login, time e servidor MCP de verdade: ferramenta de membro aparece, é decidida e só roda se aprovada; servidor fora do ar não gasta a aprovação; retomada na versão que pausou; prazo; quem pode decidir |
| `api/tests/test_padroes_seguros.py` | Vínculo legado não conecta; aviso nas instruções só com MCP |
| `api/tests/test_argumentos_de_tool.py`, `test_approvals_owner.py` | Argumentos conferidos; viewer vê só as suas pendências |
| `api/tests/test_contrato_agno.py` | Os métodos internos do Agno que usamos continuam existindo |
| `web/src/test/mcp.test.tsx`, `canary-panel.test.tsx`, `versions-panel.test.tsx` | Seleção com confirmação marcada, revisão com impacto e diff, ferramenta ausente bloqueia a ativação |

O servidor falso dos testes é `api/tests/mcp_fake_server.py` (FastMCP).
