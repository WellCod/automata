# Convenções do Automata para quem contribui

Vale para pessoas e para agentes de código. O que muda o comportamento do produto está em `docs/manual/` (porta de entrada: `docs/manual/00-mapa.md`), as decisões em `docs/adr/` e o plano em `docs/roadmap.md`.

## Idioma

Tudo em português: commits, títulos e descrições de PR, comentários, docstrings, README, manual e ADRs. Nomes de variável, função e arquivo seguem o código existente.

A única exceção são os PRs do dependabot, cujo texto ("bump X from Y to Z") é gerado pelo próprio GitHub.

## Commits

Conventional commits, com escopo e assunto em português:

```
feat(config): adiciona suporte a rollback de versão
fix(linter): corrige falso positivo em guardrails
chore(ci): ajusta filtro de paths no gate job
```

- Assunto em minúscula, sem ponto final, no imperativo ou descrevendo o resultado.
- Escopos usados: `api`, `web`, `infra`, `ci`, `deps`, `dev`, `security`, `adr`, `demo`.
- Corpo só quando o porquê não aparece no diff.
- Sem emoji e sem rodapé de ferramenta (`Co-Authored-By`, "Generated with ...").

## Pull requests

- Branch com prefixo `feat/`, `fix/`, `chore/`, `test/`, `refactor/` ou `docs/`.
- Título no mesmo formato do commit, em português.
- Descrição curta e proporcional ao PR: o que muda e por quê. Link para o ADR quando a decisão já estiver registrada. Sem rodapé de ferramenta.
- Draft enquanto incompleto ou com CI vermelho; com o trabalho pronto e o CI verde, marcar como pronto para revisão.
- PR que contradiz um ADR avisa antes, na descrição.

## Escrita

Direta, sem preâmbulo, como engenheiro anotando para colega. Evitar "vamos", "vale notar que", "em resumo", comentário que repete o código e docstring em função trivial.

## Código claro

- Nomes que dizem o que a coisa é: `published_version`, `pending_tools`, `retry_count`; nunca `s`, `p`, `tmp`, `data2`. Letra só em índice de laço curto e em compreensão de uma linha.
- Função não trivial tem docstring dizendo o que faz e, quando não é óbvio, por quê.
- Bloco que não se explica pelo código ganha comentário antes dele: regra de negócio, contorno de comportamento do Agno, decisão de segurança, ordem que importa. O comentário explica o porquê, não narra a linha.

## Manual por módulo

- Antes de mexer num módulo, ler a página dele em `docs/manual/`: a seção "Problemas e bugs que resolvemos" lista o que não pode voltar.
- Todo PR que muda um módulo atualiza a página dele (comportamento, limites e, quando o bug ensina algo, uma entrada em "Problemas e bugs que resolvemos").
- Links Markdown relativos, nunca `[[wikilinks]]`.

## Stack e regras técnicas

- **API** (`api/`): Python 3.14, uv, `agno[os,mcp]` na versão fixada no `pyproject.toml`, Postgres, Alembic, pydantic-settings. mypy strict e ruff (E, F, I, UP, B, SIM). Antes de commitar: `uv run ruff check .`, `uv run ruff format --check .` e `uv run mypy app`.
- **Agno muda rápido:** confirmar assinatura de classe e parâmetro na doc da versão fixada antes de usar. Rotas próprias ficam em routers com prefixo `/api/v1`; as rotas do AgentOS não são modificadas.
- **Painel** (`web/`): Next.js App Router, TypeScript strict, Tailwind, shadcn/ui, TanStack Query, react-hook-form e zod. pnpm em workspace na raiz (o lock que vale é o da raiz).
  - Nunca `NEXT_PUBLIC_*` para token, chave ou segredo.
  - Todo acesso à API passa pelo BFF (route handlers do servidor).
  - Tipos do client são gerados do OpenAPI (`pnpm --filter web gen:api`), nunca escritos à mão.
  - Sem `any`; `@ts-ignore` ou `@ts-expect-error` só com comentário justificando.
- **Dados:** nada de dado real de cliente, parceiro ou pessoa em código, teste, fixture, print ou documentação. Usar domínios fictícios (`exemplo.com`, `empresa.com`) e números inventados.
