#!/bin/sh
# Valida ou restaura um dump do bucket. Passo a passo em docs/restauracao.md.
# Mesmas variáveis do backup.sh; só a restauração precisa de PGDATABASE.
set -eu

mode=restore
if [ "${1:-}" = "--validate" ]; then
  mode=validate
  shift
fi
if [ "$#" -ne 1 ] || [ -z "$1" ]; then
  echo "uso: restore.sh [--validate] caminho-do-dump-no-bucket" >&2
  exit 2
fi
object="$1"
if [ "$mode" = restore ]; then
  : "${PGDATABASE:?informe um banco de destino vazio em PGDATABASE}"
fi
: "${BACKUP_BUCKET:?defina BACKUP_BUCKET}"
: "${BACKUP_PASSPHRASE:?defina BACKUP_PASSPHRASE}"
BUCKET="${BACKUP_BUCKET%/}"
restore_dir=$(mktemp -d)
encrypted_dump="$restore_dir/restore.enc"
dump="$restore_dir/restore.dump"
trap 'rm -f "$encrypted_dump" "$dump"; rmdir "$restore_dir"' EXIT

if [ -n "${BACKUP_ENDPOINT_URL:-}" ]; then
  aws --endpoint-url "$BACKUP_ENDPOINT_URL" s3 cp --only-show-errors "$BUCKET/$object" "$encrypted_dump"
else
  aws s3 cp --only-show-errors "$BUCKET/$object" "$encrypted_dump"
fi
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_PASSPHRASE \
  -in "$encrypted_dump" -out "$dump"
if [ "$mode" = validate ]; then
  # Gerar o SQL lê também os blocos de dados do arquivo, sem abrir conexão.
  pg_restore --exit-on-error --file=/dev/null "$dump"
  echo "backup validado: $object"
  exit 0
fi
# a extensão do pgvector é criada pelo próprio dump
pg_restore --no-owner --no-privileges --single-transaction -d "$PGDATABASE" "$dump"
echo "restaurado $object em $PGDATABASE"
