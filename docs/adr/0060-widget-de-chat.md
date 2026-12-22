# ADR-0060 — Widget de chat para o site do cliente

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Quem compra atendimento quer o agente no próprio site, sem construir a interface.

## Decisão

**Um canal do tipo `web`.** Usa o que o canal já tem (ADR-0044): fila por conversa, passagem para atendente, aviso de que é IA, retenção e titular. O site inclui um script pequeno que abre um `iframe` servido pelo painel. O conteúdo do chat nunca roda dentro da página do cliente.

**Sem segredo no navegador.** O script leva só o id público do canal. A API confere a origem numa lista do canal e emite uma sessão curta de visitante, presa ao canal, com limite por IP e por visitante. Só esse `iframe` sai da regra que proíbe o painel dentro de outra página, e só para as origens da lista.

**Identificar quem já fez login no site** é opcional: o servidor do cliente assina o id do usuário com HMAC, e só então o visitante ganha memória e histórico entre aparelhos.

## Alternativas descartadas

- **Script que desenha o chat na própria página:** conflito de estilo e conteúdo do modelo dentro do site do cliente.
- **Token de integração no navegador:** qualquer visitante o copiaria.

## Consequências

- A lista de origens protege contra uso em outro site por navegador, não contra um cliente HTTP forjado: por isso os limites e o teto de custo do canal são obrigatórios.
