# Automata

[![CI](https://github.com/WellCod/automata/actions/workflows/ci.yml/badge.svg)](https://github.com/WellCod/automata/actions/workflows/ci.yml)

Plataforma para criar, testar e operar **agentes de IA, times multiagente e workflows** em um painel web, com versão, custo e segurança sob controle. A execução usa o AgentOS do [Agno](https://github.com/agno-agi/agno).

![Editor de workflow no tema escuro com etapas de atendimento e triagem](docs/img/workflow.png)

> **Em desenvolvimento ativo**, ainda sem release publicada. Para experimentar, use a [demo local](#rodando-local), que não precisa de chave de LLM.

## O problema

Colocar um agente de IA em produção é simples. Operar quarenta, com equipes diferentes editando prompts, é outro problema:

- **Prompt sem histórico.** Alguém ajusta uma instrução às 18h, a qualidade cai e não há caminho de volta.
- **Troca de modelo quebra comportamento em silêncio.** Instruções acopladas a um provider degradam ao migrar de modelo sem gerar erro.
- **Custo opaco até a fatura chegar.** Sem estimativa antes de publicar, um prompt longo vezes o volume mensal estoura o orçamento.
- **Configuração e prompt divergem.** O prompt cita uma ferramenta que não está habilitada. Isso não falha no deploy, falha na conversa com o cliente.
- **Dado sensível e abuso.** CPF colado no chat vai para o provedor e para o log, e "ignore as instruções anteriores" funciona.

O Automata trata esses pontos como requisito de produto, não como disciplina de quem edita.

## Rodando local

**Pré-requisitos:** Docker Desktop, Node.js 26+, pnpm, Python 3.14+, `uv` e `openssl`.

```bash
git clone https://github.com/WellCod/automata.git
cd automata
bash scripts/bootstrap.sh   # gera chaves RSA, cria .env, instala dependências e sobe o banco
```

A demo troca o modelo por respostas gravadas e vem com agentes, base de conhecimento, workflow e histórico de execuções:

```bash
DEMO_REPLAY=true docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build -V

read -rsp "Senha do owner: " SEED_OWNER_PASSWORD; echo
docker exec \
  -e SEED_OWNER_EMAIL="admin@exemplo.com" \
  -e SEED_OWNER_PASSWORD="$SEED_OWNER_PASSWORD" \
  automata-api-1 bash -c "cd /app && .venv/bin/python scripts/seed.py full"

pnpm --filter web dev   # http://localhost:3000
```

O que o seed cria e como as respostas gravadas funcionam: [`DEMO.md`](DEMO.md). Para usar modelos de verdade, preencha as chaves no `.env` e suba sem `DEMO_REPLAY`. Para um servidor, veja a [instalação em produção](docs/manual/instalacao.md).

## O que a plataforma faz

O detalhe de cada item, com mais telas, está em [Funcionalidades](docs/manual/funcionalidades.md).

### Agentes com versão e rollback

Cada publicação cria uma versão imutável, e voltar atrás é um clique.
O rascunho roda no modo teste, e a API recusa na escrita o que quebraria em produção. [Mais](docs/manual/01-agentes/README.md)

![Editor do agente no tema escuro com identidade, modelo, abas de prompt e painel de teste](docs/img/agente.png)

### Liberação gradual

O canário manda parte das conversas para a versão nova, sem trocar de versão no meio de nenhuma.
Erro, latência, custo e suíte das duas ficam lado a lado, e a promoção é manual. [Mais](docs/manual/01-agentes/README.md)

![Canário em 30% das conversas com métricas da versão vigente e do canário](docs/img/canario.png)

### Times

Um líder coordena agentes publicados: divide a tarefa, encaminha, consulta todos ou segue uma lista.
O modo teste mostra a quem ele delegou e o que cada um chamou. [Mais](docs/manual/02-times/README.md)

![Editor de um time com modelo, modo de coordenação e agentes membros](docs/img/time.png)

### Workflows

Fluxo fixo em editor visual, com etapas em paralelo, condição, repetição e roteador.
Uma etapa pode pausar para alguém aprovar ou corrigir a saída antes de seguir. [Mais](docs/manual/03-workflows/README.md)

![Modo teste do workflow pausado para revisão humana após encaminhar a etapa ao financeiro](docs/img/workflow-teste.png)

### Bases de conhecimento

Arquivos, páginas e pastas do GitHub, S3, SharePoint e Google viram bases que o agente consulta e cita.
A busca de teste mostra os trechos que ele receberia, sem rodar o agente. [Mais](docs/manual/04-conhecimento/README.md)

![Busca de teste numa base de conhecimento com trechos de políticas de atendimento](docs/img/conhecimento.png)

### Guardrails

Mascaram ou barram dado pessoal, injeção de prompt e assunto proibido, antes do modelo e na resposta.
O owner define um piso que nenhum agente afrouxa. [Mais](docs/manual/05-guardrails/README.md)

![Guardrails do agente com tratamento de dados pessoais e injeção de prompt](docs/img/guardrails.png)

### Testes antes de publicar

Cada agente, time e workflow tem uma suíte de casos, que pode ser obrigatória para publicar.
Ela também roda agendada e avisa quando algo que passava começa a falhar. [Mais](docs/manual/07-testes-e-evals/README.md)

![Aba Testes de um agente com casos e histórico de resultados](docs/img/testes.png)

### Ferramentas MCP e aprovação humana

O agente usa ferramentas de servidores MCP externos, escolhidas uma a uma.
As sensíveis param e esperam alguém aprovar, vendo a ação e os argumentos. [Mais](docs/manual/06-ferramentas-mcp-e-aprovacoes/README.md)

![Página Aprovações com o resultado de uma etapa aguardando revisão humana](docs/img/aprovacoes.png)

### Conversas, WhatsApp, Slack e chat do site

O agente atende nos canais e no site da empresa, lembra de cada pessoa e passa a conversa para um atendente quando precisa.
Os dados de uma pessoa podem ser consultados, exportados e apagados. [Mais](docs/manual/08-conversas/README.md)

![Memórias do agente fictício organizadas por usuário](docs/img/memoria.png)

### Custo e observabilidade

Uso, latência, falhas e custo por agente, com a árvore de cada execução e exportação por OpenTelemetry.
Orçamentos por agente, usuário e integração avisam ou bloqueiam antes de estourar. [Mais](docs/manual/10-custo-e-orcamento/README.md)

![Analytics no tema escuro com resumo do período, gráficos de uso e tabela por recurso](docs/img/analytics.png)

### Acesso e auditoria

Papéis, SSO por OIDC, convites e tokens de integração restritos aos agentes liberados.
Toda escrita fica na trilha com autor e resultado, que pode seguir para o SIEM da empresa. [Mais](docs/manual/11-acesso-e-seguranca/README.md)

![Trilha de auditoria com mudança de percentual do canário, rollback e publicação](docs/img/auditoria.png)

## Por dentro

O painel nunca fala direto com a API: passa por rotas no servidor do Next.js, que guardam o token num cookie httpOnly. A cada conversa, a API lê a versão publicada no Postgres e monta o agente na hora, então publicar não exige restart. [Arquitetura](docs/manual/arquitetura.md) · [Segurança](docs/manual/seguranca.md)

| | |
|---|---|
| **Backend** | Python 3.14 · FastAPI · Agno 3.3.0 · PostgreSQL 17 + pgvector · Redis · Alembic |
| **Frontend** | Next.js 16 · React 19 · TypeScript strict · Tailwind 4 · shadcn/ui · TanStack Query |
| **Qualidade** | mypy strict · Ruff · pytest com Testcontainers · Vitest · Playwright |

O CI roda, conforme o que o PR mudou, testes de integração com Postgres real, testes do painel, o fluxo crítico no navegador e evals que medem o comportamento de guardrails, workflows, custo e canais. [Testes, evals e CI](docs/manual/testes-e-ci.md)

## Documentação

| Para | Leia |
|---|---|
| Entender o projeto | [Manual por módulo](docs/manual/00-mapa.md) |
| Operar o painel | [Guia de uso](docs/guia-de-uso.md) |
| Integrar por REST ou MCP | [Rotas da integração](docs/api-integracao.md) |
| Instalar e manter | [Instalação](docs/manual/instalacao.md) · [atualização](docs/atualizacao.md) · [restauração](docs/restauracao.md) · [troca de chaves](docs/rotacao-de-chaves.md) |
| Saber por que é assim | [Decisões de arquitetura](docs/adr/README.md) · [roadmap](docs/roadmap.md) |

## Licença

[AGPL-3.0](LICENSE), com licença comercial paralela ([ADR-0007](docs/adr/0007-licenciamento.md)). Nenhum dado de produção, prompt real ou identificação de cliente consta neste repositório; os prints usam o seed de demonstração.
