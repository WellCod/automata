# ADR-0069 — Conversas em qualquer canal: direção, limites e API oficial da Meta

**Status:** Proposto
**Data:** 2026-12-28

## Contexto

O Automata gerencia agentes e já conversa por WhatsApp, Slack e chat do site, com passagem para uma pessoa (ADR-0044, ADR-0060, ADR-0061). Falta o que faz disso um atendimento completo: filas de pessoas, cadastro de contatos, campanhas, e-mail, SMS, RCS e voz. Juntar tudo sem critério transformaria o projeto num disparador de mensagens com um agente ao lado.

O projeto é de estudo, sem cliente. O critério é o que ensina mais e aproveita o que existe.

## Decisão

**Uma frase decide o que entra:** agentes de IA que conversam com clientes em qualquer canal, com controle e supervisão humana.

- Campanha entra porque a resposta da pessoa cai no agente. Disparo sem conversa não é objetivo.
- Canal novo entra por provedor. O Automata não vira operadora nem servidor de e-mail.
- Continua uma instância por cliente (ADR-0003). Volume de grande disparador fica fora.

**WhatsApp só pela API oficial.** Cloud API da Meta, direto pelo app criado no Meta for Developers. Nada de biblioteca que imita o WhatsApp Web, nem de intermediário no caminho. Vale para conversa, modelo de mensagem, campanha e ligação.

**Tudo é opcional.** Sem canal, campanha ou voz configurados, os menus não aparecem e nada roda. Quem só gerencia agentes não paga pelo resto.

**Provedor simulado para estudar sem gastar.** Um serviço de desenvolvimento imita a Cloud API e, depois, os outros provedores: aceita envio, devolve entregue, lido e falha, e responde como cliente. O volume das campanhas é medido nele.

## Alternativas descartadas

- **Biblioteca não oficial do WhatsApp (Baileys e parecidas):** viola os termos da Meta, e o número pode ser bloqueado.
- **Provedor intermediário para o WhatsApp:** mais um contrato, mais um custo e outra camada de webhook, sem ganho para uma instância com poucos números.
- **Integrar a um helpdesk pronto em vez de ter filas:** é o melhor caminho para quem já tem um, e o webhook de saída (ADR-0057) serve a isso. Aqui, fazer a fila é parte do aprendizado.
- **Projeto separado para a conversa:** duplicaria login, trilha, orçamento, titular e guardrails.

## Consequências

- O modelo de dados deixa de girar só em torno do agente e passa a ter a pessoa do outro lado (ADR-0072).
- Cada canal traz regra própria de consentimento, custo e entrega, que precisa aparecer na tela.
- Mais superfície pública: cada fase atualiza o `THREAT-MODEL.md`.

## O que me faria reverter

Um cliente real que já use Zendesk, Blip ou Infobip e queira só o agente. Nesse caso a integração vem antes das filas e das campanhas.
