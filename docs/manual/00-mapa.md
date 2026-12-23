---
tags: [mapa, visão-geral]
---

# Mapa do Automata

Comece por aqui. Esta página diz o que o Automata é, quais são as partes dele e em que ordem ler o resto do manual.

## Em uma frase

O Automata é uma plataforma para colocar agentes de IA em produção sem que cada mudança de prompt vire um risco: quem não programa cria, testa e publica agentes, e a plataforma guarda versões, mede custo, barra o que é perigoso e registra quem fez o quê.

## O problema que ele resolve

Colocar **um** agente no ar é fácil. Operar **dezenas**, com pessoas diferentes mexendo em prompts, não é:

- alguém muda uma instrução às 18h, a qualidade cai e não há como voltar;
- trocar de modelo quebra o comportamento sem gerar erro;
- o custo só aparece quando a fatura chega;
- o prompt cita uma ferramenta que não está ligada, e isso só falha na conversa com o cliente;
- CPF colado no chat vai para o provedor e para o log, e "ignore as instruções anteriores" funciona.

O Automata trata cada um desses pontos como funcionalidade do produto, e não como disciplina que depende de quem edita.

## As peças, de fora para dentro

```mermaid
flowchart LR
    P["Painel<br/>(Next.js)"] --> B["BFF<br/>rotas do painel no servidor"]
    B --> R["Rotas próprias<br/>/api/v1"]
    B --> OS["AgentOS (Agno)<br/>executa agentes, times e workflows"]
    R --> DB[("Postgres<br/>configs, versões, runs, consumo")]
    OS --> F["Factory<br/>monta o agente a cada request"]
    F --> LLM["Provedores<br/>Anthropic, OpenAI"]
    F --> DB
```

- **Painel**: o que as pessoas usam. Nunca fala direto com a API: passa pelo BFF, que guarda o token num cookie.
- **Rotas próprias (`/api/v1`)**: tudo que o Automata acrescenta — configuração, versões, métricas, bases, usuários.
- **AgentOS**: o runtime do [Agno](https://github.com/agno-agi/agno), que executa as conversas. O Automata não modifica as rotas dele; só registra nelas o que foi publicado.
- **Factory**: o coração. A cada conversa, lê a versão publicada no banco e monta o agente com modelo, instruções, ferramentas e regras.

## Os módulos

Cada módulo é uma funcionalidade do produto, não uma pasta de código. A ordem é a sugerida para ler: os primeiros são a base dos seguintes.

| # | Módulo | Em uma linha | Estado |
|---|---|---|---|
| 01 | [Agentes](01-agentes/README.md) | Configuração versionada, publicação, rollback, modelos, modo teste e canário | escrito |
| 02 | [Times](02-times/README.md) | Um líder que coordena agentes publicados | escrito |
| 03 | [Workflows](03-workflows/README.md) | Fluxo fixo por etapas, com condição, laço, roteador e revisão humana | escrito |
| 04 | [Conhecimento](04-conhecimento/README.md) | Bases de documentos (RAG), conectores e estratégia de busca | escrito |
| 05 | [Guardrails](05-guardrails/README.md) | O que barra ou mascara antes e depois do modelo | escrito |
| 06 | [Ferramentas MCP e aprovações](06-ferramentas-mcp-e-aprovacoes/README.md) | Ferramentas externas e confirmação humana antes de agir | escrito |
| 07 | [Testes e evals](07-testes-e-evals/README.md) | Suíte de casos por agente, gate de publicação, testes agendados e link de teste para quem não tem conta | escrito |
| 08 | [Conversas](08-conversas/README.md) | Memória da conversa e do usuário, compactação, WhatsApp, Slack, chat do site e atendente | escrito |
| 09 | [Execução e observabilidade](09-execucao-e-observabilidade/README.md) | Runs, fila em background, árvore de execução, traces e analytics | escrito |
| 10 | [Custo e orçamento](10-custo-e-orcamento/README.md) | Preço por modelo, orçamentos, teto por run, conciliação e alertas | escrito |
| 11 | [Acesso e segurança](11-acesso-e-seguranca/README.md) | Login, papéis, SSO, troca de chaves e trilha de auditoria | escrito |
| 12 | [Privacidade e LGPD](12-privacidade-e-lgpd/README.md) | Direitos do titular, retenção e máscara de dados pessoais | escrito |
| 13 | [Integrações](13-integracoes/README.md) | Tokens de integração, API REST e MCP server mode | escrito |
| 14 | [Operação](14-operacao/README.md) | Deploy, backup, migrações, CI e dependências | escrito |
| 15 | [Painel](15-painel/README.md) | Como o front está organizado | escrito |

## Visões que atravessam os módulos

| Página | Para quê |
|---|---|
| [Funcionalidades](funcionalidades.md) | Tudo o que a plataforma faz, em detalhe e com telas |
| [Arquitetura](arquitetura.md) | Como as peças se encaixam e como cada parte funciona por dentro |
| [Segurança](seguranca.md) | O que protege cada parte |
| [Testes, evals e CI](testes-e-ci.md) | O que é testado, quando roda e o que barra um PR |
| [Instalação em produção](instalacao.md) | Compose, TLS, backup e operação por script |

## Como cada módulo está escrito

Todo módulo segue o mesmo roteiro (o modelo está em [_modelo-de-modulo.md](_modelo-de-modulo.md)). As primeiras seções servem para apresentar o projeto a quem não programa; as últimas, para quem vai mexer no código:

1. **O que é** — em linguagem para leigo.
2. **Que problema resolve.**
3. **Como usar** — passo a passo no painel.
4. **Como funciona por dentro** — o caminho do clique até o banco, com diagrama.
5. **Onde está o código.**
6. **Decisões** — com link para os ADRs.
7. **Problemas e bugs que resolvemos** — só os que ensinam algo: sintoma, causa, solução e PR.
8. **Limitações conhecidas.**
9. **Como testar.**

## Glossário rápido

| Termo | O que é |
|---|---|
| **Agente** | Um assistente de IA configurado: modelo, instruções, ferramentas e regras. |
| **Config** | O registro de um agente, time ou workflow no banco. Tem várias versões. |
| **Versão** | Uma foto imutável da configuração. Publicar cria uma versão; nada é sobrescrito. |
| **Rascunho** | A versão em edição, que ainda não atende ninguém. |
| **Vigente** | A versão publicada que está respondendo às conversas. |
| **Rollback** | Voltar a vigente para uma versão anterior. É só mover um ponteiro. |
| **Run** | Uma execução: uma mensagem do usuário e a resposta, com tokens, custo e duração. |
| **Factory** | O código que monta o agente a cada run, a partir da versão vigente. |
| **Guardrail** | Regra que barra ou mascara algo antes ou depois do modelo. |
| **Replay** | Modo de demonstração: respostas gravadas no lugar do modelo, sem chave de LLM. |
| **ADR** | Architecture Decision Record: o registro de uma decisão, com as alternativas descartadas. |
| **Fase** | Um bloco de trabalho do roadmap (o roadmap chega à Fase 55). |

## Outras fontes, e quando usar cada uma

| Arquivo | Para quê |
|---|---|
| [`README.md`](../../README.md) | A vitrine: o problema, como rodar e cada funcionalidade em duas linhas. |
| [`api/README.md`](../../api/README.md) | Referência técnica densa da API, opção por opção. |
| [`docs/adr/`](../adr/README.md) | Por que cada decisão foi tomada. |
| [`docs/roadmap.md`](../roadmap.md) | A história por fase: auditorias, achados e critérios de aceite. |
| [`docs/guia-de-uso.md`](../guia-de-uso.md) | Guia curto para quem opera o painel. |
| [`docs/api-integracao.md`](../api-integracao.md) | Para quem integra um sistema ao Automata. |
| [`DEMO.md`](../../DEMO.md) | Rodar a demonstração sem chave de LLM. |

Este manual não substitui esses arquivos: organiza o mesmo conhecimento por assunto e aponta para eles.

## Ler e editar no Obsidian (opcional)

O manual é Markdown comum: o GitHub e o VS Code mostram tudo, e ninguém precisa do Obsidian. Quem quiser o grafo de ligações e os backlinks:

1. No Obsidian, **Open folder as vault** e escolha a pasta `docs/` do repositório (assim os ADRs e o roadmap entram no grafo junto com o manual).
2. Em **Settings → Files and links**, deixe:
   - **Use [[Wikilinks]]**: desligado — os links ficam `[texto](arquivo.md)`, que funcionam no GitHub;
   - **New link format**: *Relative path to file*;
   - **Default location for new attachments**: *In the folder specified below* → `img`.
3. Edite como código: branch, commit e PR.

A pasta `.obsidian/` que ele cria guarda o layout e os plugins de cada pessoa e está no `.gitignore`.

## Rodar local

```bash
bash scripts/bootstrap.sh                                            # chaves, .env, dependências e banco
docker compose -f docker-compose.yml -f docker-compose.dev.yml up    # API em :8000, migrations no boot
pnpm --filter web dev                                                # painel em :3000
```

A porta 8000 só é publicada pelo override de dev. Em produção, a API fica na rede do compose e o painel fala com ela por `http://api:8000`. Depois de um `git pull` que mexa em `api/uv.lock`, recrie a API com `--build -V`. Sem o `-V`, o volume anônimo do venv mantém as dependências antigas.

Sem chave de LLM, ligue o modo replay e rode o seed da demo: o passo a passo está no [`DEMO.md`](../../DEMO.md).
