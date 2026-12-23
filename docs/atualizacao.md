# Atualização e volta de versão

O procedimento desta página usa imagens publicadas. Até a primeira release, a validação pode ser feita com `docker compose up --build` a partir do checkout e com os dados fictícios de um projeto Compose separado.

Cada versão do Automata é uma tag `vX.Y.Z` com as imagens `ghcr.io/wellcod/automata-api` e `ghcr.io/wellcod/automata-web` publicadas pelo `publish.yml`. A instância escolhe a versão por `AUTOMATA_VERSION` no `.env`, e o `/health` (no painel, `/api/health`) mostra a versão, a revisão do git e a migration do banco.

## Atualizar

1. Leia as notas da release: migration nova, variável nova no `.env.example`, ação manual.
2. Faça um backup na hora e confira o envio (veja [restauracao.md](restauracao.md)):

   ```bash
   docker compose --profile backup run --rm backup once
   ```

3. Troque a versão e suba:

   ```bash
   sed -i 's/^AUTOMATA_VERSION=.*/AUTOMATA_VERSION=v1.5.0/' .env
   git fetch --tags && git checkout v1.5.0
   docker compose pull api web
   docker compose --profile backup build backup
   docker compose --profile tls --profile backup up -d
   ```

   O `git checkout` traz o compose, o Caddyfile e os scripts da mesma versão das imagens.

   O boot da API roda as migrations que faltam. Com duas réplicas subindo juntas, só uma migra por vez (`pg_advisory_lock`).

4. Confira o `status` na raiz de `/api/health`, a versão e a migração em `api.version` e `api.migration`, e a versão do painel em `panel.version`.

Ou, com o script: `scripts/instance.sh upgrade v1.5.0`, que faz os passos 2 a 4.

Antes de atualizar, `scripts/instance.sh doctor` confere espaço em disco, `.env`, portas, DNS e certificado, sem mudar nada.

## Configurar o subdomínio opcional da API

Aponte um DNS separado para o mesmo Caddy e configure `API_DOMAIN=api.suaempresa.com` no `.env`. O perfil `tls` encaminha esse host à API e mantém o painel no `DOMAIN`. Deixe `PUBLIC_BASE_URL` vazio para usar a origem do subdomínio automaticamente. Com OAuth no MCP, use a mesma origem em `MCP_OAUTH_BASE_URL` e atualize a audiência no provedor.

Depois de recriar Caddy e API com o perfil `tls`, confira `/health` no subdomínio e `/api/health` no painel. Para desativar o host, retire `API_DOMAIN` e a origem correspondente de `PUBLIC_BASE_URL`, se tiver sido gravada pelo provisionamento. Os webhooks dos canais continuam no painel.

## Voltar uma versão

A imagem velha não conhece a migration nova e recusa subir com o banco à frente dela: o log da API diz `banco numa migration que esta imagem não conhece` com a revisão do banco e a da imagem. O downgrade sai com a imagem **nova**, que conhece as duas pontas.

1. Ainda na versão nova, veja a migration da versão de destino nas notas da release (ou rode `alembic heads` com a imagem velha).
2. Desça o banco com a imagem nova:

   ```bash
   docker compose run --rm --entrypoint alembic api downgrade 0058
   ```

3. Troque `AUTOMATA_VERSION` para a versão anterior e suba com `docker compose pull api web && docker compose up -d`.

Downgrade que apaga coluna perde o que foi gravado nela desde a atualização. Quando a volta é por falha grave logo depois de atualizar, restaurar o backup do passo 2 da atualização é mais seguro.

O CI roda `downgrade base` seguido de `upgrade head` em todo PR que muda a API, então toda migration tem caminho de volta testado.
