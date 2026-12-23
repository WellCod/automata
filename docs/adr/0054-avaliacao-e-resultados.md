# ADR-0054 — Avaliação das respostas e página de resultados

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Hoje dá para saber quanto custou e quanto demorou uma resposta, não se ela foi boa. Quem ajusta o agente depende de ler conversas, e quem paga não vê resultado.

## Decisão

**Bom ou ruim, com motivo opcional.** Avaliação por run em `run_feedback` (nota, motivo, comentário curto mascarado, origem). Uma por run e pessoa; mandar de novo troca. Entra pelo painel, por `POST /api/v1/runs/{run_id}/feedback` com token de integração, e no canal pela reação ou pelo botão que o provedor oferece.

**Avaliação ruim vira caso de teste** pelo caminho que já existe a partir de um run (ADR-0016).

**Conversa inteira.** Uma visão por sessão com os turnos, as execuções, a versão, o custo e a avaliação, com as mesmas regras de quem pode ler conteúdo.

**Lacunas da base.** A tool de busca grava a pergunta mascarada quando nada relevante volta, agrupada por texto parecido, para o curador saber o que falta. Cada resposta com fonte grava o `content_hash` do documento usado.

**Página de resultados.** Volume, conversas resolvidas sem atendente, custo por conversa, satisfação e temas, por período, com exportação em CSV. Só números agregados.

## Detalhes da implementação

- **Reação no canal:** 👍 e 👎, só de quem fez a pergunta. O botão do provedor não foi usado: a reação existe nos dois canais e não acrescenta mensagem à conversa.
- **"Nada relevante"** exige os dois sinais, semelhança abaixo do piso do embedder e termos da pergunta ausentes. Erro da busca não conta.
- **"Texto parecido"** é o mesmo conjunto de termos normalizados, sem modelo nem embedding.
- **"Temas"** são as bases de conhecimento usadas nas respostas, com as perguntas sem resposta de cada uma. Classificar por modelo custaria por conversa.
- **Taxa** só com pelo menos 10 casos; abaixo disso, a contagem.
- **Satisfação** conta só quem teve a conversa; a revisão da equipe aparece à parte.

## Alternativas descartadas

- **Nota de 1 a 5:** pouca gente responde, e a média diz menos que a taxa de ruins com motivo.
- **Satisfação estimada por modelo:** custa por conversa e não é o que o cliente disse.

## Consequências

- O comentário é dado pessoal: entra na retenção, na exportação e na exclusão do titular.
- "Resolvida sem atendente" só vale para canal, onde existe passagem para atendente.
