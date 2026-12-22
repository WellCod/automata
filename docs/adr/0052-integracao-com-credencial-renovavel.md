# ADR-0052 — Integração estável com credencial renovável

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

O token de integração é um JWT com validade de até 90 dias, e o `sub` leva o id do próprio token (`integration:<id>`). Esse id é a identidade: memória, sessões, orçamento e dados do titular dependem dele. Emitir um token novo cria outra identidade, e os usuários finais recomeçam do zero.

## Decisão

**A integração vira o cadastro, e o token, uma credencial dela.** Tabela `integration` com nome, configs liberados e permissões. Cada credencial tem `jti`, validade e situação, e aponta para a integração. O `sub` continua `integration:<id>`, agora com o id da integração.

**Migração sem perda.** Cada token existente vira uma integração com o mesmo id, então memória, sessões e orçamento continuam ligados. Tokens já emitidos seguem valendo até vencer.

**Renovar com sobreposição.** "Renovar" emite outra credencial da mesma integração. A anterior vale por mais um prazo escolhido (padrão 7 dias, mínimo zero) e depois é revogada. No máximo duas ativas.

**Aviso de vencimento.** Evento nos destinos de aviso 14, 7 e 1 dia antes, só quando não há credencial mais nova.

## Alternativas descartadas

- **Token sem validade:** vazou, vale para sempre.
- **Refresh token OAuth:** já existe para clientes MCP (ADR-0009), mas pede fluxo e armazenamento do lado do integrador, que em geral tem um servidor com uma variável de ambiente.
- **Copiar os dados para a identidade nova a cada emissão:** caro, e falha no meio deixa dois donos.

## Consequências

- Migration com dados; reversível, porque os ids não mudam.
- Mudar os configs liberados passa a valer para a integração, sem emitir de novo.
- Revogar a integração revoga todas as credenciais dela.
