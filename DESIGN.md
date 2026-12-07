# DESIGN.md — Automata

Fonte de verdade do sistema visual. Todas as decisões de estilo partem daqui.

## Tema

Claro e escuro, escolhidos pelo usuário no botão do rodapé da sidebar, que alterna entre claro, escuro e sistema. Sem escolha salva, segue o sistema operacional.

Implementação:
- Tokens do claro em `:root` e do escuro em `.dark`, em `src/app/globals.css`.
- A escolha fica em `localStorage` (`automata-theme`). Um script no `<head>` (`src/lib/theme-script.ts`) aplica a classe `.dark` antes da hidratação, para a tela não abrir no tema errado.
- `src/components/layout/theme.tsx` tem o hook `useTheme` e o `ThemeToggle`. O Toaster segue o tema resolvido.

## Paleta de cinzas azulados e azul

Os dois temas usam cinzas azulados para superfícies, texto e bordas. O azul identifica ações principais, links, foco e seleção.

| Token                 | Claro     | Escuro    | Uso                                            |
| --------------------- | --------- | --------- | ---------------------------------------------- |
| `--background`        | `#F2F5F8` | `#141A23` | Fundo da aplicação                             |
| `--card`              | `#FFFFFF` | `#1E2733` | Card, painel, tabela                           |
| `--sidebar`           | `#F8FAFC` | `#19212C` | Sidebar                                        |
| `--muted`             | `#EAF0F5` | `#293545` | Hover, fundos silenciados                      |
| `--border`            | `#D4DDE7` | `#374658` | Bordas 1px                                     |
| `--input`             | `#FCFDFF` | `#18212C` | Fundo de campo                                 |
| `--foreground`        | `#192331` | `#E5EBF3` | Texto primário                                 |
| `--muted-foreground`  | `#4E5D6E` | `#AAB8CA` | Texto secundário                               |
| `--text-label`        | `#3F5063` | `#C4CFDD` | Rótulo de par rótulo/valor                     |
| `--accent`            | `#2258A7` | `#A5C7F6` | Link e item ativo                              |
| `--accent-solid`      | `#2159A6` | `#275FA9` | Fundo do botão `strong`, com texto branco      |
| `--destructive`       | `#B82E28` | `#FFA4A0` | Erro, ação destrutiva                          |
| `--destructive-solid` | `#B82E28` | `#B82E28` | Fundo do botão `destructive`, com texto branco |
| `--ring`              | `#2461B2` | `#90B8F0` | Anel de foco                                   |
| `--sidebar-selected`  | `#E4EEFB` | `#243A55` | Fundo do item ativo na navegação               |
| `--warning`           | `#754307` | `#F3CC89` | Texto de alerta                                |
| `--warning-surface`   | `#FFF0D5` | `#392E21` | Fundo de alerta                                |

O texto secundário mantém pelo menos 4,5:1 de contraste no fundo, nos cartões e nas superfícies silenciadas dos dois temas. Texto branco sobre `--accent-solid` mantém pelo menos 6,3:1 de contraste.

Selos de pendência e avisos do painel OTLP usam `--warning` sobre `--warning-surface`. Mantenha um rótulo textual para identificar cada estado.

## Navegação

A barra lateral tem 240 px no desktop. A área Minha conta fica no rodapé. Ações reservadas ao owner ficam no grupo Configurações. A Caixa de entrada usa o cabeçalho de catálogo compartilhado (`CatalogHeader`).

## Geometria

- `--radius`: **6px**. Selos de estado são pílula (`rounded-full`).
- Sombra só no anel de foco; separação entre superfícies por borda 1px.
- Sem gradiente, glassmorphism ou blur.

## Tipografia

Geist Sans (variável `--font-geist-sans`), sem troca de família. Texto sempre em caixa normal, só a primeira letra maiúscula. Nada de caixa alta em botão, aba ou rótulo.

| Nível | Tamanho | Uso |
|---|---|---|
| Corpo, botão, aba | 13px | Conteúdo, campos, ações |
| Título de catálogo | 24px (`text-2xl`) | Agentes, Times, Workflows e Conhecimento |
| Título de card no catálogo | 16px (`text-base`) | Nome de um recurso |
| Título de painel | 14px (`text-sm`) | Cabeçalhos de seções densas |
| Apoio | 11–12px | Metadados, dicas, selos |

Use tamanho e peso para distinguir o título do catálogo dos nomes dos recursos. Dentro dos painéis densos, use peso e os tokens de texto.

## Botões

`Button` em `src/components/ui/button.tsx` (shadcn sobre Base UI). Uma ação principal por tela.

| Variante | Aparência | Quando |
|---|---|---|
| `strong` | Azul preenchido, texto branco | Ação principal (salvar, criar, confirmar) |
| `accent` | Azul claro com texto azul | Criar novo, publicar |
| `default` | Contorno neutro | Ação secundária |
| `muted` | Contorno neutro, texto secundário | Cancelar, editar, opção de seletor |
| `destructive` | Vermelho preenchido | Confirmar exclusão |
| `subtleDestructive` | Neutro que fica vermelho no hover | Excluir antes da confirmação |
| `ghost` | Sem borda | Ícone, ação discreta |

Tamanhos: `default` (h-8), `sm` (h-7), `xs` (h-6), `icon`. Seletor de opção (período, filtro) usa `accent` no item ativo e `muted` nos demais.

## Selos de estado

`Badge` em `src/components/ui/status-badge.tsx`: pílula de 11px com fundo leve. Tons: `active` (azul), `pending` (âmbar), `neutral` (cinza), `danger` (vermelho). Texto com primeira letra maiúscula ("Rascunho pendente", "v3 ativa").

## Cards e painéis

- Borda 1px `--border`, radius 6px, fundo `--card`.
- Cabeçalho: título 14px e ação opcional à direita.
- Corpo: pares rótulo/valor, rótulo em `--text-label`, valor em `--muted-foreground`.

## Abas

`Tabs` em `src/components/ui/tabs.tsx`: texto 13px; a aba ativa fica com texto primário e linha inferior azul, sem fundo.

## Navegação lateral

- Largura de 224px, fundo `--sidebar` e rolagem independente para a navegação principal.
- Abaixo de `md` (768px), uma barra de 56px traz o botão da gaveta e a marca da instância. A gaveta fecha com Esc, com clique fora e ao navegar. No editor de agente, o painel Testar fica abaixo da configuração até `xl` (1280px).
- `fieldset` tem `min-width: 0` no CSS base: o padrão do navegador é a largura do conteúdo, e um `select` largo vazava a tela no celular.
- Item com ícone de 16px, rótulo de 13px e altura mínima de 36px. A seção ativa usa texto azul e fundo leve, inclusive em páginas de detalhe.
- Rodapé: e-mail de quem está logado, seletor de tema e sair. Itens só de owner (Usuários) não aparecem para os outros papéis.

## Inputs

Fundo `--input`, borda 1px `--border` e foco com borda azul. Placeholder em `--muted-foreground`.

## Densidade

Base de 4px. Nos catálogos, use 12px entre cartões, 16px de padding e 40px de altura para busca e ação principal. As áreas de configuração mantêm controles mais compactos.

## Gráficos

Recharts via `ChartContainer` do shadcn (`src/components/ui/chart.tsx`), em `src/components/metrics-charts.tsx`.

- Séries: `--chart-1` (azul `#2563EB` / `#3B82F6`) e `--chart-2` (laranja `#EA580C`); erro em `--chart-error` (`#DC2626` / `#EF4444`). Validadas no validador de paleta contra o `--card` de cada modo (lightness na faixa, CVD ΔE ≥ 30, contraste ≥ 3:1).
- Bloqueio por guardrail: `--chart-blocked` (`#B45309` / `#C98500`), empilhado abaixo do sucesso em "Conversas por dia": ao lado do erro, âmbar e vermelho se confundem para daltonismo deutan. A ordem bloqueado → sucesso → erro passa no validador nos dois temas.
- Um eixo por gráfico; medidas de escala diferente vão em gráficos separados.
- Linha de 2px sem marcadores, barra com topo arredondado de 4px, grade só horizontal.
- Legenda sempre que houver duas séries, tooltip no hover e tabela com os mesmos dados em "Ver tabela".

## Proibido

- Caixa alta em texto de interface
- Cor saturada fora de ação, foco e estado
- Mais de uma ação principal (`strong`) por tela
- Gradiente, glow ou blur
- `amber-400`, `red-400` e similares claros como texto no tema claro
