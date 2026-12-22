#!/usr/bin/env bash
# Operação de uma instância de cliente com o docker-compose.yml de produção (OPS-04).
# Não interativo: tudo vem do ambiente ou de argumentos, para rodar por SSH ou CI.
#
#   scripts/instance.sh provision   cria o .env com chaves novas e sobe tudo
#       DOMAIN=agentes.cliente.com OWNER_EMAIL=ti@cliente.com AUTOMATA_VERSION=v1.5.0
#       (opcional: API_DOMAIN=api.cliente.com, BACKUP_BUCKET, BACKUP_ENDPOINT_URL, BACKUP_ACCESS_KEY_ID, BACKUP_SECRET_ACCESS_KEY)
#       Se falhar no meio, rode de novo, corrigindo o que for preciso: as chaves já geradas são mantidas.
#   scripts/instance.sh upgrade v1.6.0   backup, troca arquivos e imagens, sobe e confere o /health
#   scripts/instance.sh backup           um backup agora
#   scripts/instance.sh status           /health da instância
#
# Passo a passo em docs/atualizacao.md e docs/restauracao.md.
set +x
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
COMPOSE=(docker compose -f docker-compose.yml)

# linha do .env que marca um provision ainda não terminado
PENDING="# provision: pendente"

log() { echo "instance: $*"; }
die() { echo "instance: $*" >&2; exit 1; }

profiles() {
  local out=(--profile tls)
  if grep -q '^BACKUP_BUCKET=.\+' .env 2>/dev/null; then out+=(--profile backup); fi
  echo "${out[@]}"
}

set_var() {
  local key="$1" value="$2"
  local line temp
  temp="$(mktemp .env.XXXXXX)"
  {
    while IFS= read -r line || [[ -n "$line" ]]; do
      if [[ "$line" != "$key="* ]]; then
        printf '%s\n' "$line"
      fi
    done <.env
    printf '%s=%s\n' "$key" "$value"
  } >"$temp"
  mv -- "$temp" .env
}

health() {
  local tries="${1:-30}"
  for _ in $(seq "$tries"); do
    if body="$("${COMPOSE[@]}" exec -T web wget -q -O - http://127.0.0.1:3000/api/health 2>/dev/null)"; then
      echo "$body"
      [[ "$body" == *'"status":"ok"'* ]] && return 0
    fi
    sleep 5
  done
  return 1
}

has_backup() { grep -q '^BACKUP_BUCKET=.\+' .env; }

# baixa as imagens da versão do .env, reconstrói a do backup e sobe tudo
start() {
  # shellcheck disable=SC2046
  "${COMPOSE[@]}" $(profiles) pull --ignore-buildable
  # a opção acima pula a API e o painel, que têm build no compose: sem baixar à parte, uma
  # tag que já existe na máquina, como latest, continuaria na imagem velha
  "${COMPOSE[@]}" pull api web || log "sem imagem publicada desta versão: o compose monta do código"
  # a imagem do backup não é publicada: sai dos arquivos desta versão
  if has_backup; then "${COMPOSE[@]}" --profile backup build backup; fi
  # shellcheck disable=SC2046
  "${COMPOSE[@]}" $(profiles) up -d
}

# cria o .env com chaves novas; só vira .env com todas elas, porque a retomada confia nele
create_env() {
  : "${DOMAIN:?defina DOMAIN, o endereço do painel}"
  command -v openssl >/dev/null || die "openssl não encontrado"
  local priv pub db_pass mcp_key passphrase temp
  priv="$(openssl genrsa 2048 2>/dev/null)"
  pub="$(printf '%s\n' "$priv" | openssl rsa -pubout 2>/dev/null)"
  db_pass="$(openssl rand -hex 16)"
  mcp_key="$(openssl rand -base64 32 | tr '+/' '-_')"
  passphrase="$(openssl rand -base64 32)"
  temp="$(mktemp .env.XXXXXX)"
  # o PEM vai entre aspas duplas, com as quebras de linha: é assim que o compose lê
  {
    echo "$PENDING"
    grep -vE '^(JWT_(PRIVATE|PUBLIC)_KEY|POSTGRES_PASSWORD|DATABASE_URL|MCP_SECRETS_KEY|BACKUP_PASSPHRASE|AUTOMATA_VERSION)=' .env.example
    printf 'JWT_PRIVATE_KEY="%s"\nJWT_PUBLIC_KEY="%s"\n' "$priv" "$pub"
    printf 'POSTGRES_PASSWORD=%s\n' "$db_pass"
    printf 'DATABASE_URL=postgresql+psycopg://automata:%s@db:5432/automata\n' "$db_pass"
    printf 'MCP_SECRETS_KEY=%s\nBACKUP_PASSPHRASE=%s\n' "$mcp_key" "$passphrase"
    echo 'AUTOMATA_VERSION=latest'
  } >"$temp"
  chmod 600 "$temp"
  mv -- "$temp" .env
  log ".env criado. Guarde fora desta máquina: JWT_PRIVATE_KEY, MCP_SECRETS_KEY e BACKUP_PASSPHRASE"
}

# o que vem do ambiente vale também na retomada: domínio, versão ou bucket errado é
# justamente o que faz o provision falhar no meio
apply_settings() {
  local key
  if [ -n "${DOMAIN:-}" ]; then
    set_var DOMAIN "$DOMAIN"
    set_var PUBLIC_URL "https://${DOMAIN}"
  fi
  if [ -n "${API_DOMAIN:-}" ]; then
    set_var API_DOMAIN "$API_DOMAIN"
    set_var PUBLIC_BASE_URL "https://${API_DOMAIN}"
  fi
  for key in AUTOMATA_VERSION BACKUP_BUCKET BACKUP_ENDPOINT_URL BACKUP_ACCESS_KEY_ID BACKUP_SECRET_ACCESS_KEY; do
    if [ -n "${!key:-}" ]; then set_var "$key" "${!key}"; fi
  done
}

provision() {
  umask 077
  : "${OWNER_EMAIL:?defina OWNER_EMAIL, o primeiro owner}"
  if [ ! -f .env ]; then
    create_env
  elif grep -qxF "$PENDING" .env; then
    log "retomando um provision que não terminou, com as chaves já geradas"
  else
    die ".env já existe; provision é só para instância nova"
  fi
  apply_settings
  start
  health 40 || die "a instância não ficou saudável; veja docker compose logs api"
  local password
  # a política de senha exige maiúscula e dígito; base64 puro às vezes sai sem dígito
  password="Pv9$(openssl rand -base64 18)"
  "${COMPOSE[@]}" exec -T -e SEED_OWNER_EMAIL="$OWNER_EMAIL" -e SEED_OWNER_PASSWORD="$password" \
    -e SEED_OWNER_MUST_CHANGE=true api python scripts/seed_owner.py
  local temp
  temp="$(mktemp .env.XXXXXX)"
  grep -vxF "$PENDING" .env >"$temp"
  mv -- "$temp" .env
  log "owner $OWNER_EMAIL criado. Senha provisória (troca no primeiro login): $password"
}

backup() {
  grep -q '^BACKUP_BUCKET=.\+' .env || die "BACKUP_BUCKET vazio no .env"
  "${COMPOSE[@]}" --profile backup run --rm backup once
}

# compose, Caddyfile e scripts da versão pedida, quando a instância é um clone do git
check_files() {
  local version="$1" changed
  git rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 0
  changed="$(git diff --name-only HEAD)"
  [ -z "$changed" ] || die "arquivos alterados à mão; desfaça ou guarde antes de atualizar: $changed"
  git fetch --quiet --tags origin || die "não consegui buscar as versões no git"
  git rev-parse -q --verify "refs/tags/$version" >/dev/null || die "a versão $version não existe"
}

upgrade() {
  local version="${1:?informe a versão, por exemplo v1.6.0}"
  [ -f .env ] || die ".env não encontrado"
  check_files "$version"
  if has_backup; then
    backup
  else
    log "sem BACKUP_BUCKET: atualizando sem backup"
  fi
  if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    # o bash já leu este script inteiro: trocar o arquivo não afeta a execução
    git checkout --quiet "refs/tags/$version"
  else
    log "fora de um clone do git: atualize compose, deploy/ e scripts/ à mão"
  fi
  set_var AUTOMATA_VERSION "$version"
  start
  health 40 || die "a versão $version não ficou saudável; para voltar, veja docs/atualizacao.md"
  log "instância em $version"
}

case "${1:-}" in
  provision) provision ;;
  upgrade) upgrade "${2:-}" ;;
  backup) backup ;;
  status) health 1 ;;
  *) die "uso: instance.sh provision | upgrade <versão> | backup | status" ;;
esac
