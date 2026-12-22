# ADR-0064 — Suíte com ferramenta simulada, vários modelos e repetição do juiz

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

A suíte executa as ferramentas de verdade, inclusive na agenda. Comparar modelos exige um rascunho por modelo, e um juiz com nota instável derruba a publicação por acaso.

## Decisão

**Resposta simulada por caso.** O caso pode fixar a resposta de cada ferramenta MCP pelo nome. A chamada passa pelos mesmos ganchos e checagens, e só o servidor não é chamado. A suíte diz quantas ferramentas reais vai executar e, na agenda, exige que o owner aceite isso quando alguma não for só de leitura.

**A mesma suíte em até 4 modelos**, numa comparação com acerto, custo e tempo por modelo. Não muda o rascunho e não conta para a trava de publicação.

**Repetição do juiz.** O caso com juiz pode rodar de 1 a 5 vezes e passa por maioria; as notas de cada vez ficam no resultado.

## Alternativas descartadas

- **Servidor MCP falso geral:** a resposta certa depende do caso.
- **Gravar e repetir respostas reais:** guardaria dado de produção na suíte.

## Consequências

- A trava passa a comparar também a data da última mudança nos casos: suíte verde de antes da mudança não libera.
