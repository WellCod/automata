#!/bin/sh
# Dump diário do Postgres para um bucket S3 compatível, com retenção.
#   backup.sh loop   roda todo dia na hora BACKUP_HOUR (UTC)
#   backup.sh once   um dump agora
#   backup.sh list   dumps guardados no bucket
# Variáveis: PGHOST, PGUSER, PGPASSWORD, PGDATABASE, BACKUP_BUCKET (s3://bucket/prefixo),
# BACKUP_ENDPOINT_URL (vazio = AWS), AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY,
# AWS_DEFAULT_REGION, BACKUP_PASSPHRASE (cifra o arquivo), BACKUP_KEEP_DAILY (7),
# BACKUP_KEEP_WEEKLY (4), BACKUP_HOUR (3), BACKUP_STATUS_DIR (/backup-status).
# O ash da imagem Alpine propaga falhas de qualquer etapa do dump cifrado.
# o ash do Alpine tem pipefail; a regra só vale para o sh mínimo do POSIX
# shellcheck disable=SC3040
set -eu -o pipefail
. "$(dirname "$0")/dump.sh"

: "${BACKUP_BUCKET:?defina BACKUP_BUCKET, por exemplo s3://empresa-backups/automata}"
: "${BACKUP_PASSPHRASE:?defina BACKUP_PASSPHRASE: o dump tem dado pessoal e sai cifrado}"
KEEP_DAILY="${BACKUP_KEEP_DAILY:-7}"
KEEP_WEEKLY="${BACKUP_KEEP_WEEKLY:-4}"
HOUR="${BACKUP_HOUR:-3}"
BUCKET="${BACKUP_BUCKET%/}"
STATUS_DIR="${BACKUP_STATUS_DIR:-/backup-status}"

aws_s3() {
  if [ -n "${BACKUP_ENDPOINT_URL:-}" ]; then
    aws --endpoint-url "$BACKUP_ENDPOINT_URL" s3 "$@"
  else
    aws s3 "$@"
  fi
}

log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) backup: $*"; }

# Grava a hora do último sucesso ou da última falha no volume que a API lê para a página
# de saúde (ADR-0053). Sem o volume, ou com ele cheio, o backup segue do mesmo jeito.
record_status() {
  [ -d "$STATUS_DIR" ] || return 0
  # troca atômica: a API nunca lê um arquivo pela metade
  if ! { date -u +%Y-%m-%dT%H:%M:%SZ >"$STATUS_DIR/.$1.new" \
    && chmod 644 "$STATUS_DIR/.$1.new" \
    && mv -f "$STATUS_DIR/.$1.new" "$STATUS_DIR/$1"; } 2>/dev/null; then
    log "não gravei $1 em $STATUS_DIR; a página de saúde fica desatualizada"
  fi
}

# Conteúdo de um prefixo. O `aws s3 ls` sai com 1 e sem mensagem quando não há objeto,
# o caso do weekly/ até o primeiro domingo; erro de verdade sempre traz mensagem.
list_prefix() (
  errors=$(mktemp) || exit 1
  trap 'rm -f "$errors"' EXIT
  status=0
  found=$(aws_s3 ls "$BUCKET/$1/" 2>"$errors") || status=$?
  if [ "$status" -ne 0 ] && { [ -n "$found" ] || [ -s "$errors" ]; }; then
    cat "$errors" >&2
    exit "$status"
  fi
  printf '%s\n' "$found"
)

# apaga os mais antigos de um prefixo, mantendo os N mais recentes (nome com data ordena)
prune() {
  prefix="$1"
  keep="$2"
  listing=$(list_prefix "$prefix") || return 1
  printf '%s\n' "$listing" | awk '$4 ~ /\.dump\.enc$/ {print $4}' | sort -r \
    | tail -n +"$((keep + 1))" | while read -r old; do
      aws_s3 rm "$BUCKET/$prefix/$old" >/dev/null || return 1
      log "removido $prefix/$old"
    done
}

once() (
  stamp="$(date -u +%Y-%m-%dT%H%M%SZ)" || exit 1
  name="automata-$stamp.dump.enc"
  backup_dir=$(mktemp -d) || exit 1
  encrypted_dump="$backup_dir/$name"
  raw_cipher="$backup_dir/cipher"
  checked_cipher="$backup_dir/checked"
  trap 'rm -f "$encrypted_dump" "$raw_cipher" "$checked_cipher"; rmdir "$backup_dir"' EXIT
  # O modo agendado chama once em um teste condicional. Verifique cada etapa
  # explicitamente, pois o shell desativa set -e nesse contexto.
  pg_dump -Fc --no-owner --no-privileges \
    | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_PASSPHRASE -out "$raw_cipher" || exit 1
  backup_integrity seal "$name" "$raw_cipher" "$encrypted_dump" || exit 1
  if ! backup_integrity open "$name" "$encrypted_dump" "$checked_cipher" ||
     ! openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_PASSPHRASE \
    -in "$checked_cipher" | validate_dump; then
    log "validação do backup falhou: $name"
    exit 1
  fi
  size="$(wc -c <"$encrypted_dump")" || exit 1
  aws_s3 cp --only-show-errors "$encrypted_dump" "$BUCKET/daily/$name" || exit 1
  # domingo também vira semanal
  if [ "$(date -u +%u)" = "7" ]; then
    aws_s3 cp --only-show-errors "$encrypted_dump" "$BUCKET/weekly/$name" || exit 1
  fi
  log "enviado daily/$name ($size bytes)"
  # o dump já está a salvo; uma falha na retenção abaixo ainda registra a rodada como falha
  record_status last-success
  prune daily "$KEEP_DAILY" || exit 1
  prune weekly "$KEEP_WEEKLY"
)

run_once() {
  if once; then return 0; fi
  record_status last-failure
  return 1
}

loop() {
  log "agendado para as ${HOUR}h UTC, guardando $KEEP_DAILY diários e $KEEP_WEEKLY semanais"
  while true; do
    now="$(date -u +%s)"
    today="$(date -u +%Y-%m-%d)"
    target="$(date -u -d "$today $(printf %02d "$HOUR"):00:00" +%s)"
    [ "$target" -le "$now" ] && target=$((target + 86400))
    sleep $((target - now))
    run_once || log "falhou; tenta de novo amanhã"
  done
}

case "${1:-loop}" in
  once) run_once ;;
  list) list_prefix daily; list_prefix weekly ;;
  loop) loop ;;
  *) echo "uso: backup.sh [once|loop|list]" >&2; exit 2 ;;
esac
