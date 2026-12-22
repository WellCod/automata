#!/usr/bin/env bash
# Exercita o instance.sh com um `docker` falso, num repositório git descartável.
#   bash scripts/tests/instance-test.sh
set -euo pipefail

source_root="$(cd "$(dirname "$0")/../.." && pwd)"
test_dir="$(mktemp -d)"
trap 'rm -rf -- "$test_dir"' EXIT
export DOCKER_CALLS="$test_dir/calls" LC_ALL=C
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_AUTHOR_NAME=teste GIT_AUTHOR_EMAIL=teste@exemplo.com
export GIT_COMMITTER_NAME=teste GIT_COMMITTER_EMAIL=teste@exemplo.com

mkdir "$test_dir/bin"
cat >"$test_dir/bin/docker" <<'DOCKER'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$DOCKER_CALLS"
case "$*" in
  *" pull"*) [ -z "${FAIL_PULL:-}" ] ;;
  *"wget -q -O -"*) echo '{"status":"ok"}' ;;
  *seed_owner.py*) [ -z "${FAIL_SEED:-}" ] ;;
esac
DOCKER
chmod +x "$test_dir/bin/docker"
export PATH="$test_dir/bin:$PATH"

fail() { echo "FALHOU: $*" >&2; cat "$test_dir/output" >&2; exit 1; }
run() { bash scripts/instance.sh "$@" >"$test_dir/output" 2>&1; }

# servidor de origem com duas versões: a segunda muda o compose
mkdir -p "$test_dir/origin/scripts"
cd "$test_dir/origin"
git init -q -b main
cp "$source_root/scripts/instance.sh" scripts/
cp "$source_root/.env.example" .
printf '.env\n.env.*\n!.env.example\n' >.gitignore
echo 'versao: 1' >docker-compose.yml
git add -A && git commit -qm v1 && git tag v1.0.0
echo 'versao: 2' >docker-compose.yml
git commit -qam v2 && git tag v1.1.0

git clone -q "$test_dir/origin" "$test_dir/instance" 2>/dev/null
cd "$test_dir/instance"
git checkout -q v1.0.0

# provision que falha no meio pode ser repetido e mantém as chaves já geradas
export DOMAIN=agentes.exemplo.com OWNER_EMAIL=ti@exemplo.com AUTOMATA_VERSION=v1.0.0
if FAIL_PULL=1 run provision; then fail "provision seguiu depois do pull com erro"; fi
passphrase="$(grep '^BACKUP_PASSPHRASE=' .env)"
if FAIL_SEED=1 run provision; then fail "provision seguiu sem criar o owner"; fi
run provision || fail "provision não foi retomado"
[ "$(grep '^BACKUP_PASSPHRASE=' .env)" = "$passphrase" ] || fail "a retomada trocou as chaves"
grep -q 'Senha provisória' "$test_dir/output" || fail "a senha provisória não apareceu"
if run provision; then fail "provision rodou numa instância pronta"; fi

# upgrade leva junto compose, Caddyfile e scripts, e reconstrói a imagem do backup
echo 'BACKUP_BUCKET=s3://teste/x' >>.env
: >"$DOCKER_CALLS"
run upgrade v1.1.0 || fail "upgrade"
grep -q 'versao: 2' docker-compose.yml || fail "o upgrade não atualizou o compose"
grep -q '^AUTOMATA_VERSION=v1.1.0$' .env || fail "o upgrade não trocou a versão"
grep -q 'build.* backup' "$DOCKER_CALLS" || fail "a imagem do backup não foi reconstruída"
[ "$(grep -c 'run --rm backup once' "$DOCKER_CALLS")" = 1 ] || fail "esperado um backup só"

# arquivo versionado alterado à mão não é sobrescrito
echo 'ajuste local' >>docker-compose.yml
if run upgrade v1.0.0; then fail "upgrade passou por cima de alteração local"; fi
grep -q 'docker-compose.yml' "$test_dir/output" || fail "o erro não disse qual arquivo mudou"
grep -q '^AUTOMATA_VERSION=v1.1.0$' .env || fail "a versão mudou num upgrade recusado"
git checkout -q docker-compose.yml

if run upgrade v9.9.9; then fail "upgrade aceitou uma versão que não existe"; fi
grep -q '^AUTOMATA_VERSION=v1.1.0$' .env || fail "a versão mudou para uma que não existe"

echo "instance.sh: provision retomável e upgrade completo"
