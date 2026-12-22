# ADR-0057 — Workflow em integração e canal, e webhook de saída

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Token de integração e canal só aceitam agente e time. O integrador que dispara um run longo precisa ficar perguntando se terminou.

## Decisão

**Workflow entra nos dois.** A integração e o canal aceitam workflow publicado. No canal, workflow com revisão humana é aceito: a pessoa recebe um aviso de que a resposta depende de uma conferência, e a resposta sai quando a decisão chegar. Workflow com ferramenta sob confirmação segue recusado, como hoje.

**Webhook de saída por integração.** URL e segredo próprios, com a mesma assinatura HMAC, conferência de endereço e entrega com novas tentativas dos webhooks da suíte (ADR-0018). Eventos: run terminou, run pausou para aprovação, conversa passou para atendente. O corpo leva ids e situação, sem o conteúdo da conversa.

**Kit do integrador.** Exemplos em curl, Python e JavaScript montados com o endereço da instância e o config escolhido, e um "testar agora" que chama a API com uma credencial de 5 minutos.

## Alternativas descartadas

- **Mandar a resposta no webhook:** conteúdo de conversa num endereço de terceiro por padrão. Quem precisa busca pelo id com a própria credencial.
- **SDK publicado:** mais um pacote para manter; a API cabe em três chamadas.

## Consequências

- Depende da correção do comportamento de erro dentro dos contêineres de workflow (Fase 60).
- Revisa o ADR-0022 onde dizia que token não vale para workflow.
