# ADR-0065 — Orçamento por usuário final e por workflow, e alertas com limite próprio

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

O orçamento por chamador para na integração: um usuário final sozinho gasta o de todos. Workflow não tem orçamento. O alerta de erro tem limites fixos, e a latência não tem alerta.

## Decisão

**Usuário final e remetente.** A integração e o canal ganham um teto mensal por pessoa, um valor só para todas, conferido junto com os outros antes do run. Os tetos são cumulativos.

**Workflow** ganha orçamento próprio, somado das etapas e conferido antes do início e antes de cada etapa. Estourou no meio, o fluxo para com o motivo gravado.

**Alertas.** O owner escolhe, por instância e com exceção por agente, a taxa de erro, o p95 de latência, o mínimo de execuções e a janela. Os valores atuais viram o padrão.

**O que cada parte gastou.** O run do time guarda o consumo por membro, e o painel mostra a tabela de preços em uso com os modelos sem preço.

## Alternativas descartadas

- **Um orçamento cadastrado por pessoa:** não escala para usuário final anônimo.
- **Alerta por desvio estatístico:** pede volume que a maioria das instâncias não tem.

## Consequências

- Revisa o ADR-0021 e o ADR-0031 onde diziam que workflow não tem orçamento.
- O limite por pessoa depende de o integrador mandar o mesmo `end_user`.
