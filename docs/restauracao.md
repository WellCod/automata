# Backup e restauração

O estado de uma instância é o banco Postgres: agentes, versões, bases (com os vetores), conversas, runs, trilha de auditoria e segredos cifrados. Fora dele ficam três chaves que o operador guarda fora da VM: `JWT_PRIVATE_KEY`, `MCP_SECRETS_KEY` e `BACKUP_PASSPHRASE`. Sem a `MCP_SECRETS_KEY`, o banco restaurado volta sem conseguir ler as credenciais de MCP, conectores, canais e webhooks; sem a `BACKUP_PASSPHRASE`, o dump não abre.

## Backup

O serviço `backup` do `docker-compose.yml` (perfil `backup`) roda `pg_dump -Fc` todo dia na hora `BACKUP_HOUR` (UTC), cifra o arquivo com AES-256 e valida o dump completo antes de enviar para `BACKUP_BUCKET/daily/`. Aos domingos o mesmo arquivo vai também para `weekly/`. Ficam os 7 diários e os 4 semanais mais recentes (`BACKUP_KEEP_DAILY`, `BACKUP_KEEP_WEEKLY`).

1. Crie um bucket fora desta máquina (S3, R2, B2, MinIO...) e uma chave com permissão de listar, gravar e apagar só nele.
2. Preencha no `.env`: `BACKUP_BUCKET`, `BACKUP_ENDPOINT_URL` (vazio na AWS), `BACKUP_ACCESS_KEY_ID`, `BACKUP_SECRET_ACCESS_KEY`, `BACKUP_REGION` e `BACKUP_PASSPHRASE`.
3. Suba com o perfil:

   ```bash
   docker compose --profile backup up -d
   ```

4. Rode um backup na hora para conferir o acesso ao bucket:

   ```bash
   docker compose --profile backup run --rm backup once
   ```

Se a validação falhar, o serviço registra o erro e interrompe o ciclo antes do envio e da retenção. O log mostra cada envio e cada arquivo removido pela retenção. Uma falha não derruba o laço: tenta de novo no dia seguinte e fica no log.

O serviço grava a hora do último sucesso e da última falha no volume `backup_status`, que a API lê para a página **Saúde da instância**.

## Validar antes de restaurar

Com o bucket e a frase secreta configurados, rode:

```bash
docker compose --profile backup run --rm --no-deps --entrypoint restore.sh backup \
  --validate daily/automata-2026-11-16T030000Z.dump.enc
```

O comando baixa e descriptografa o arquivo, lê o dump completo e devolve erro se houver falha nessas etapas. Ele funciona sem iniciar o PostgreSQL e remove os arquivos temporários ao terminar. A compatibilidade com o banco de destino pode ser confirmada em uma restauração de teste.

## Restauração

Num banco vazio, na mesma versão da imagem da API que gerou o dump ou mais nova:

1. Suba só o banco, com volume novo:

   ```bash
   docker compose up -d db
   ```

2. Escolha o dump e restaure:

   ```bash
   docker compose --profile backup run --rm backup list
   docker compose --profile backup run --rm --entrypoint restore.sh backup daily/automata-2026-11-16T030000Z.dump.enc
   ```

   O `restore.sh` baixa e decifra o backup com a `BACKUP_PASSPHRASE`, valida o dump inteiro e só então abre a conexão com o `POSTGRES_DB`. Se a validação falhar, o comando encerra com erro antes de conectar ao destino. A extensão do pgvector e o schema `ai` do Agno vêm do próprio dump.

3. Ponha no `.env` as mesmas `JWT_PRIVATE_KEY`, `JWT_PUBLIC_KEY` e `MCP_SECRETS_KEY` da instância original e suba o resto:

   ```bash
   docker compose up -d
   ```

   O boot da API roda as migrations que faltarem, se a imagem for mais nova que o dump.

4. Confira o painel: login, lista de agentes, uma execução no modo teste e uma busca de teste numa base.

### Ensaiar com a instância no ar

Num segundo clone, com outro nome de projeto, outra faixa de rede e o painel em outra porta, o ensaio não toca na instância original:

1. Copie o `.env` e acrescente `COMPOSE_PROJECT_NAME=automata-ensaio`, `COMPOSE_SUBNET=172.30.60.0/24`, `WEB_BIND=127.0.0.2` e `EVAL_SCHEDULER_ENABLED=false`. A última é obrigatória: a cópia tem os mesmos agendamentos e destinos da instância e, com o poller ligado, rodaria suítes pagas, mandaria avisos e responderia mensagens de canal de verdade. Não suba o perfil `tls`, porque as portas 80 e 443 são da instância, nem o `backup`, que gravaria e apagaria arquivos no mesmo bucket.
2. Siga os passos acima e apague o ensaio com `docker compose -p automata-ensaio down -v`. Confira o nome do projeto antes: o `-v` apaga o banco dele.

## Teste da restauração

Feito em 2026-11-16 com o banco do ambiente de prints (migration 0058): três backups seguidos com `BACKUP_KEEP_DAILY=2` deixaram os dois mais novos no bucket; o último foi restaurado num `pgvector/pgvector:pg17` vazio. A versão do Alembic, as contagens de `agent_config`, `agent_run`, `ai.agno_sessions`, `knowledge_content` e `audit_event` e os vetores da base bateram com a origem, e `python -m app.migrate` da imagem da API rodou sem nada a aplicar.

### Ensaio da Fase 55

O ensaio usou o checkout `0e8a690`, Postgres 17 com pgvector, dados fictícios e um emulador S3 na rede do projeto Compose. O painel de ensaio ficou acessível apenas em loopback, com TLS local.

- **Build e instalação limpa.** As imagens da API, do painel e do backup foram construídas a partir do código. A API aplicou a migração `0072` em um banco vazio. Pelo painel, o ensaio fez login, publicou e executou um agente e buscou trechos na base com o embedder local.
- **Backup.** O serviço `backup` enviou três dumps cifrados ao bucket local. Com `BACKUP_KEEP_DAILY=2`, listou apenas os dois mais recentes.
- **Restauração.** A tentativa com senha incorreta falhou e deixou o destino vazio. Com a senha correta, o segundo banco preservou a migração, as contagens de agentes, versões, execuções, sessões, documentos e auditoria, e o checksum dos vetores. Depois, a aplicação voltou a fazer login, executar o agente, buscar trechos e decifrar a credencial fictícia do servidor MCP no destino. A revisão e as contagens na origem permaneceram iguais.

Para repetir, use um projeto Compose exclusivo, um bucket local e credenciais fictícias. Escolha o banco de destino antes de chamar `restore.sh` e confira que ele está vazio. Mantenha o banco de origem separado até validar o resultado.

Repita o teste a cada atualização que mude o banco de forma relevante e pelo menos uma vez por trimestre em cada cliente.

### Integridade dos arquivos

O backup atual autentica o conteúdo cifrado e o nome com a data. A validação e a restauração
recusam arquivos adulterados, renomeados e backups anteriores ao formato autenticado.
Confirme a restauração em um destino vazio com um backup gerado pela nova imagem.
