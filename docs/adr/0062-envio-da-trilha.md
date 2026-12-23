# ADR-0062 — Envio contínuo da trilha de auditoria

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Cliente corporativo junta as trilhas dos sistemas dele num SIEM. Hoje a saída é um CSV exportado à mão.

## Decisão

**Um destino por instância**, com URL HTTPS e segredo cifrado, assinatura HMAC e conferência de endereço iguais às dos outros webhooks. Lotes em JSON por linha, com o id sequencial do evento.

**Pelo menos uma vez, em ordem.** Um cursor gravado no banco marca o último evento confirmado, e a rodada do poller manda o que falta. Sem fila nova: a trilha já é a fila. Falha repetida avisa nos destinos da instância e aparece na saúde (ADR-0053). A retenção não apaga evento ainda não enviado por até 30 dias.

**Mesmo conteúdo da exportação em CSV**, com as mesmas remoções de segredo.

## Alternativas descartadas

- **Syslog:** sem confirmação de entrega na forma mais comum.
- **Conector por produto de SIEM:** todos aceitam HTTP.

## Consequências

- O destino pode receber o mesmo evento duas vezes e deve descartar pelo id.
