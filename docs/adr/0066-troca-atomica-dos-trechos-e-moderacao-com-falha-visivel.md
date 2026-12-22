# ADR-0066 — Troca atômica dos trechos e moderação com falha visível

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Atualizar um documento apagava os trechos antigos antes de ter os novos: uma falha do embedder deixava a base sem o conteúdo, e um job repetido o duplicava. O evento da origem que chegava durante uma sincronização se perdia. Nos guardrails, a moderação fora do ar deixava a mensagem passar sem registro, e expressões comuns do atendimento, como "plano sem restrições", bloqueavam cliente legítimo.

## Decisão

**Trechos trocados de uma vez.** A ingestão calcula todos os vetores antes de escrever e troca os trechos numa transação só. Se a atualização falha, o documento continua `completed` com o conteúdo anterior, e o motivo aparece na tela. A versão do arquivo na origem só é gravada quando a indexação termina.

**Evento durante a sincronização pede outra rodada.** Ele antecipa a próxima sincronização, que começa quando a atual termina. O reprocessamento só apaga documento que sumiu da origem quando a listagem veio completa.

**Moderação escolhe o que fazer na falha.** `moderation_on_failure` é `allow` (padrão) ou `block`, como no classificador, com prazo de 10 segundos e registro no log. No piso da instância, `block` vence.

**Injeção pelo contexto da frase.** "Sem restrições" e "modo desenvolvedor" só contam quando dirigidos ao assistente. As outras expressões continuam literais.

**Resultado de tool perde o registro, não a lista.** Num JSON com lista de registros, sai só o que tem instrução embutida. Texto corrido e objeto único continuam saindo inteiros, porque a ordem pode seguir na linha seguinte.

## Alternativas descartadas

- **Marcar o documento como falho e servir os trechos antigos:** a busca filtra por estado, e o conteúdo válido sumiria.
- **Bloquear por padrão quando a moderação falha:** mudaria o atendimento de quem já usa, e uma chave vencida pararia o agente.
- **Tirar as duas expressões da lista:** são ataques conhecidos quando dirigidos ao assistente.

## Consequências

- O vetor de um documento grande fica na memória até a troca.
- Uma formulação de ataque que nenhum padrão prevê passa pela regra de termos e depende do classificador.
