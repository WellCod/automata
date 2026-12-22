# ADR-0056 — Trilha de auditoria mantém o autor enquanto a conta existe

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

O ADR-0041 troca o autor da trilha por pseudônimo quando os dados do titular são apagados. Desde o ADR-0036 o próprio usuário do painel pode pedir isso, com a conta ativa e em uso. A trilha também precisa registrar o endereço de quem chamou, não o do proxy do painel.

## Decisão

**Conta ativa não perde o autor.** A exclusão pedida para quem tem conta ativa no painel apaga conversas, memórias e o resto, e mantém o autor nas linhas da trilha. A tela diz isso antes de confirmar. O pseudônimo entra quando a conta é removida, ou no pedido feito depois disso.

**Base para guardar:** registro de operação e segurança, com o prazo de `AUDIT_RETENTION_DAYS`. Zero passa a significar "sem limite", igual às outras retenções, e não "apagar tudo".

**Endereço real.** O BFF repassa o IP que ele já apura do cabeçalho confiável, num cabeçalho que a API só aceita vindo de `TRUSTED_PROXIES`.

## Alternativas descartadas

- **Impedir a exclusão enquanto a conta existe:** o titular tem direito sobre as conversas e memórias dele.
- **Guardar o autor cifrado e destruir a chave na exclusão:** resolve menos do que parece, porque quem opera a instância tem a chave até lá.

## Consequências

- Revisa o ADR-0041 e o ADR-0036 nesse ponto.
- O texto para o titular e a minuta de privacidade mencionam o prazo da trilha.
