# ADR-0055 — Duplicar, arquivar e levar configuração entre instâncias

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Não há como tirar de circulação um agente sem apagar o histórico, aproveitar um agente pronto como ponto de partida nem levar uma configuração da homologação para a produção.

## Decisão

**Duplicar** cria um config novo com o payload do rascunho (ou da vigente), sem versões, orçamento, canais nem tokens. O nome ganha "(cópia)".

**Arquivar** tira o config das listas, das rotas de run e da contagem do plano, e guarda versões, runs e custos. É recusado enquanto alguém depender dele (time, workflow, canal, integração, aprovação pendente), com a lista de quem. Desarquivar respeita o limite do plano.

**Exportar e importar** usam um JSON com `format_version`, o payload e as dependências por nome (servidores MCP por slug, bases também por slug, membros e etapas aninhados). Segredo, URL de servidor e conteúdo de base nunca saem. A importação mostra antes o que encontrou, o que falta e o que vai criar, e só grava rascunho: publicar continua sendo uma decisão na instância de destino.

**Nota da versão** opcional ao publicar, mostrada na lista de versões e na trilha.

## Alternativas descartadas

- **Apagar de vez:** quebraria custo, trilha e runs antigos.
- **Importar por id:** ids não existem na outra instância.
- **Sincronização automática entre instâncias:** uma credencial de produção dentro da homologação.

## Consequências

- Coluna `archived_at` em `agent_config`; toda listagem passa a filtrar por ela.
- O arquivo exportado leva as instruções do agente: a tela avisa.
