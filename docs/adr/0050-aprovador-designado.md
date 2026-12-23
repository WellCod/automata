# ADR-0050 — Aprovador designado

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

A aprovação de ferramenta (ADR-0010) podia ser decidida só por quem pediu, que via as próprias pendências, e em tese pelo owner, que via todas. Duas lacunas:

- Quem pede a ação sensível é quem a libera. Para estorno ou cancelamento de contrato, a empresa costuma querer uma segunda pessoa.
- O owner via a pendência dos outros, mas não conseguia decidir. O AgentOS lê a sessão com o usuário do token, e o `continue` do owner num run de outra pessoa respondia 409 (404 em workflow). Um teste confirmou nos três tipos.

## Decisão

**Política na seção `run` do payload**, versionada: `approvers`, vazio por padrão.

- `roles`: `editor` designa qualquer editor; `owner` sozinho tira a decisão de quem pediu.
- `user_ids`: até 20 pessoas. Na escrita, cada uma precisa existir, estar ativa e ser owner ou editor. O viewer não roda agente e não decide.
- `block_requester`: quem pediu não decide, nem sendo owner ou designado.

O owner decide sempre, menos o que ele mesmo pediu com `block_requester`. Assim o run não fica sem saída quando a pessoa designada sai da empresa. Sem política, continua como antes: cada um decide as suas, e o owner todas, agora de fato.

**A política é gravada na pendência**, como o prazo do ADR-0049. Mudar a configuração vale para as próximas pausas. Não há migration.

**Conferência no servidor, em dois pontos.** O `ApproverMiddleware` roda dentro do JWT do AgentOS e responde 403 a quem não pode. Quando quem decide não é o dono, ele apresenta o dono à rota do Agno durante a chamada, sem mudar a rota. A trilha e o registro de decisões ficam com quem decidiu. O consumo da aprovação (`claim_approvals`), por onde passa todo `continue`, recusa run com política que não veio do middleware. É o que fecha o `/mcp`.

**Decidir não dá acesso à conversa.** O designado vê a ferramenta e os argumentos, que são o que ele precisa julgar. O `continue` dele leva só a decisão e a sessão, sem stream, e a resposta traz só o desfecho. Com política, `input`, `fork`, `regenerate` e `background` são recusados com 422 para todos.

**Só o owner muda a política**, com a mesma regra de dispensar a confirmação de uma tool. Vale para rascunho, publicação, rollback e canário. No modo teste, rodar uma versão antiga ou um rascunho usa a política da versão vigente, quando ela tem uma.

**Em time**, vale a política do líder para todas as ferramentas. Se o líder não tem, a do membro vale para a ferramenta dele. Como a decisão cobre todas as pendências do run, quem decide precisa atender a todas as políticas presentes.

## Revisão de etapa de workflow

Não entra. A política mora no payload de quem tem a ferramenta, e o workflow não tem seção `run`: a revisão é configurada por etapa, com prazo e recusa próprios (ADR-0023). Designar quem revisa pede um campo por etapa e a mesma regra de escrita. O caminho do middleware já serve: com ele, o owner passou a decidir a etapa de outra pessoa.

## Alternativas descartadas

- **Rota própria de decisão.** Duplicaria o `continue` do Agno, com stream, ferramentas e retomada.
- **Dar ao designado o acesso de administrador do AgentOS.** Abriria todas as sessões da instância.
- **Ler a política da versão no momento da decisão.** Publicar outra versão mudaria quem decide uma pendência já criada.
- **Mais de uma aprovação por ferramenta.** Ninguém pediu, e exigiria guardar decisão parcial.

## Consequências

- Token de integração não é pessoa: com política, ele não decide, nem o que ele mesmo pediu.
- A resposta do agente aprovado por outra pessoa fica na sessão de quem pediu. O modo teste aberto não é avisado; a resposta aparece ao reabrir a conversa.
- A política protege o agente, não a ferramenta. Um editor pode criar outro agente com a mesma ferramenta com confirmação e sem política. Do mesmo modo, um time pode fixar uma versão do membro anterior à política.
- O aviso `approval.waiting` (ADR-0049) segue indo para os destinos da instância, não para a pessoa designada.
