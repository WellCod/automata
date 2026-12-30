---
tags: [módulo, operação, deploy]
adrs: [0001, 0003, 0008, 0045, 0053]
---

# 14 · Operação

[← Mapa](../00-mapa.md) · como subir, atualizar e manter

## 1. O que é

O Automata roda em contêineres Docker. Uma instância por cliente ([ADR-0003](../../adr/0003-single-tenant.md)):

| Serviço | Papel |
|---|---|
| `db` | Postgres 17 com pgvector |
| `redis` | Limites de taxa e cancelamento entre réplicas |
| `api` | FastAPI + AgentOS do Agno |
| `ingest-worker` | Ingestão das bases de conhecimento |
| `web` | Painel Next.js e BFF |
| `backup` (perfil) | `pg_dump` diário, cifrado, para um bucket S3 |
| `caddy` (perfil `tls`) | HTTPS com Let's Encrypt |

Cada versão vira uma imagem no GitHub Container Registry. A instância escolhe a versão no `.env` e atualiza com um comando que faz backup antes. O banco migra sozinho quando a API sobe e se recusa a subir se o banco for de uma versão mais nova que a imagem.

Todo PR passa pelo CI: varredura de segredos, lint, tipos, testes, auditoria de dependências, montagem das imagens e um teste que sobe o sistema inteiro. Os testes com LLM real rodam toda noite. A demo roda sem chave de LLM, com respostas gravadas.

## 2. Que problema resolve

- **Subir uma instância nova** para um cliente em minutos, com chaves geradas e owner criado.
- **Atualizar sem medo:** backup antes, migração automática, volta documentada.
- **Não perder dados:** backup fora da VM com restauração testada.
- **Não quebrar a `main`:** o CI pega lint, tipo, teste, dependência vulnerável e compose que não sobe.

## 3. Como usar

### Desenvolvimento

```bash
bash scripts/bootstrap.sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
pnpm --filter web dev
```

- A API fica em `127.0.0.1:8000`, com o código montado e `--reload`.
- **Mudou dependência:** `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build -V api`. Só `-V` não basta, porque o volume do venv é recriado a partir da imagem antiga.
- **Sem chave de LLM:** `DEMO_REPLAY=true` no mesmo comando.
- **WhatsApp sem conta na Meta:** `just dev-whatsapp` e `http://localhost:9020` ([passo a passo](../08-conversas/README.md#whatsapp-sem-conta-na-meta)).
- **Tipos do painel:** `node web/scripts/gen-api.mjs` depois de mudar a API.
- **Seed:** `docker exec -e SEED_OWNER_EMAIL -e SEED_OWNER_PASSWORD automata-api-1 python scripts/seed.py full`, com a senha pelo ambiente, nunca na linha de comando.

### Antes de commitar

```bash
cd api && uv run ruff check . && uv run ruff format --check . && uv run mypy app
pnpm --filter web lint && pnpm --filter web format:check && pnpm --filter web exec tsc --noEmit
```

Testes: `cd api && uv run pytest -m "not nightly"`, `pnpm --filter web test` e `pnpm --filter web test:e2e`.

### Instância de cliente

```bash
DOMAIN=... OWNER_EMAIL=... scripts/instance.sh provision
scripts/instance.sh upgrade vX.Y.Z
scripts/instance.sh backup
scripts/instance.sh status
scripts/instance.sh doctor
```

- `provision` gera o `.env` a partir do `.env.example`, com par RSA novo, senha do banco, chave de cifra e senha do backup; sobe com `tls` (e `backup`, se houver bucket); cria o owner com senha provisória. Se falhar no meio (DNS, download), rode de novo: ele continua com as chaves já geradas e aplica o que vier do ambiente, como `DOMAIN` ou `AUTOMATA_VERSION` corrigidos.
- `upgrade` faz backup, leva o clone do git para a tag pedida (compose, Caddyfile e scripts), troca `AUTOMATA_VERSION`, baixa as imagens, reconstrói a do backup e sobe. Arquivo versionado alterado à mão ou versão que não existe: recusa antes de mudar qualquer coisa.
- `doctor` confere no servidor o que o painel não vê: `.env` (obrigatórias preenchidas e permissão), DNS e certificado de `DOMAIN` e `API_DOMAIN`, quem está nas portas 80 e 443, espaço em disco e a imagem da versão. Só lê, nunca mostra o valor de um segredo e sai com 1 quando acha falha; "atenção" não conta como falha.
- Voltar uma versão: [`docs/atualizacao.md`](../../atualizacao.md). Restaurar o backup: [`docs/restauracao.md`](../../restauracao.md).

## 4. Como funciona por dentro

### Os arquivos compose

| Arquivo | Uso |
|---|---|
| `docker-compose.yml` | Produção: imagens do GHCR por `AUTOMATA_VERSION`, `.env` inteiro na API, painel em `127.0.0.1`, limites de CPU e memória, log limitado |
| `docker-compose.dev.yml` | Override de dev: imagem local, código montado, painel em contêiner só com `--profile docker-web`, worker só com `--profile worker`, [simulador do WhatsApp](../08-conversas/README.md#whatsapp-sem-conta-na-meta) só com `--profile simulator` |
| `docker-compose.demo.yml` | Demo com `DEMO_REPLAY=true` fixo, painel em `127.0.0.1` e HTTPS com `--profile tls` |

O `.env` inteiro chega à API por `env_file`, e um teste garante que toda variável do `Settings` está no `.env.example`.

No perfil `tls`, `DOMAIN` serve o painel e `API_DOMAIN` pode servir a API em um host separado. O novo host usa o mesmo Caddy, e a API continua sem porta publicada pelo Compose. Veja [Atualização](../../atualizacao.md#configurar-o-subdomínio-opcional-da-api).

Recursos em produção: API com 1 CPU e 1 GB, worker com 768 MB, banco com 512 MB, painel com 384 MB. O log de todos os serviços é limitado a 10 MB × 5 arquivos.

### Boot e migrações

`api/entrypoint.sh` roda `python -m app.migrate` e depois o `uvicorn`:

1. Se o banco está numa migration que a imagem não conhece, sai com erro: imagem velha não sobe em banco novo.
2. Pega um `pg_advisory_lock` numa conexão em **autocommit**, para duas réplicas não migrarem juntas.
3. Roda o Alembic até o topo e depois a migração das tabelas do Agno (`MigrationManager`, idempotente).

As tabelas do Automata têm migrations Alembic em `api/alembic/versions/`. As do Agno ficam no schema `ai` e migram pelo próprio Agno. Nunca rodar `cleanup_legacy_runs_column`.

### Saúde da instância

`GET /api/v1/instance/health` (scope `instance:admin`, só owner) junta a situação de cada parte e a última vez em que ela funcionou. A página **Saúde da instância** só lê: não executa nada nem fala com o Docker.

| Parte | De onde vem | Vira falha quando |
|---|---|---|
| Banco | `pg_database_size` | a consulta falha |
| Poller | batimento no fim de cada rodada | 10 minutos sem rodada |
| Worker de ingestão | batimento por minuto, e a cada 5 minutos dentro de um trabalho longo | 10 minutos sem batimento |
| Retenção | batimento no fim do expurgo diário | falhou, 26 horas sem rodar, ou prazo configurado com o poller desligado |
| Backup | `last-success` e `last-failure` no volume `backup_status` | falhou depois do último sucesso ou 26 horas sem sucesso |
| Fila | jobs do Agno | o job mais antigo espera há mais de 15 minutos (falha nas últimas 24 horas é atenção) |
| Canais | mensagens recusadas nas últimas 24 horas | 3 ou mais recusas no mesmo canal desde o último envio aceito (menos que isso é atenção) |
| Envio da trilha | cursor e fila de `audit_export` | 5 falhas seguidas, evento esperando há mais de 1 hora sem nenhum lote aceito nesse tempo, ou destino ligado com o poller desligado (falha recente, pausa e perda nos últimos 30 dias são atenção) |
| Modelos em uso | versões vigentes e `api/app/agents/shutdowns.py` | algum agente publicado usa modelo que o provedor já desligou (com data para sair é atenção) |

- **Desligado** é escolha de configuração (`BACKUP_BUCKET` vazio, `INGEST_WORKER=false`, retenção em 0) e não conta como falha. **Atenção** é o que está ligado e ainda não rodou nenhuma vez.
- Os batimentos ficam em `instance_heartbeat`, uma linha por parte. Com réplicas, vale o mais recente.
- O container de backup não recebe credencial da API: escreve a hora num volume que a API monta somente para leitura, com `nocopy`, para o volume nascer com o dono da imagem do backup.
- `GET /api/v1/instance/setup` devolve o que falta na implantação (senha provisória, chave de modelo, agente publicado, backup, e-mail, destino de aviso), calculado do estado real. Backup só conta depois de um envio.

### Backup

A restauração valida o arquivo antes de conectar ao PostgreSQL. Use [`restore.sh --validate`](../../restauracao.md#validar-antes-de-restaurar) para fazer apenas essa verificação.

`backup.sh loop` roda uma vez por dia no `BACKUP_HOUR` (UTC): `pg_dump -Fc`, cifra com AES-256, valida o dump e envia para `daily/`, copia para `weekly/` aos domingos e mantém 7 diários e 4 semanais. O backup **não** guarda as chaves (`JWT_PRIVATE_KEY`, `MCP_SECRETS_KEY`, `BACKUP_PASSPHRASE`): elas ficam fora da VM.

### Publicação

Uma tag `v*` dispara `publish.yml`: imagens da API e do painel no GHCR com as tags da versão e `latest`, `openapi.json` e uma GitHub Release.

### CI

| Job | O que faz |
|---|---|
| `secrets` | gitleaks nos commits do PR |
| `changes` | Decide se roda API, painel ou infraestrutura |
| `infra` | shellcheck, `provision`, `upgrade` e `doctor` com um `docker` falso, validação dos arquivos do compose e do Caddyfile |
| `api` | `pip-audit`, ruff, mypy, pytest com cobertura mínima de 70% |
| `web` | `pnpm audit`, tipos gerados, `tsc`, lint, prettier, Vitest |
| `e2e` | Playwright |
| `api-image`, `web-image` | Monta as imagens e confere que sobem |
| `compose-smoke` | Sobe o compose de produção com `DEMO_REPLAY`, cria o owner, faz login, cria, publica e roda um agente pelo painel |
| `gate` | Único check obrigatório: falha se algo falhou ou se a varredura de segredos não passou |

Evals com LLM real: `evals-nightly.yml`, às 03:00 UTC, abre uma issue se falhar.

### Dependências

O dependabot abre PRs semanais (npm e uv) e mensais (actions e Docker). Ficam ignorados: TypeScript e ESLint maiores (os plugins ainda não suportam), Python 3.15 (sem wheels) e Node ímpar (só LTS). Versões fixadas de propósito: `agno` (muda rápido; confirmar assinaturas na doc antes de qualquer PR da API) e `httpx`/`httpcore` (o pino de IP usa um interno, conferido em `test_contrato_agno.py`).

### Demo

`DEMO_REPLAY=true` troca os modelos pelo `ReplayModel`, que devolve respostas gravadas em `api/fixtures/`. As perguntas de `roteiro.json` usam a busca na base, o guardrail e a aprovação de verdade; a ferramenta com aprovação vem de um servidor MCP em memória (`api/app/mcp/demo.py`) que só responde no replay. O agendamento do reset (`demo-reset.yml`) fica desligado enquanto o ambiente remoto da demo não estiver configurado. No Compose da demo, o reset manual depende das flags `DEMO_REPLAY=true` e `DEMO_RESET_ALLOWED=true`. Ele limpa as tabelas públicas descobertas, preserva `alembic_version` e recria os dados fictícios. Detalhes em [`DEMO.md`](../../../DEMO.md).

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Compose | `docker-compose.yml`, `docker-compose.dev.yml`, `docker-compose.demo.yml` |
| Imagens | `api/Dockerfile`, `web/Dockerfile`, `.dockerignore` |
| Boot e migrações | `api/entrypoint.sh`, `api/app/migrate.py`, `api/app/agno_migrations.py`, `api/alembic/` |
| HTTPS e backup | `deploy/Caddyfile`, `deploy/backup/` |
| Scripts | `scripts/bootstrap.sh`, `scripts/instance.sh`, `scripts/deploy-demo.sh`, `justfile`, `api/scripts/` |
| Saúde e implantação | `api/app/instance_health.py`, `heartbeat.py`, `routers/instance.py`, migration `0082`; `web/src/app/instancia/` |
| Replay | `api/app/agents/replay.py`, `api/fixtures/` |
| CI e publicação | `.github/workflows/`, `.github/dependabot.yml` |
| Variáveis | `.env.example` |
| Guias | [`docs/atualizacao.md`](../../atualizacao.md), [`docs/restauracao.md`](../../restauracao.md), [`docs/rotacao-de-chaves.md`](../../rotacao-de-chaves.md) |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0001](../../adr/0001-monorepo.md) | Monorepo `api/` + `web/`, um único job obrigatório no CI | Dois repositórios; Nx, Turborepo ou Bazel |
| [0003](../../adr/0003-single-tenant.md) | Uma instância completa por cliente | `tenant_id`; schema por tenant |
| [0008](../../adr/0008-demo-com-respostas-gravadas.md) | Demo com respostas gravadas, mesma imagem | Demo ao vivo com chave real; tenant efêmero |
| [0045](../../adr/0045-prontidao-para-o-primeiro-cliente.md) | Backup fora da VM, 7 diários e 4 semanais, restauração testada | — |
| [0053](../../adr/0053-saude-e-teto-da-instancia.md) | Cada parte grava o próprio batimento; o backup avisa por arquivo | Prometheus e Grafana na instância; API com o socket do Docker |

## 7. Problemas e bugs que resolvemos

### Backup de instância nova saía com erro

- **Sintoma:** até o primeiro domingo, `backup once` terminava com erro, e o `upgrade` parava ali.
- **Causa:** `aws s3 ls` sai com 1, sem mensagem, quando o prefixo não tem objeto, e `weekly/` ainda estava vazio.
- **Solução:** saída 1 sem mensagem é lista vazia; erro com mensagem continua interrompendo.
- **Onde:** Fase 60.

### Retomada do `provision` mantinha o valor errado

- **Sintoma:** com `DOMAIN` ou `AUTOMATA_VERSION` errado, corrigir e rodar de novo repetia a mesma falha. Uma chave que não fosse gerada ficava vazia, e a retomada subia assim.
- **Solução:** o `.env` só aparece com todas as chaves, e as variáveis do ambiente são aplicadas a cada tentativa.
- **Onde:** revisão da Fase 60.

### Atualização só trocava as imagens

- **Sintoma:** compose, Caddyfile, scripts e a imagem do backup ficavam na versão antiga. Um `provision` com falha no meio também não podia ser repetido.
- **Solução:** o `upgrade` leva os arquivos junto e o `provision` é retomável. `scripts/tests/instance-test.sh` cobre os dois, e o CI passou a testar PR só de infraestrutura.
- **Onde:** Fase 60.

### Downloads de imagens no CI

O limite de requisições e as falhas de autenticação do Docker Hub impediam que a varredura de segredos e os testes começassem.
O CI baixa o Gitleaks pelo GHCR com o mesmo digest e usa o espelho público do Docker Hub para o BuildKit e as imagens de teste.
O teste do Compose carrega as imagens de banco e Redis com os mesmos nomes do Compose de produção e sobe a pilha com as imagens já carregadas ou construídas no job.
A varredura e os testes continuam obrigatórios para o gate.

### Integridade do backup e identidade da demo

A restauração valida a autenticação do arquivo cifrado e do seu nome antes de descriptografar.
O reset manual da demo exige o secret DEMO_SSH_KNOWN_HOSTS com a chave do host verificada.
Se a chave mudar, valide a nova chave antes de atualizar o secret.

### Backup incompleto e restauração parcial

- **Sintoma:** um dump com erro podia ser enviado como backup válido. Uma restauração interrompida podia deixar parte das tabelas no banco.
- **Solução:** após concluir o dump e a cifra, o backup verifica se o arquivo pode ser descriptografado e lido por inteiro. Uma falha na validação bloqueia o envio e a retenção. Uma falha de envio também interrompe a retenção. O PostgreSQL restaura em uma única transação e desfaz todas as alterações em caso de erro.

### O `.env` não chegava à API

- **Sintoma:** cerca de 25 variáveis (SSO, OTLP, preços, retenção) nunca chegavam ao contêiner, sem erro.
- **Causa:** o compose listava as variáveis uma a uma.
- **Solução:** `env_file: .env`, o teste do `.env.example` e o `compose-smoke`, porque o compose de produção nunca tinha subido no CI.
- **Onde:** #336, Fase 51.

### O boot travava no índice concorrente

- **Sintoma:** a migração parava na 0052.
- **Causa:** o lock da migração era pego numa transação aberta, e o `CREATE INDEX CONCURRENTLY` espera todas as transações terminarem.
- **Solução:** o lock numa conexão em autocommit. Achado pelo `compose-smoke`.
- **Onde:** #344, Fase 52.

### Boot de 52 segundos

- **Causa:** três interpretadores Python em sequência (Alembic, migração do Agno, uvicorn), cada um importando o app, com meia CPU.
- **Solução:** `app.migrate` num processo só e 1 CPU. O boot caiu para 31 s.
- **Onde:** #300, Fase 44.

### A API morria por falta de memória

- **Sintoma:** o seed do owner morria com código 137.
- **Causa:** a API parada já usava 440 a 490 MB de 512, e o seed soma 270 MB (o argon2 usa 64 MB por hash).
- **Solução:** limite de 1 GB.
- **Onde:** #398.

### Imagens de produção quebradas

- **Causa:** a imagem da API não copiava `fixtures/`; o standalone do Next num monorepo pnpm gera `web/server.js`, e o runner chamava o da raiz.
- **Solução:** Dockerfiles corrigidos e os jobs `api-image` e `web-image`.
- **Onde:** #117.

### Healthcheck do painel sempre falhava

- **Causa:** no Alpine, `localhost` vira `::1`, e o Next standalone só escuta IPv4.
- **Solução:** `127.0.0.1`.
- **Onde:** #142.

### Chave JWT ilegível

- **Sintoma:** quem seguia o README não conseguia logar.
- **Causa:** o PEM ia numa linha só, com `\n` literal e sem aspas.
- **Solução:** PEM entre aspas com as quebras de linha, no bootstrap, no smoke e no `instance.sh`.
- **Onde:** #389.

### Entrypoint com CRLF

- **Causa:** shell editado no Windows quebra no Linux.
- **Solução:** o Dockerfile tira o BOM e o CRLF do `entrypoint.sh` no build.

## 8. Limitações conhecidas

O [ensaio isolado](../../restauracao.md#ensaio-isolado) registra o build local e a verificação da instalação e da recuperação antes da primeira release.

- **Nenhuma tag `v*` publicada ainda:** a publicação nunca rodou, e `AUTOMATA_VERSION=latest` depende de uma imagem que provavelmente não existe no GHCR.
- **O `doctor` não vê o firewall do provedor nem se o DNS aponta para esta máquina:** ele mostra o endereço, e o certificado só é conferido com o Caddy no ar.
- **O worker de ingestão não tem healthcheck** no Docker: quem mostra se ele parou é a página de saúde, só para o owner. O `/health` público não sabe dele.
- **Backup** depende de um bucket do operador; falha de envio aparece na página de saúde e no log, sem aviso por webhook ou e-mail.
- **Demo remota:** a execução periódica do reset depende de configurar um servidor e as credenciais do workflow. O script local já descobre as tabelas públicas atuais.
- **Testes locais lentos:** a suíte da API passa de 50 minutos na máquina (um Postgres por módulo), contra 5,5 no CI. Testes que importam `app.main` com o banco em `localhost` travam no Windows.

### Pegadinhas do ambiente local

- **Docker Desktop travado** com socket velho: renomear `AppData\Local\Docker\run` e `AppData\Local\docker-secrets-engine` e matar os processos `Docker Desktop` e `com.docker.*`. **Nunca** usar "Reset to factory defaults": apaga os volumes com o banco.
- No Windows, o Python do projeto é `api/.venv/Scripts/python`; o `python` do PATH é o atalho da Microsoft Store.
- No Git Bash, prefixe `MSYS_NO_PATHCONV=1` antes de `docker exec` com caminho `/app/...`.
- O lock do pnpm que vale é o da raiz.
- S3 falso para teste: `adobe/s3mock` (as imagens `minio/minio` sumiram).
- O nome `automata-api-1` vem do nome da pasta; num worktree, muda.

## 9. Como testar

| Teste | O que prova |
|---|---|
| `api/tests/test_migracoes_ida_e_volta.py` | `downgrade base` e `upgrade head`; imagem velha recusa banco novo; lock com o índice concorrente |
| `api/tests/test_agno_migrations.py` | Banco novo migra e a segunda rodada não muda nada |
| `api/tests/test_compose_env.py` | `env_file` no compose, `.env.example` completo, log limitado, painel local |
| `scripts/tests/instance-test.sh` | `provision` retomável, `upgrade` com arquivos e imagem do backup, recusas; `doctor` só de leitura, sem segredo na saída |
| `deploy/backup/test.sh` | Backup, validação e restauração nos cenários de falha e de sucesso |
| `api/tests/test_instance.py` | Desligado não é falha, parte parada, arquivo do backup, consulta que quebra derruba só a parte dela, checklist |
| `api/tests/test_health.py` | Banco fora, versão, migration, poller |
| `api/tests/test_contrato_agno.py` | Internos do Agno e do httpx que o projeto usa |
| CI `compose-smoke`, `api-image`, `web-image` | O sistema sobe de verdade |
