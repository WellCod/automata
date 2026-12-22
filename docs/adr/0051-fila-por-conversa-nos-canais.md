# ADR-0051 — Fila por conversa e teto de respostas nos canais

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

O webhook do canal responde 200 e trata a mensagem numa tarefa do processo (ADR-0044). Mensagens seguidas da mesma pessoa rodam em paralelo na mesma sessão, e cada resposta em andamento segura uma conexão extra do Postgres para o lock. Falta também um limite de respostas simultâneas na instância.

## Decisão

**Gravar antes do 200.** O webhook confere a assinatura, grava a mensagem (dedupe pelo id do provedor) e só então responde. A tabela de mensagens é a fila: não entra um segundo mecanismo.

**Uma conversa, uma resposta por vez.** O trabalhador reivindica a conversa, não a mensagem, com `FOR UPDATE SKIP LOCKED` numa transação curta e um prazo renovado por batimento, como os jobs de ingestão (ADR-0039). Nenhuma conexão fica presa durante o run. Mensagens que chegaram juntas viram um turno só, na ordem de chegada.

**Teto global.** `CHANNEL_MAX_CONCURRENT` (padrão 8 por processo) limita as respostas em andamento. O excesso espera na fila.

**Comandos passam na frente.** "Sair" e o pedido de atendente são tratados na entrada, antes do limite de mensagens e da fila, e valem mesmo com um run em andamento, cuja resposta é descartada. O aviso de que é IA sai na primeira resposta ao contato, seja ela qual for.

**O agente sabe o que o atendente disse.** Ao devolver a conversa, as mensagens do atendente entram no contexto do próximo run, marcadas como fala humana.

## Alternativas descartadas

- **Redis como fila:** ele é opcional na instância, e o Postgres já resolve no volume esperado.
- **Lock por conversa segurando conexão:** é o que esgota o banco numa rajada.
- **Responder cada mensagem em ordem:** três mensagens curtas seguidas pedem uma resposta, não três.

## Consequências

- Resposta com alguns segundos de espera quando a pessoa ainda está digitando em partes.
- Mensagem recebida e não tratada sobrevive a uma queda da API.
- Muda o ADR-0044 no ponto em que o tratamento acontecia fora do banco.
