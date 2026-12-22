---
tags: [módulo, painel, front]
adrs: [0001, 0004, 0005]
---

# 15 · Painel

[← Mapa](../00-mapa.md) · a parte de sessão e BFF está em [11 · Acesso e segurança](../11-acesso-e-seguranca/README.md)

## 1. O que é

O painel é o site em que as pessoas criam, testam e operam agentes. Fica em `web/`, feito em Next.js.

- **Nunca fala direto com a API.** Toda chamada passa por rotas do próprio servidor do painel (o BFF), que trocam o cookie de sessão pelo token.
- **Os tipos vêm do contrato da API** (OpenAPI), gerados por script. Se a API muda, o TypeScript acusa.
- **Cada tela busca os dados com TanStack Query**; algumas reconsultam sozinhas (fila, execuções, aprovações).
- Tem **tema claro e escuro**, funciona no **celular** com menu em gaveta, mostra **números em pt-BR** e esconde os botões que o papel da pessoa não permite.

Este módulo é para quem vai mexer no front. As telas de cada funcionalidade estão nos módulos 01 a 14.

## 2. Que problema resolve

- **O painel do Agno não serve ao cliente final:** um painel próprio, com a marca da instância e só o que importa ([ADR-0004](../../adr/0004-painel-proprio.md)).
- **Segredo no navegador:** com o BFF, o token nunca fica acessível ao JavaScript da página ([ADR-0005](../../adr/0005-auth-jwt-proprio.md)).
- **Drift entre API e painel:** tipos gerados no mesmo monorepo fazem a quebra de contrato aparecer no `tsc` ([ADR-0001](../../adr/0001-monorepo.md)).

## 3. Como usar (para quem desenvolve)

```bash
pnpm --filter web dev           # painel em localhost:3000
pnpm --filter web gen:api       # regenera os tipos depois de mudar a API
pnpm --filter web test          # Vitest
pnpm --filter web test:e2e      # Playwright
pnpm --filter web lint && pnpm --filter web format:check && pnpm --filter web exec tsc --noEmit
```

O `gen:api` roda `api/scripts/export_openapi.py` com o Python do venv da API (precisa de `uv sync` em `api/`) e grava `web/src/lib/api/schema.d.ts`. Comite o arquivo junto com a mudança da API.

### Como adicionar uma tela nova

1. Garanta a rota na API (`/api/v1/...`, com scope) e regenere os tipos.
2. Escreva o hook em `web/src/lib/api/<area>.ts`: `useQuery` com `client.GET("/api/v1/...")`, tipos de `components["schemas"][...]`, `refetchInterval` só se o dado muda sozinho.
3. Para escrita, `useMutation`: `apiErrorMessage` no erro, `toast` e `invalidateQueries` no sucesso.
4. Crie `web/src/app/<rota-em-português>/page.tsx` com `"use client"`, um `h1` e `<main>`.
5. Ponha a lógica num componente em `web/src/components/`, com os componentes de `components/ui/` e as regras do [`DESIGN.md`](../../../DESIGN.md): uma ação principal (`strong`) por tela, números em pt-BR.
6. Abas e seções vão para a URL (`useWorkspaceTab`, `useWorkspaceParam`), para o link funcionar.
7. Esconda os botões que o papel não permite com `useCan("<scope>")`.
8. Ponha no menu: um item no grupo certo de `components/layout/sidebar.tsx`, com `roles` se for restrito. Tela sem barra lateral entra em `BARE_PAGES`; tela sem sessão, também em `PUBLIC_PAGES` do `proxy.ts`.
9. Formulário: `useForm` com `zodResolver` e `useUnsavedChangesWarning(isDirty)`. Editor de config usa `useConfigEditor` (`lib/use-config-editor.ts`), que já traz carga, aviso de saída, salvamento e a proteção contra recarga.
10. Teste em `web/src/test/<nome>.test.tsx`, mocando `@/lib/api/client` e `next/navigation`. Fluxo crítico ganha um teste no Playwright.
11. Atualize a página do módulo neste manual.

## 4. Como funciona por dentro

### Stack

| Camada | Escolha |
|---|---|
| Framework | Next.js 16 (App Router, `output: "standalone"`), React 19, TypeScript strict |
| Estilo | Tailwind 4 (tokens em `globals.css`, sem `tailwind.config`), shadcn/ui sobre `@base-ui/react`, ícones `lucide-react` |
| Dados | TanStack Query 5, `openapi-fetch` com tipos do `openapi-typescript` |
| Formulários | react-hook-form 7 + zod 4 |
| Gráficos e avisos | recharts (carregado sob demanda), sonner |
| Testes | Vitest 5, Testing Library, Playwright |
| Pacotes | pnpm em workspace na raiz (o lock que vale é o da raiz), Node 26 |

### Pastas

| Pasta | O que tem |
|---|---|
| `web/src/app/<rota>/page.tsx` | Uma pasta por página, nomes em português; todas são client components |
| `web/src/app/api/**` | O BFF: `[...proxy]` genérico, `auth/*`, `health` |
| `web/src/app/hooks/channels/[id]` | Webhook público dos canais ([módulo 08](../08-conversas/README.md)) |
| `web/src/proxy.ts` | Confere a sessão antes de toda página e rota ([módulo 11](../11-acesso-e-seguranca/README.md#o-bff-do-painel)) |
| `web/src/components/` | Componentes por funcionalidade; `ui/` tem os de base; `layout/` tem casca, menu, tema e busca |
| `web/src/lib/api/` | Client gerado (`client.ts`, `schema.d.ts`), erros e hooks por área |
| `web/src/lib/bff/` | Código só do servidor: IP do cliente, cookie, OIDC |
| `web/src/lib/` | Formatação, URL do workspace, aviso de alteração não salva, SSE |

### Uma chamada

O client gerado tem `baseUrl: "/api"`. `client.GET("/api/v1/configs")` sai como `/api/api/v1/configs`; o `[...proxy]` recebe `api/v1/configs`, troca o cookie pelo Bearer e repassa. O `QueryClient` usa `staleTime` de 30 segundos.

Fora do client gerado ficam as rotas de autenticação, o `/api/health` e as rotas do AgentOS que o modo teste usa (runs, continue, cancel), estas com `fetch` direto e o parser SSE de `lib/sse.ts`.

### Editores de agente, time e workflow

Os três usam o hook `useConfigEditor`; cada página só diz como ir do config ao formulário (`toFormValues`) e do formulário ao payload (`toPayload`).

- O config é recarregado por publicar, reverter, canário e foco na janela. A recarga atualiza cabeçalho, versões e modo teste na hora, mas só entra no formulário sem alteração pendente. Desfazer a edição à mão traz o que chegou nesse meio tempo.
- Salvar volta a acompanhar o servidor. O que foi digitado durante o salvamento fica na tela como não salvo.
- Config que não carrega mostra o erro com "Tentar de novo", sem formulário. Recarga que falha com a tela já aberta não troca nada.

### Polling

| Intervalo | Onde |
|---|---|
| 2 s, enquanto a suíte roda | Suíte de testes |
| 5 s | Execuções, fila, conversas |
| 10 s | Contador de aprovações no menu |
| 30 s | Operação e fila do OTLP |
| Conforme o estado | Ingestão, conectores, pedidos do titular |

### Menu

Grupos **Criação** (agentes, times, workflows, conhecimento), **Operação** (caixa de entrada, aprovações, conversas, analytics, alertas, fila), **Configurações** (conexões; acesso e segurança) e **Minha conta**. O filtro por papel no menu é só visual: a página abre pela URL e quem barra é a API.

### Tema, celular e acessibilidade

- O tema é aplicado antes da hidratação por um script no `<head>`, a partir do `localStorage`, e acompanha o `prefers-color-scheme`. Tokens claros em `:root`, escuros em `.dark`, em hex.
- Abaixo de 48rem, o menu vira gaveta: foco preso, Esc fecha, o conteúdo fica `inert`.
- Toda página tem `h1`, alvos de pelo menos 24 px e o link "Ir para o conteúdo".
- `test/theme-contrast.test.ts` confere o contraste dos pares de tokens nos dois temas.

### Imagem

O `web/Dockerfile` instala o pnpm pelo npm (o Node 26 não traz corepack), monta o standalone e roda `node web/server.js` como usuário `nextjs`. Versão e revisão entram como build args e aparecem no `/api/health`.

### Regras críticas

- Nunca `NEXT_PUBLIC_*` para token, chave ou segredo. `test/bundle-secrets.test.ts` falha se código de cliente citar uma variável sensível.
- Sem `any`. Diretiva de ignorar tipo ou lint só com comentário justificando.
- Tipos do client gerados, nunca escritos à mão.

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Layout, providers, casca | `web/src/app/layout.tsx`, `components/providers.tsx`, `components/layout/app-shell.tsx` |
| Menu e versão | `components/layout/sidebar.tsx` |
| Tema | `lib/theme-script.ts`, `components/layout/theme.tsx`, `app/globals.css`, `DESIGN.md` |
| Busca global | `components/layout/global-search.tsx` |
| Client e tipos | `lib/api/client.ts`, `lib/api/schema.d.ts`, `lib/api/errors.ts`, `scripts/gen-api.mjs` |
| Utilidades | `lib/format.ts`, `lib/analytics-format.ts`, `lib/instance.ts`, `lib/workspace-url.ts`, `lib/use-unsaved-changes.ts`, `lib/use-config-editor.ts`, `lib/sse.ts` |
| Configuração | `next.config.ts`, `tsconfig.json`, `eslint.config.mjs`, `.prettierrc`, `web/.env.example`, `Dockerfile` |
| Testes | `web/src/test/`, `vitest.config.mts`, `web/e2e/`, `playwright.config.ts` |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0001](../../adr/0001-monorepo.md) | Monorepo `api/` + `web/`, contrato quebrado falha no `tsc` | Dois repositórios (drift de tipos só em produção) |
| [0004](../../adr/0004-painel-proprio.md) | Painel próprio, com o chat do modo teste inspirado no `agent-ui` | Entregar o Control Plane do Agno; customizar o `agent-ui` até virar o painel |
| [0005](../../adr/0005-auth-jwt-proprio.md) | BFF no Next com JWT da API | Token no cliente ou `NEXT_PUBLIC_*` |

## 7. Problemas e bugs que resolvemos

### Painel inutilizável no celular

- **Sintoma:** barra lateral fixa cortando o conteúdo em 375 px.
- **Solução:** gaveta abaixo de `md`, e `fieldset { min-width: 0 }`, porque o padrão do navegador é `min-content` e um `select` largo vazava a tela.
- **Onde:** #203, Fase 28.

### Contraste do botão principal

- **Sintoma:** branco sobre azul em 3,68:1.
- **Solução:** tokens ajustados e o teste de contraste. A auditoria automática dava falso positivo com cores `oklch`, por isso os tokens ficam em hex.
- **Onde:** #204, Fase 28.

### Gráficos carregados sem necessidade

- **Sintoma:** 449 KB de recharts na página do agente com a aba Desempenho fechada.
- **Solução:** `next/dynamic` com `ssr: false`.
- **Onde:** #301, Fase 44.

### Configuração do agente com 4.300 px

- **Sintoma:** as instruções ficavam no fim da página.
- **Solução:** seções recolhidas (#302) e, depois, seções na URL (#416).

### Upload truncado

- **Causa:** o proxy do Next guarda o corpo em memória e corta em 10 MB.
- **Solução:** `proxyClientMaxBodySize: "25mb"`.
- **Onde:** página de conhecimento, Fase 13.

### Par RSA diferente entre workers do e2e

- **Causa:** o Playwright reavalia o config em cada worker; um par gerado de novo assinaria com chave que o servidor não conhece.
- **Solução:** o par vai para o `process.env` na primeira avaliação.

### Formulário apagado por refetch

- **Sintoma:** voltar à janela, publicar, reverter ou mexer no canário apagava o que não tinha sido salvo. No time também não havia aviso ao sair.
- **Causa:** a recarga do config resetava o formulário com os dados do servidor. A guarda existia só no editor de agente, cada editor tinha a sua cópia da carga e do salvamento.
- **Solução:** `useConfigEditor` nos três, com a guarda, o aviso de saída e o salvamento num lugar só.

### Editor vazio com "Salvar" ligado

- **Sintoma:** time ou workflow que não carregava abria em branco, e salvar gravaria o vazio por cima.
- **Solução:** sem dados não há formulário: erro, "Tentar de novo" e "Voltar".

### Marca da instância nunca chegava ao painel

- **Sintoma:** com `APP_NAME` e `APP_LOGO_URL` configurados, o painel seguia mostrando "automata".
- **Causa:** `lib/instance.ts` chamava `/api/auth/instance`, que caía no proxy genérico: ele exige o cookie, recusa rotas de autenticação e repassava para `/auth/instance`, que não é a rota da API (`/api/v1/auth/instance`). O erro virava a marca padrão sem aviso.
- **Solução:** route handler próprio em `app/api/auth/instance`, público como o `/api/health`, e o tipo vindo do schema gerado em vez de escrito à mão.
- **Onde:** achado ao escrever este manual (2026-12-06).

### Node 26 sem corepack

- **Solução:** pnpm instalado pelo npm na versão do `packageManager`. Na mesma rodada, o Vitest 5 passou a exigir `import "@testing-library/jest-dom/vitest"` no setup.
- **Onde:** #385 e #387.

Healthcheck em `127.0.0.1` e `web/server.js` do standalone estão no [módulo 14](../14-operacao/README.md#healthcheck-do-painel-sempre-falhava).

## 8. Limitações conhecidas

- **Sem trava de página por papel:** o menu esconde, mas a página abre pela URL; só a API barra.
- **Sessão vencida no meio do uso:** não há tratamento global de 401; as telas mostram erro, e a volta ao login só acontece na próxima navegação.
- **Aviso de alteração não salva** vale para links, fechar e recarregar; o botão Voltar do navegador e o "Sair" não avisam.
- **Polling em vez de push** em execuções, fila, aprovações e canais.
- **Busca global** só por nome, em configs e bases.
- **e2e cobre pouco:** 11 testes com a API simulada; a API real fica com o `compose-smoke` do CI.
- **O build baixa a fonte Geist** da internet.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `web/src/test/app-shell.test.tsx` | Gaveta abre e fecha por Esc, botão e navegação |
| `web/src/test/bundle-secrets.test.ts` | Nenhum segredo no código de cliente |
| `web/src/test/security-headers.test.ts` | Cabeçalhos do `next.config` |
| `web/src/test/theme-contrast.test.ts` | Contraste nos dois temas |
| `web/src/test/format.test.ts`, `instance.test.ts` | Formatação pt-BR e reais |
| `web/src/test/sse.test.ts` | Parser SSE |
| `web/src/test/config-editors.test.tsx` | Os três editores: recarga, salvamento, aviso de saída e falha de carga |
| `web/src/test/bff-proxy-route.test.ts`, `health-route.test.ts` | BFF |
| `web/e2e/fluxo-critico.spec.ts`, `login.spec.ts` | Fluxo crítico e login antes da hidratação |
