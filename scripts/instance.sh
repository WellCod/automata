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
#   scripts/instance.sh doctor           confere .env, DNS, portas, TLS, espaço e imagem, sem mudar nada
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

doctor_failures=0
ok() { echo "  ok       $*"; }
warn() { echo "  atenção  $*"; }
bad() { echo "  falha    $*"; doctor_failures=$((doctor_failures + 1)); }

# Valor de uma variável do .env, sem aspas nem comentário. Só para testar se está
# preenchida ou para endereço e versão: segredo nunca vai para a saída.
env_value() {
  local value
  value="$(sed -n "s/^$1=//p" .env | tail -n 1)"
  value="${value%%[[:space:]]#*}"
  value="$(printf '%s' "$value" | tr -d "\"'\r" | sed 's/[[:space:]]*$//')"
  printf '%s' "$value"
}

doctor_env() {
  local key mode missing=()
  for key in POSTGRES_PASSWORD DATABASE_URL JWT_PRIVATE_KEY JWT_PUBLIC_KEY MCP_SECRETS_KEY DOMAIN PUBLIC_URL; do
    [ -n "$(env_value "$key")" ] || missing+=("$key")
  done
  if [ "${#missing[@]}" -gt 0 ]; then bad ".env sem valor em: ${missing[*]}"; else ok ".env com o obrigatório preenchido"; fi
  if [[ "$(env_value DATABASE_URL)" == *"<password>"* ]]; then bad "DATABASE_URL ainda tem a senha de exemplo"; fi
  if grep -qxF "$PENDING" .env; then bad "o provision não terminou; rode de novo"; fi
  mode="$(stat -c %a .env 2>/dev/null || true)"
  if [ "$mode" = 600 ] || [ "$mode" = 400 ]; then
    ok ".env legível só pelo dono"
  else
    bad ".env com permissão ${mode:-desconhecida}; rode chmod 600 .env"
  fi
  if [ -z "$(env_value ANTHROPIC_API_KEY)$(env_value OPENAI_API_KEY)$(env_value EXTRA_MODELS)" ]; then
    warn "nenhuma chave de modelo: os agentes não respondem"
  fi
  if ! has_backup; then
    warn "BACKUP_BUCKET vazio: a instância está sem backup"
  elif [ -z "$(env_value BACKUP_PASSPHRASE)" ]; then
    bad "BACKUP_BUCKET sem BACKUP_PASSPHRASE: o backup não sobe"
  fi
}

doctor_ports() {
  local port listening
  if [ -n "$("${COMPOSE[@]}" --profile tls ps --status running -q caddy 2>/dev/null)" ]; then
    caddy_running=true
    ok "portas 80 e 443 com o Caddy desta instância"
    return 0
  fi
  if ! command -v ss >/dev/null; then
    warn "Caddy parado e sem o comando ss: não dá para ver quem usa as portas 80 e 443"
    return 0
  fi
  for port in 80 443; do
    listening="$(ss -Hltn "sport = :$port" 2>/dev/null || true)"
    if [ -n "$listening" ]; then
      bad "porta $port ocupada por outro programa: o Caddy não vai subir"
    else
      warn "porta $port livre, com o Caddy parado"
    fi
  done
}

# DNS e certificado de um endereço público da instância
doctor_host() {
  local host="$1" address certificate
  address="$(getent ahosts "$host" 2>/dev/null | awk 'NR == 1 {print $1}' || true)"
  if [ -z "$address" ]; then
    bad "$host não resolve no DNS: sem ele não há certificado"
    return 0
  fi
  ok "$host aponta para $address (confira se é este servidor)"
  if [ "$caddy_running" != true ]; then
    warn "TLS de $host não conferido: o Caddy está parado"
    return 0
  fi
  # -verify_return_error: certificado vencido, de outro nome ou autoassinado não passa
  if ! certificate="$(timeout 15 openssl s_client -connect "$host:443" -servername "$host" \
    -verify_hostname "$host" -verify_return_error </dev/null 2>/dev/null)"; then
    bad "$host não entregou um certificado válido na porta 443; veja o firewall e docker compose logs caddy"
  elif ! printf '%s\n' "$certificate" | openssl x509 -noout -checkend 1209600 >/dev/null 2>&1; then
    # o Caddy renova com 30 dias de folga: chegar a 14 quer dizer que a renovação falhou
    warn "certificado de $host vence em menos de 14 dias"
  else
    ok "certificado de $host válido"
  fi
}

doctor_disk() {
  local directory free_kb free_gb
  directory="$(docker info --format '{{.DockerRootDir}}' 2>/dev/null || true)"
  [ -d "$directory" ] || directory=.
  free_kb="$(df -Pk "$directory" | awk 'NR == 2 {print $4}')"
  free_gb=$((free_kb / 1048576))
  # uma atualização baixa as imagens novas com as antigas ainda no disco
  if [ "$free_gb" -lt 2 ]; then
    bad "só $free_gb GB livres no disco do Docker"
  elif [ "$free_gb" -lt 5 ]; then
    warn "$free_gb GB livres no disco do Docker: pouco para uma atualização"
  else
    ok "$free_gb GB livres no disco do Docker"
  fi
}

doctor_images() {
  local version service image
  version="$(env_value AUTOMATA_VERSION)"
  if [ -z "$version" ] || [ "$version" = latest ]; then
    warn "AUTOMATA_VERSION sem versão fixa: uma atualização pode vir sem querer"
    version=latest
  fi
  for service in api web; do
    image="ghcr.io/wellcod/automata-$service:$version"
    if docker image inspect "$image" >/dev/null 2>&1; then
      ok "imagem $image nesta máquina"
    elif docker manifest inspect "$image" >/dev/null 2>&1; then
      ok "imagem $image disponível no registro"
    else
      bad "imagem $image não está na máquina nem no registro"
    fi
  done
}

# O que o painel não vê (ADR-0053). Só lê: não muda arquivo, container nem rede.
# Sai com 1 se achar alguma falha; "atenção" não conta.
doctor() {
  local key host caddy_running=false
  [ -f .env ] || die ".env não encontrado; comece por instance.sh provision"
  doctor_env
  if docker info >/dev/null 2>&1; then
    doctor_ports
    doctor_disk
    doctor_images
  else
    bad "o Docker não responde para este usuário"
  fi
  for key in DOMAIN API_DOMAIN; do
    host="$(env_value "$key")"
    if [ -n "$host" ]; then doctor_host "$host"; fi
  done
  [ "$doctor_failures" -eq 0 ] || die "$doctor_failures falha(s) acima"
  log "nenhuma falha encontrada"
}

case "${1:-}" in
  provision) provision ;;
  upgrade) upgrade "${2:-}" ;;
  backup) backup ;;
  status) health 1 ;;
  doctor) doctor ;;
  *) die "uso: instance.sh provision | upgrade <versão> | backup | status | doctor" ;;
esac
