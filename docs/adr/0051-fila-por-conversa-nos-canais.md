# ADR-0051 — Fila por conversa e teto de respostas nos canais

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

O webhook do canal responde 200 e trata a mensagem numa tarefa do processo (ADR-0044). Mensagens seguidas da mesma pessoa rodam em paralelo na mesma sessão, e cada resposta em andamento segura uma conexão extra do Postgres para o lock. Falta também um limite de respostas simultâneas na instância.

## Decisão

**Gravar antes do 200.** O webhook confere a assinatura, grava a mensagem (dedupe pelo id do provedor) e só então responde. A tabela de mensagens é a fila: não entra um segundo mecanismo.

**Uma conversa, uma resposta por vez.** A resposta reserva a conversa, não só a mensagem, com a trava de sessão do Postgres que já protegia a mensagem. Quem não consegue a reserva sai: quem está com ela confere a fila de novo ao terminar. Mensagens que chegaram juntas viram um turno só, na ordem de chegada.

**Teto global.** `CHANNEL_MAX_CONCURRENT` (padrão 8 por processo) limita as respostas em andamento e, com elas, as conexões extras com o banco. O excesso espera na fila.

**Parte de cada canal** (revisão de 2026-12-29). Um canal sozinho ocupa no máximo três quartos das vagas, e a espera pela parte dele não segura a vaga de todos. Sem isso, conversas longas num canal paravam os outros. O canal único de uma instância também fica com três quartos: quem quiser as 8 aumenta `CHANNEL_MAX_CONCURRENT`.

**Comandos passam na frente.** "Sair" e o pedido de atendente são tratados na entrada, antes do limite de mensagens e da fila, e valem mesmo com um run em andamento, cuja resposta é descartada. O aviso de que é IA sai na primeira resposta ao contato, seja ela qual for.

**Pedido repetido espera** (revisão de 2026-12-30). Cada pessoa tem até 5 pedidos por hora atendidos na hora. Os seguintes ficam gravados, e a retomada do poller os cumpre em minutos. Descartar não era opção, porque a saída precisa valer sempre; cumprir todos na hora deixava uma pessoa criar pedidos de exclusão sem fim.

**O agente sabe o que o atendente disse.** Ao devolver a conversa, as mensagens do atendente entram no contexto do próximo run, com dado pessoal mascarado e marcadas como fala da equipe. As mensagens do cliente nesse período ficam de fora: vão para o contexto do sistema, e texto de terceiro não deve ganhar peso de instrução.

**Canal parado aparece.** Envio recusado sem nenhum aceito depois aparece na caixa de entrada e gera o aviso `channel.failing`.

## Alternativas descartadas

- **Redis como fila:** ele é opcional na instância, e o Postgres já resolve no volume esperado.
- **Reserva com prazo e batimento, sem conexão presa:** com o teto, a conexão da trava deixa de ser risco. A trava some na hora em que o processo cai, enquanto o prazo faria a conversa esperar o vencimento, e a exclusão do titular já depende dela para saber que o worker saiu.
- **Responder cada mensagem em ordem:** três mensagens curtas seguidas pedem uma resposta, não três.

## Consequências

- Resposta com alguns segundos de espera quando a pessoa ainda está digitando em partes.
- Mensagem recebida e não tratada sobrevive a uma queda da API.
- Muda o ADR-0044 no ponto em que o tratamento acontecia fora do banco.
