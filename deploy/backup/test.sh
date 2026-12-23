#!/bin/sh
# Rode na imagem de backup, como postgres, com --network none.
# o ash do Alpine tem pipefail; a regra só vale para o sh mínimo do POSIX
# shellcheck disable=SC3040
set -eu -o pipefail

scripts="$(cd "$(dirname "$0")" && pwd)"
test_dir=$(mktemp -d)
export TMPDIR="$test_dir/scratch" LC_ALL=C
PGUSER=$(id -un)
export PGUSER PGHOST="$test_dir/socket"
BACKUP_PASSPHRASE=$(openssl rand -hex 16)
export BACKUP_BUCKET="s3://fixture" BACKUP_PASSPHRASE
export FIXTURE_BUCKET="$test_dir/bucket" FIXTURE_CALLS="$test_dir/calls"
FIXTURE_REAL_PG_DUMP=$(command -v pg_dump)
FIXTURE_REAL_PG_RESTORE=$(command -v pg_restore)
export FIXTURE_REAL_PG_DUMP FIXTURE_REAL_PG_RESTORE FIXTURE_RESTORE_STEPS="$test_dir/restore-steps"
export PATH="$test_dir/bin:$PATH"
export BACKUP_STATUS_DIR="$test_dir/status"
mkdir "$TMPDIR" "$PGHOST" "$FIXTURE_BUCKET" "$test_dir/bin" "$BACKUP_STATUS_DIR"
mkdir "$FIXTURE_BUCKET/daily" "$FIXTURE_BUCKET/weekly"

initdb -A trust -D "$test_dir/postgres" >/dev/null
trap 'pg_ctl -D "$test_dir/postgres" -m fast -w stop >/dev/null' EXIT
pg_ctl -D "$test_dir/postgres" -o "-k $PGHOST -c listen_addresses=''" -w start >/dev/null

cat >"$test_dir/bin/aws" <<'EOF'
#!/bin/sh
set -eu
printf '%s\n' "$2" >>"$FIXTURE_CALLS"
case "$2" in
  cp)
    case "$4" in
      s3://fixture/*) cp "$FIXTURE_BUCKET/${4#s3://fixture/}" "$5" ;;
      *)
        echo upload >>"$FIXTURE_RESTORE_STEPS"
        [ "${FAIL_UPLOAD:-0}" = 0 ] || exit 1
        case "$5" in
          s3://fixture/weekly/*)
            if [ "${FAIL_WEEKLY_UPLOAD:-0}" = 1 ]; then
              echo "falha simulada na cópia semanal" >&2
              exit 1
            fi
            ;;
        esac
        cp "$4" "$FIXTURE_BUCKET/${5#s3://fixture/}"
        ;;
    esac
    ;;
  ls)
    listed=0
    for object in "$FIXTURE_BUCKET/${3#s3://fixture/}"*; do
      [ -f "$object" ] || continue
      printf '2000-01-01 00:00:00 %s %s\n' "$(wc -c <"$object")" "$(basename "$object")"
      listed=$((listed + 1))
      if [ "$3" = s3://fixture/daily/ ] && [ "$listed" -eq "${FAIL_DAILY_LIST_AFTER:-0}" ]; then
        echo "falha simulada na listagem diária" >&2
        exit 1
      fi
      if [ "$3" = s3://fixture/weekly/ ] && [ "$listed" -eq "${FAIL_WEEKLY_LIST_AFTER:-0}" ]; then
        echo "falha simulada na listagem semanal" >&2
        exit 1
      fi
    done
    # o AWS CLI sai com 1, sem mensagem, quando o prefixo não tem objeto
    [ "$listed" -gt 0 ] || exit 1
    ;;
  rm) rm "$FIXTURE_BUCKET/${3#s3://fixture/}" ;;
  *) exit 1 ;;
esac
EOF
chmod +x "$test_dir/bin/aws"

cat >"$test_dir/bin/pg_dump" <<'EOF'
#!/bin/sh
set -eu
if [ -n "${FIXTURE_DUMP_FILE:-}" ]; then
  cat "$FIXTURE_DUMP_FILE"
else
  exec "$FIXTURE_REAL_PG_DUMP" "$@"
fi
EOF
chmod +x "$test_dir/bin/pg_dump"

cat >"$test_dir/bin/pg_restore" <<'EOF'
#!/bin/sh
set -eu
for option do
  case "$option" in
    --file=/dev/null) echo validar >>"$FIXTURE_RESTORE_STEPS" ;;
    -d|--dbname|--dbname=*) echo banco >>"$FIXTURE_RESTORE_STEPS" ;;
  esac
done
exec "$FIXTURE_REAL_PG_RESTORE" "$@"
EOF
chmod +x "$test_dir/bin/pg_restore"

export PGDATABASE=nao_existe
if sh "$scripts/backup.sh" once >"$test_dir/output" 2>&1; then
  echo "O backup aceitou um dump com erro" >&2
  exit 1
fi
[ ! -e "$FIXTURE_CALLS" ]
! grep -q 'enviado' "$test_dir/output" || exit 1
[ -s "$BACKUP_STATUS_DIR/last-failure" ]
[ ! -e "$BACKUP_STATUS_DIR/last-success" ]

createdb --maintenance-db=postgres origem
export PGDATABASE=origem
psql -X -v ON_ERROR_STOP=1 -q <<'SQL'
CREATE TABLE a_fixture (mensagem text);
INSERT INTO a_fixture VALUES ('dado fictício');
CREATE TABLE bulk_fixture AS
SELECT number, md5(number::text) AS conteudo FROM generate_series(1, 12000) AS number;
CREATE TABLE z_conflict (mensagem text);
SQL

# O primeiro sleep dispara um único ciclo. O segundo encerra o teste sem espera real.
export FIXTURE_SLEEP="$test_dir/sleep"
cat >"$test_dir/bin/sleep" <<'EOF'
#!/bin/sh
[ ! -e "$FIXTURE_SLEEP" ] || exit 1
touch "$FIXTURE_SLEEP"
EOF
chmod +x "$test_dir/bin/sleep"
: >"$FIXTURE_RESTORE_STEPS"
sh "$scripts/backup.sh" once
[ "$(head -n 2 "$FIXTURE_RESTORE_STEPS")" = "$(printf '%s\n' validar upload)" ]
grep -Eqx '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z' "$BACKUP_STATUS_DIR/last-success"
[ "$(stat -c %a "$BACKUP_STATUS_DIR/last-success")" = 644 ]
set -- "$FIXTURE_BUCKET"/daily/*.dump.enc
backup="daily/$(basename "$1")"

createdb --maintenance-db=postgres destino
export PGDATABASE=destino
psql -X -v ON_ERROR_STOP=1 -q <<'SQL'
CREATE TABLE z_conflict (mensagem text);
INSERT INTO z_conflict VALUES ('registro preservado');
SQL
if sh "$scripts/restore.sh" "$backup" >"$test_dir/output" 2>&1; then
  echo "A restauração aceitou uma tabela conflitante" >&2
  exit 1
fi
grep -q 'already exists' "$test_dir/output"
[ "$(psql -XAtc "SELECT to_regclass('public.a_fixture') IS NULL")" = t ]
[ "$(psql -XAtc 'SELECT mensagem FROM z_conflict')" = 'registro preservado' ]

createdb --maintenance-db=postgres vazio
export PGDATABASE=vazio
: >"$FIXTURE_RESTORE_STEPS"
sh "$scripts/restore.sh" "$backup"
[ "$(cat "$FIXTURE_RESTORE_STEPS")" = "$(printf '%s\n' validar banco)" ]
[ "$(psql -XAtc 'SELECT mensagem FROM a_fixture')" = 'dado fictício' ]
[ "$(psql -XAtc 'SELECT count(*) FROM bulk_fixture')" = 12000 ]

# Use um destino sem conflitos com a origem: a falha precisa vir do arquivo
# ou da frase secreta. O destino tem esquema e dados próprios para comparar.
createdb --maintenance-db=postgres preservacao
export PGDATABASE=preservacao
psql -X -v ON_ERROR_STOP=1 -q <<'SQL'
CREATE TABLE registros (id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY, mensagem text NOT NULL);
INSERT INTO registros (mensagem) VALUES ('registro fictício A'), ('registro fictício B');
SQL

snapshot_destination() {
  # O pg_dump gera um token novo para \restrict e \unrestrict a cada execução.
  pg_dump | sed -e '/^\\restrict /d' -e '/^\\unrestrict /d'
}

assert_destination_unchanged() {
  snapshot_destination >"$test_dir/depois.sql"
  if ! cmp -s "$test_dir/antes.sql" "$test_dir/depois.sql"; then
    echo "O destino foi alterado: $1" >&2
    exit 1
  fi
}

assert_refused() {
  scenario="$1"
  object="$2"
  expected_error="$3"
  shift 3
  : >"$FIXTURE_RESTORE_STEPS"
  if sh "$scripts/restore.sh" "$@" "$object" >"$test_dir/output" 2>&1; then
    echo "A operação aceitou: $scenario" >&2
    exit 1
  fi
  if grep -Eq '^(restaurado |backup validado: )' "$test_dir/output"; then
    echo "A operação registrou sucesso: $scenario" >&2
    exit 1
  fi
  if ! grep -Eq "$expected_error" "$test_dir/output"; then
    echo "A operação falhou em uma etapa inesperada: $scenario" >&2
    exit 1
  fi
  if grep -Fxq banco "$FIXTURE_RESTORE_STEPS"; then
    echo "A operação tentou conectar ao destino: $scenario" >&2
    exit 1
  fi
  assert_destination_unchanged "$scenario"
  echo "Operação recusada antes de conectar e destino intacto: $scenario"
}

snapshot_destination >"$test_dir/antes.sql"
encrypted_size=$(wc -c <"$FIXTURE_BUCKET/$backup")
head -c "$((encrypted_size - 1))" "$FIXTURE_BUCKET/$backup" \
  >"$FIXTURE_BUCKET/daily/truncado.dump.enc"
printf '%s\n' 'conteúdo fictício sem formato de dump' \
  | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_PASSPHRASE \
    -out "$test_dir/invalido.cipher"
python3 "$scripts/backup_integrity.py" seal invalido.dump.enc "$test_dir/invalido.cipher" "$FIXTURE_BUCKET/daily/invalido.dump.enc"

assert_refused 'restaurar backup criptografado truncado' daily/truncado.dump.enc \
  'integridade autenticada'
assert_refused 'restaurar arquivo criptografado com dump inválido' daily/invalido.dump.enc 'pg_restore: error:'
BACKUP_PASSPHRASE="outra-$BACKUP_PASSPHRASE" \
  assert_refused 'restaurar backup válido com frase secreta incorreta' "$backup" \
    'integridade autenticada'

# Confere autenticação do conteúdo e do nome em testes separados.
cp "$FIXTURE_BUCKET/$backup" "$FIXTURE_BUCKET/daily/renomeado.dump.enc"
assert_refused 'validar backup com nome diferente' daily/renomeado.dump.enc 'integridade autenticada' --validate
mkdir "$FIXTURE_BUCKET/alterado"
python3 - "$FIXTURE_BUCKET/$backup" "$FIXTURE_BUCKET/alterado/$(basename "$backup")" <<'PYTHON'
import sys
from pathlib import Path

data = bytearray(Path(sys.argv[1]).read_bytes())
data[len(data) // 2] ^= 1
Path(sys.argv[2]).write_bytes(data)
PYTHON
assert_refused 'validar backup alterado' "alterado/$(basename "$backup")" 'integridade autenticada' --validate

# Sem banco configurado e sem um socket acessível, um backup válido ainda passa.
: >"$FIXTURE_RESTORE_STEPS"
(
  unset PGDATABASE
  PGHOST="$test_dir/sem-postgres" sh "$scripts/restore.sh" --validate "$backup"
) >"$test_dir/output" 2>&1
grep -Fxq "backup validado: $backup" "$test_dir/output"
[ "$(cat "$FIXTURE_RESTORE_STEPS")" = validar ]
assert_destination_unchanged 'validar backup válido'

assert_refused 'validar backup criptografado truncado' daily/truncado.dump.enc \
  'integridade autenticada' --validate
assert_refused 'validar arquivo criptografado com dump inválido' daily/invalido.dump.enc \
  'pg_restore: error:' --validate
BACKUP_PASSPHRASE="outra-$BACKUP_PASSPHRASE" \
  assert_refused 'validar backup com frase secreta incorreta' "$backup" \
    'integridade autenticada' --validate

# O catálogo ainda pode ser listado mesmo quando falta parte dos dados no fim.
python3 "$scripts/backup_integrity.py" open "$(basename "$backup")" "$FIXTURE_BUCKET/$backup" "$test_dir/inteiro.cipher"
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_PASSPHRASE \
  -in "$test_dir/inteiro.cipher" -out "$test_dir/inteiro.dump"
dump_size=$(wc -c <"$test_dir/inteiro.dump")
head -c "$((dump_size - 24))" "$test_dir/inteiro.dump" >"$test_dir/sem-dados.dump"
pg_restore --list "$test_dir/sem-dados.dump" >/dev/null
openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_PASSPHRASE \
  -in "$test_dir/sem-dados.dump" -out "$test_dir/sem-dados.cipher"
python3 "$scripts/backup_integrity.py" seal sem-dados.dump.enc "$test_dir/sem-dados.cipher" "$FIXTURE_BUCKET/daily/sem-dados.dump.enc"
assert_refused 'validar dump com catálogo legível e dados truncados' daily/sem-dados.dump.enc \
  'pg_restore: error:' --validate
assert_refused 'restaurar dump com catálogo legível e dados truncados' daily/sem-dados.dump.enc \
  'pg_restore: error:'
[ "$(cat "$FIXTURE_RESTORE_STEPS")" = validar ]

# O bucket começa acima dos limites para expor qualquer execução indevida da retenção.
export PGDATABASE=origem FIXTURE_BUCKET="$test_dir/bucket-retencao"
export BACKUP_KEEP_DAILY=2 BACKUP_KEEP_WEEKLY=3
mkdir -p "$FIXTURE_BUCKET/daily" "$FIXTURE_BUCKET/weekly"
oldest="automata-2000-01-01T000000Z.dump.enc"
older="automata-2000-01-02T000000Z.dump.enc"
latest="automata-2000-01-03T000000Z.dump.enc"
for prefix in daily weekly; do
  for object in "$oldest" "$older" "$latest"; do
    openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_PASSPHRASE \
      -in "$test_dir/inteiro.dump" -out "$FIXTURE_BUCKET/$prefix/$object"
  done
done

snapshot_bucket() {
  sha256sum "$FIXTURE_BUCKET"/daily/* "$FIXTURE_BUCKET"/weekly/*
}
snapshot_bucket >"$test_dir/bucket-antes"

assert_failed_upload_preserves_backups() {
  backup_mode="$1"
  rm -f "$FIXTURE_SLEEP" "$BACKUP_STATUS_DIR"/last-*
  : >"$FIXTURE_CALLS"
  : >"$FIXTURE_RESTORE_STEPS"
  if FAIL_UPLOAD=1 sh "$scripts/backup.sh" "$backup_mode" >"$test_dir/output" 2>&1; then
    echo "O backup aceitou um upload com erro no modo $backup_mode" >&2
    exit 1
  fi
  if [ "$backup_mode" = loop ]; then
    grep -q 'backup: falhou;' "$test_dir/output"
  fi
  ! grep -q 'backup: enviado ' "$test_dir/output" || exit 1
  [ "$(cat "$FIXTURE_RESTORE_STEPS")" = "$(printf '%s\n' validar upload)" ]
  [ "$(cat "$FIXTURE_CALLS")" = cp ]
  [ "$(ls "$BACKUP_STATUS_DIR")" = last-failure ]
  snapshot_bucket | cmp -s "$test_dir/bucket-antes" -
  echo "Upload de backup válido falhou sem executar retenção no modo $backup_mode"
}

assert_failed_upload_preserves_backups once
assert_failed_upload_preserves_backups loop

assert_invalid_backup_blocked() {
  backup_mode="$1"
  rm -f "$FIXTURE_SLEEP"
  : >"$FIXTURE_CALLS"
  : >"$FIXTURE_RESTORE_STEPS"
  if FIXTURE_DUMP_FILE="$test_dir/sem-dados.dump" \
    sh "$scripts/backup.sh" "$backup_mode" >"$test_dir/output" 2>&1; then
    echo "O backup aceitou um dump inválido no modo $backup_mode" >&2
    exit 1
  fi
  grep -q 'validação do backup falhou' "$test_dir/output"
  ! grep -q 'enviado' "$test_dir/output" || exit 1
  [ "$(cat "$FIXTURE_RESTORE_STEPS")" = validar ]
  [ ! -s "$FIXTURE_CALLS" ]
  snapshot_bucket | cmp -s "$test_dir/bucket-antes" -
  echo "Backup corrompido bloqueado e backups anteriores preservados no modo $backup_mode"
}

assert_invalid_backup_blocked once
assert_invalid_backup_blocked loop

# Fixa o dia da semana para controlar a cópia semanal.
FIXTURE_REAL_DATE=$(command -v date)
export FIXTURE_REAL_DATE
cat >"$test_dir/bin/date" <<'EOF'
#!/bin/sh
if [ "$*" = '-u +%u' ]; then
  echo "${FIXTURE_WEEKDAY:-7}"
else
  exec "$FIXTURE_REAL_DATE" "$@"
fi
EOF
chmod +x "$test_dir/bin/date"

# Instância nova: o prefixo semanal ainda não tem nenhum objeto.
full_bucket="$FIXTURE_BUCKET"
export FIXTURE_BUCKET="$test_dir/bucket-novo"
mkdir -p "$FIXTURE_BUCKET/daily" "$FIXTURE_BUCKET/weekly"
# sem o volume de estado o backup não pode falhar
BACKUP_STATUS_DIR="$test_dir/sem-volume" FIXTURE_WEEKDAY=2 sh "$scripts/backup.sh" once
sh "$scripts/backup.sh" list >"$test_dir/output"
grep -q 'automata-' "$test_dir/output"
[ -z "$(ls -A "$FIXTURE_BUCKET/weekly")" ]
export FIXTURE_BUCKET="$full_bucket"
echo "Primeiro backup de uma instância nova terminou com sucesso"

# A listagem diária devolve entradas, mas termina com erro após receber o backup.
: >"$FIXTURE_CALLS"
: >"$FIXTURE_RESTORE_STEPS"
if FIXTURE_WEEKDAY=2 FAIL_DAILY_LIST_AFTER=3 \
  sh "$scripts/backup.sh" once >"$test_dir/falha-listagem.log" 2>&1; then
  echo "O comando terminou com sucesso após falha de listagem" >&2
  exit 1
fi
grep -q 'backup: enviado daily/' "$test_dir/falha-listagem.log"
grep -q 'falha simulada na listagem diária' "$test_dir/falha-listagem.log"
[ "$(cat "$FIXTURE_CALLS")" = "$(printf '%s\n' cp ls)" ]
[ "$(cat "$FIXTURE_RESTORE_STEPS")" = "$(printf '%s\n' validar upload)" ]
sha256sum -c "$test_dir/bucket-antes" >/dev/null

set -- "$FIXTURE_BUCKET"/daily/*
[ "$#" -eq 4 ]
new_list_failure_path="$4"
[ -s "$new_list_failure_path" ]
set -- "$FIXTURE_BUCKET"/weekly/*
[ "$#" -eq 3 ]
sh "$scripts/restore.sh" --validate "daily/$(basename "$new_list_failure_path")"
echo "Falha na listagem diária: nenhuma exclusão, seis backups anteriores intactos e novo diário válido"

rm "$new_list_failure_path"
snapshot_bucket | cmp -s "$test_dir/bucket-antes" -

# Aceita o upload diário e recusa só a cópia semanal.
rm -f "$FIXTURE_SLEEP"
: >"$FIXTURE_CALLS"
: >"$FIXTURE_RESTORE_STEPS"
if FAIL_WEEKLY_UPLOAD=1 sh "$scripts/backup.sh" loop >"$test_dir/falha-semanal.log" 2>&1; then
  echo "O backup aceitou uma falha de envio semanal" >&2
  exit 1
fi
grep -q 'falha simulada na cópia semanal' "$test_dir/falha-semanal.log"
grep -q 'backup: falhou;' "$test_dir/falha-semanal.log"
! grep -q 'backup: enviado ' "$test_dir/falha-semanal.log" || exit 1
[ "$(cat "$FIXTURE_CALLS")" = "$(printf '%s\n' cp cp)" ]
[ "$(cat "$FIXTURE_RESTORE_STEPS")" = "$(printf '%s\n' validar upload upload)" ]
sha256sum -c "$test_dir/bucket-antes" >/dev/null

set -- "$FIXTURE_BUCKET"/daily/*
[ "$#" -eq 4 ]
new_daily_path="$4"
new_daily=$(basename "$new_daily_path")
[ -s "$new_daily_path" ]
[ ! -e "$FIXTURE_BUCKET/weekly/$new_daily" ]
set -- "$FIXTURE_BUCKET"/weekly/*
[ "$#" -eq 3 ]
sh "$scripts/restore.sh" --validate "daily/$new_daily"
echo "Cópia semanal recusada depois do diário: sem retenção, seis anteriores intactos e novo diário válido"

# Repõe o estado inicial do bucket simulado para o cenário de sucesso.
rm "$new_daily_path"
snapshot_bucket | cmp -s "$test_dir/bucket-antes" -
rm -f "$FIXTURE_SLEEP"
: >"$FIXTURE_CALLS"
: >"$FIXTURE_RESTORE_STEPS"
if sh "$scripts/backup.sh" loop >"$test_dir/output" 2>&1; then
  echo "O ciclo de teste deveria encerrar no segundo sleep" >&2
  exit 1
fi
grep -q 'backup: enviado daily/' "$test_dir/output"
! grep -q 'backup: falhou;' "$test_dir/output" || exit 1
[ "$(head -n 2 "$FIXTURE_RESTORE_STEPS")" = "$(printf '%s\n' validar upload)" ]
[ "$(cat "$FIXTURE_CALLS")" = "$(printf '%s\n' cp cp ls rm rm ls rm)" ]

set -- "$FIXTURE_BUCKET"/daily/*
[ "$#" -eq 2 ]
[ "$(basename "$1")" = "$latest" ]
new_backup=$(basename "$2")
[ -s "$2" ]

set -- "$FIXTURE_BUCKET"/weekly/*
[ "$#" -eq 3 ]
[ "$(basename "$1")" = "$older" ]
[ "$(basename "$2")" = "$latest" ]
[ "$(basename "$3")" = "$new_backup" ]
cmp -s "$FIXTURE_BUCKET/daily/$new_backup" "$3"
sh "$scripts/restore.sh" --validate "daily/$new_backup"
echo "Backup válido enviado e somente os arquivos mais antigos acima dos limites foram removidos"

# O quarto semanal antigo faz a resposta parcial exceder o limite semanal.
seed="$FIXTURE_BUCKET/daily/$new_backup"
export FIXTURE_BUCKET="$test_dir/bucket-falha-listagem-semanal"
mkdir -p "$FIXTURE_BUCKET/daily" "$FIXTURE_BUCKET/weekly"
for prefix in daily weekly; do
  for object in "$oldest" "$older" "$latest"; do
    cp "$seed" "$FIXTURE_BUCKET/$prefix/$object"
  done
done
cp "$seed" "$FIXTURE_BUCKET/weekly/automata-1999-12-31T000000Z.dump.enc"
sha256sum "$FIXTURE_BUCKET"/weekly/* >"$test_dir/semanais-antes"

: >"$FIXTURE_CALLS"
: >"$FIXTURE_RESTORE_STEPS"
if FAIL_WEEKLY_LIST_AFTER=4 sh "$scripts/backup.sh" once \
  >"$test_dir/falha-listagem-semanal.log" 2>&1; then
  echo "O comando terminou com sucesso após falha de listagem semanal" >&2
  exit 1
fi
grep -q 'backup: enviado daily/' "$test_dir/falha-listagem-semanal.log"
grep -q 'falha simulada na listagem semanal' "$test_dir/falha-listagem-semanal.log"
[ "$(cat "$FIXTURE_CALLS")" = "$(printf '%s\n' cp cp ls rm rm ls)" ]
[ "$(cat "$FIXTURE_RESTORE_STEPS")" = "$(printf '%s\n' validar upload upload)" ]

set -- "$FIXTURE_BUCKET"/daily/*
[ "$#" -eq 2 ]
[ "$(basename "$1")" = "$latest" ]
new_backup=$(basename "$2")
[ -s "$2" ]
sha256sum -c "$test_dir/semanais-antes" >/dev/null
set -- "$FIXTURE_BUCKET"/weekly/*
[ "$#" -eq 5 ]
[ "$(basename "$5")" = "$new_backup" ]
cmp -s "$FIXTURE_BUCKET/daily/$new_backup" "$FIXTURE_BUCKET/weekly/$new_backup"
sh "$scripts/restore.sh" --validate "daily/$new_backup"
sh "$scripts/restore.sh" --validate "weekly/$new_backup"
echo "Falha na listagem semanal após retenção diária: quatro semanais anteriores intactos, novas cópias válidas"

[ -z "$(ls -A "$TMPDIR")" ]
echo "Backup, validação e restauração passaram nos cenários de falha e sucesso"
