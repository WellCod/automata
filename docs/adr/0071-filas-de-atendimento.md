# ADR-0071 — Filas de atendimento, papel de atendente e prazo de resposta

**Status:** Proposto
**Data:** 2026-12-28

## Contexto

A passagem para uma pessoa põe a conversa numa lista única que owner e editor veem inteira. Com mais de um assunto ou mais de três pessoas, ninguém sabe de quem é a conversa, quem está disponível nem há quanto tempo o cliente espera.

## Decisão

**Fila.** Tem nome, membros, horário de atendimento, prazo de primeira resposta e mensagem de fora do horário. O canal aponta a fila padrão, e a ferramenta de passagem do agente escolhe entre as filas liberadas no canal. Canal sem fila continua como hoje.

**Distribuição.** Cada fila escolhe: a pessoa puxa a próxima, ou o sistema entrega a quem está disponível com menos conversas, até o limite de cada um. A reserva é feita no Postgres com `SKIP LOCKED`, como as outras filas do projeto.

**Presença.** A pessoa se marca como disponível ou em pausa. Sem sinal do painel por 2 minutos, para de receber. As conversas dela só voltam à fila com um gesto dela ou do supervisor, ou quando passa o prazo que a fila define.

**Papel novo, `attendant`.** Vê e responde só as conversas das filas de que participa. Não vê agentes, custo nem configuração. Supervisor não é papel: é uma marca do membro na fila, que deixa ver todas as conversas dela, transferir e tomar.

**Ajuda ao atendente.** Resumo da conversa na passagem, nota interna que nunca sai pelo canal, respostas prontas por fila e sugestão de resposta pedida por botão. A sugestão nunca é enviada sozinha.

**Atualização da tela por consulta periódica.** É o que as outras telas usam.

## Alternativas descartadas

- **Usar o papel de editor:** atendente veria e mudaria os agentes.
- **WebSocket desde já:** o painel passa pelo BFF, e a consulta de poucos segundos atende uma equipe pequena.
- **Regras de roteamento por habilidade:** a escolha do agente mais a fila cobrem o caso.

## Consequências

- Os resultados (ADR-0054) ganham tempo de primeira resposta, tempo de resolução e abandono por fila.
- Medir pessoa exige cuidado: o número por atendente aparece só para ela e para o supervisor da fila.
- O atendente conta no limite de usuários da instância.

## O que me faria reverter

Atraso percebido com 20 atendentes na mesma instância leva à troca da consulta por eventos do servidor.
