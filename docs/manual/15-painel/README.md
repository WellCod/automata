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
10. Ponha o nome da página em `PAGE_TITLES` (`components/layout/page-title.tsx`), que forma o título da aba com o nome da instância. Um teste falha se faltar.
11. Teste em `web/src/test/<nome>.test.tsx`, mocando `@/lib/api/client` e `next/navigation`. Fluxo crítico ganha um teste no Playwright.
12. Atualize a página do módulo neste manual.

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
| `web/src/app/teste/[id]`, `web/src/app/api/share/[id]` | Página do link de teste, sem sessão nem menu, e o BFF dela ([módulo 11](../11-acesso-e-seguranca/README.md#link-de-teste-rota-sem-conta)) |
| `web/src/app/widget/[id]`, `web/src/app/api/widget/[id]`, `web/public/widget*` | Chat do site: página do `iframe` em HTML próprio, sem React, o BFF dela e o script que o cliente cola ([módulo 11](../11-acesso-e-seguranca/README.md#chat-do-site-rota-sem-conta-em-outro-site)). Os arquivos de `public/` não passam pelo build: têm de rodar como estão no navegador |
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

### Sessão vencida no meio do uso

O cookie dura 1 hora e é renovado pelo uso, até 12 horas do login: `lib/session-renewal.ts`, montado na casca, avisa o BFF quando há clique, tecla ou rolagem ([módulo 11](../11-acesso-e-seguranca/README.md#sessão-e-renovação)). Consulta periódica não renova. Quando uma chamada volta 401, `lib/session.ts` a segura e o `SessionDialog` (montado na casca) abre o login por cima da tela, que continua montada. Depois da entrada a chamada é refeita uma vez, e um "Salvar rascunho" interrompido termina sozinho. Refazer escrita é seguro porque o 401 quer dizer que a API não a executou.

- O botão do provedor (SSO) e "Esqueci minha senha" abrem em outra aba. O diálogo consulta `/api/v1/me` a cada 3 segundos e ao voltar para a janela, e fecha quando a sessão existe.
- Senha provisória: o diálogo aponta para a troca em outra aba e continua depois dela.
- Entrar com outra conta não libera as chamadas em espera, e as novas (consultas periódicas) também esperam enquanto o diálogo está aberto: a tela é de quem estava ali. Ou entra a conta anterior, ou a página recarrega com a nova.
- Chamada nova que não usa o client gerado passa por `fetchWithSession`, não por `fetch`.

### Polling

| Intervalo | Onde |
|---|---|
| 2 s, enquanto a suíte roda | Suíte de testes |
| 5 s | Execuções, fila, conversas |
| 10 s | Contador de aprovações no menu |
| 30 s | Operação, saúde da instância e fila do OTLP |
| Conforme o estado | Ingestão, conectores, pedidos do titular |

### Menu

Grupos **Criação** (agentes, times, workflows, conhecimento), **Operação** (caixa de entrada, aprovações, conversas, resultados, analytics, alertas, fila, saúde da instância), **Configurações** (conexões; acesso e segurança) e **Minha conta**. O filtro por papel no menu é só visual: a página abre pela URL e quem barra é a API. **Integrações** só aparece para o owner, e aberta pela URL explica por que os outros papéis não emitem token.

### Saúde da instância

`/instancia`, só para o owner: situação das partes, teto de custo do mês e lista de implantação. Enquanto faltar um passo, a página **Agentes** mostra ao owner um aviso com link. A situação vem da API, e o painel só traduz ([módulo 14](../14-operacao/README.md#saúde-da-instância)).

### Título da aba e página 404

O `PageTitle`, na casca, mostra "Página · Instância"; nos editores e na base, o nome do item aberto. O `layout.tsx` não declara `title`, que disputaria com ele. Endereço desconhecido cai em `app/not-found.tsx`.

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
| Layout, providers, casca | `web/src/app/layout.tsx`, `components/providers.tsx`, `components/layout/app-shell.tsx`, `components/layout/page-title.tsx` |
| Menu e versão | `components/layout/sidebar.tsx` |
| Tema | `lib/theme-script.ts`, `components/layout/theme.tsx`, `app/globals.css`, `DESIGN.md` |
| Sessão vencida e renovação | `lib/session.ts`, `lib/session-renewal.ts`, `components/session-dialog.tsx`, `components/login-form.tsx` |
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

### Listas cortadas em 100 sem aviso

- **Sintoma:** com mais de 100 times, workflows ou agentes publicados, os que passavam disso não apareciam na lista nem nos seletores (membros do time, etapas, canais, integrações).
- **Causa:** as telas pediam uma página de 100 à API e ignoravam o `total`.
- **Solução:** `fetchAllConfigs` busca todas as páginas. Onde a API só devolve os mais recentes, sem total, o `LimitNotice` avisa quando o teto é atingido: 200 conversas (antes a fila pedia 50), 200 mensagens, 100 pedidos de titular e 12 falhas na caixa de entrada.

### Sessão vencida escondia o texto em edição

- **Sintoma:** depois de 1 hora, o editor de agente dava lugar a "Erro ao carregar o agente", e o que não estava salvo ia junto. Nos outros editores, salvar só dizia que falhou.
- **Causa:** o 401 chegava às telas como erro de carga, e nada levava ao login sem sair da página.
- **Solução:** a chamada espera o login, feito num diálogo por cima da tela; e uma recarga que falha não troca mais o editor pelo erro.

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
- **Sessão vencida no meio de uma comparação de versões ou da revisão de uma etapa:** o login aparece, mas a ação falha e precisa ser repetida.
- **Aviso de alteração não salva** vale para links, fechar e recarregar; o botão Voltar do navegador e o "Sair" não avisam.
- **Polling em vez de push** em execuções, fila, aprovações e canais.
- **Busca global** só por nome, em configs e bases, com até 12 configs e 6 bases por busca, sem aviso de corte.
- **Listas só com os mais recentes** (conversas, mensagens, pedidos de titular, falhas): o painel avisa do corte, mas não há como abrir os mais antigos sem paginação na API.
- **e2e cobre pouco:** 13 testes com a API simulada; a API real fica com o `compose-smoke` do CI.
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
| `web/src/test/session-dialog.test.tsx` | Login por cima da tela: salvamento concluído, outra conta, senha provisória, SSO em outra aba |
| `web/src/test/config-editors.test.tsx` | Os três editores: recarga, salvamento, aviso de saída e falha de carga |
| `web/src/test/saude-da-instancia.test.tsx` | Desligado separado de falha, teto com previsão, texto que não apaga o teto, lista e aviso só para o owner |
| `web/src/test/bff-proxy-route.test.ts`, `health-route.test.ts` | BFF |
| `web/e2e/fluxo-critico.spec.ts`, `login.spec.ts`, `sessao-vencida.spec.ts` | Fluxo crítico, login antes da hidratação e login por cima de outro diálogo |
