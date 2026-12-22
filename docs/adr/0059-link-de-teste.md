# ADR-0059 — Link de teste compartilhável

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Na homologação, o cliente precisa experimentar o agente antes de existir uma conta para cada pessoa.

## Decisão

**Link com validade.** O owner ou editor cria um link para uma versão específica (publicada ou rascunho), com validade de até 30 dias, limite de mensagens e de custo, e senha opcional. Só o hash do segredo fica guardado. A página pública mostra o chat, avisa que é um teste e que a conversa será lida, e deixa comentar cada resposta.

**Identidade própria.** Cada visitante roda como `share:<link>:<visitante>`, sem memória do usuário, sem ferramenta sob confirmação e com os guardrails da versão. As execuções ficam marcadas como teste, fora dos números das conversas.

**Comentário vira trabalho.** Os comentários aparecem no agente e viram caso de teste pelo caminho que já existe.

## Alternativas descartadas

- **Conta provisória para cada pessoa:** gasta assento e mostra o painel.
- **Link que segue a vigente:** o cliente aprovaria uma versão e testaria outra.

## Consequências

- Rota pública nova, com limite por IP e por link e a página fora de buscadores.
- Ferramenta que escreve em sistema real roda de verdade: a tela de criação lista quais são e pede confirmação.
