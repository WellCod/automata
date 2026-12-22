# ADR-0063 — Simulador e modo observação dos guardrails

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Ajustar uma regra hoje é ligar e esperar alguém reclamar do bloqueio indevido.

## Decisão

**Simulador.** Uma rota recebe um texto, o ponto de entrada (mensagem, resultado de ferramenta ou resposta) e a versão ou o rascunho, e devolve cada regra com o resultado e o trecho. Não grava o texto nem chama o agente. O classificador só roda se a pessoa pedir, porque custa.

**Modo observação por regra.** Em `observe`, a regra examina e registra o que faria, e o run segue. O registro fica no run com o mesmo formato do bloqueio e aparece separado nos números. O piso da instância (ADR-0034) nunca fica em observação por escolha do agente.

**Revisão de bloqueios.** Quem edita marca um bloqueio como certo ou indevido, e o indevido vira caso de teste.

## Alternativas descartadas

- **Observação para o agente inteiro:** desligaria a proteção de dado pessoal junto.
- **Reprocessar conversas antigas:** custo e dado pessoal lido de novo; o simulador cobre o exame pontual.

## Consequências

- Máscara de dado pessoal não tem modo observação: observar seria mandar o dado ao modelo.
