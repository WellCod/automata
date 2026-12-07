#!/bin/sh
# Restaura um dump do bucket num banco vazio. Passo a passo em docs/restauracao.md.
#   restore.sh daily/automata-2026-11-16T030000Z.dump.enc
# Mesmas variáveis do backup.sh; PGDATABASE precisa existir e estar vazio.
set -eu

: "${1:?informe o caminho do dump no bucket, por exemplo daily/automata-....dump.enc}"
: "${BACKUP_BUCKET:?defina BACKUP_BUCKET}"
: "${BACKUP_PASSPHRASE:?defina BACKUP_PASSPHRASE}"
BUCKET="${BACKUP_BUCKET%/}"
restore_dir=$(mktemp -d)
encrypted_dump="$restore_dir/restore.enc"
dump="$restore_dir/restore.dump"
trap 'rm -f "$encrypted_dump" "$dump"; rmdir "$restore_dir"' EXIT

if [ -n "${BACKUP_ENDPOINT_URL:-}" ]; then
  aws --endpoint-url "$BACKUP_ENDPOINT_URL" s3 cp --only-show-errors "$BUCKET/$1" "$encrypted_dump"
else
  aws s3 cp --only-show-errors "$BUCKET/$1" "$encrypted_dump"
fi
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_PASSPHRASE \
  -in "$encrypted_dump" -out "$dump"
# a extensão do pgvector é criada pelo próprio dump
pg_restore --no-owner --no-privileges --single-transaction -d "$PGDATABASE" "$dump"
echo "restaurado $1 em $PGDATABASE"
