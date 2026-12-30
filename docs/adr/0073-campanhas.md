# ADR-0073 — Campanhas com consentimento, ritmo, teto e resposta no agente

**Status:** Proposto
**Data:** 2026-12-28

## Contexto

O envio de modelo de mensagem é de um para um, pelo atendente (ADR-0061). Enviar para uma lista traz riscos que o envio único não tem: repetir mensagem para milhares, gastar sem limite e ter o número bloqueado.

Limites da Meta em 2026-12-28: conta nova envia a 250 pessoas por 24 horas, somando todos os números da empresa; os degraus seguintes são 2.000, 10.000, 100 mil e sem limite. O padrão é de 80 mensagens por segundo por número. O envio de marketing pela Cloud API **acaba em 2027-10-13**, e conta criada a partir de 2027-04-13 já nasce sem ele: o substituto é a API de mensagens de marketing da própria Meta.

## Decisão

**Campanha** é modelo aprovado, público, agendamento, ritmo, teto e quem atende a resposta. Congela o público ao começar: quem sair depois não recebe, quem entrar depois também não.

**Uma linha por destinatário, no Postgres.** A linha vira `sending` antes da chamada e `sent` depois. Envio sem confirmação fica `unknown` e **não é repetido**: perder uma mensagem é melhor do que mandar duas. Só a recusa clara e passageira, como limite de ritmo, volta à fila.

**Conferência na hora de enviar, não só ao montar a lista:** aceite, supressão, janela de horário, teto de gasto, limite da Meta e estado da campanha.

**Worker separado,** no molde do `ingest-worker`, para a campanha não disputar com a conversa. O ritmo por número deixa folga para as respostas do atendimento.

**Freios automáticos.** Pausa com taxa de falha ou de saída acima do limite, número com qualidade baixa ou teto atingido. Quem retoma é uma pessoa.

**Começo em três passos.** Envio para a lista de teste; tela com quantidade, custo estimado e motivos de quem ficou de fora; confirmação digitando a quantidade. Acima do número que o owner define, outra pessoa aprova.

**A resposta entra na conversa** com a marca da campanha, e o agente recebe o texto que a pessoa recebeu. O agente continua sem poder iniciar conversa nem campanha.

**Dois envios de marketing atrás da mesma função:** Cloud API agora, API de mensagens de marketing depois. A troca é configuração do canal.

## Alternativas descartadas

- **Repetir o que não confirmou:** duplica mensagem paga e irrita quem recebeu.
- **Redis ou broker para a fila:** o volume cabe no Postgres, que já tem a trava e a retomada.
- **Teste A/B e otimização por IA na primeira versão:** só depois de medir o básico.

## Consequências

- O estado de cada destinatário depende dos webhooks de status: entregue e lido podem nunca chegar, e a tela diz isso.
- Migrar para a API de marketing tem data. A Fase 71 confere a disponibilidade no Brasil antes de escrever o envio.

## O que me faria reverter

Fila no Postgres sem sustentar 80 envios por segundo com 100 mil destinatários no provedor simulado.
