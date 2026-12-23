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
  "info --format"*) echo / ;;
  *"ps --status running -q caddy"*) [ -n "${CADDY_DOWN:-}" ] || echo abc123 ;;
  "image inspect"*|"manifest inspect"*) [ -z "${NO_IMAGE:-}" ] ;;
esac
DOCKER
chmod +x "$test_dir/bin/docker"
openssl_real="$(command -v openssl)"
export openssl_real
cat >"$test_dir/bin/openssl" <<'OPENSSL'
#!/usr/bin/env bash
case "$*" in
  "rand -base64"*) [ -z "${FAIL_RAND:-}" ] || exit 1 ;;
esac
exec "$openssl_real" "$@"
OPENSSL
chmod +x "$test_dir/bin/openssl"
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

export DOMAIN=agentes.exemplo.com OWNER_EMAIL=ti@exemplo.com AUTOMATA_VERSION=v1.0.0

# chave que não foi gerada não pode sobrar vazia num .env que a retomada aceitaria
if FAIL_RAND=1 run provision; then fail "provision seguiu sem gerar as chaves"; fi
[ ! -f .env ] || fail "ficou um .env incompleto"

# provision que falha no meio pode ser repetido: mantém as chaves e aceita a correção
if DOMAIN=errado.exemplo.com AUTOMATA_VERSION=v0.0.1 FAIL_PULL=1 run provision; then fail "provision seguiu depois do pull com erro"; fi
passphrase="$(grep '^BACKUP_PASSPHRASE=' .env)"
if FAIL_SEED=1 run provision; then fail "provision seguiu sem criar o owner"; fi
run provision || fail "provision não foi retomado"
[ "$(grep '^BACKUP_PASSPHRASE=' .env)" = "$passphrase" ] || fail "a retomada trocou as chaves"
grep -q '^DOMAIN=agentes.exemplo.com$' .env || fail "a retomada manteve o domínio errado"
grep -q '^PUBLIC_URL=https://agentes.exemplo.com$' .env || fail "a retomada manteve a URL errada"
grep -q '^AUTOMATA_VERSION=v1.0.0$' .env || fail "a retomada manteve a versão errada"
grep -q 'Senha provisória' "$test_dir/output" || fail "a senha provisória não apareceu"
if run provision; then fail "provision rodou numa instância pronta"; fi

# upgrade leva junto compose, Caddyfile e scripts, e reconstrói a imagem do backup
echo 'BACKUP_BUCKET=s3://teste/x' >>.env
: >"$DOCKER_CALLS"
run upgrade v1.1.0 || fail "upgrade"
grep -q 'versao: 2' docker-compose.yml || fail "o upgrade não atualizou o compose"
grep -q '^AUTOMATA_VERSION=v1.1.0$' .env || fail "o upgrade não trocou a versão"
grep -q 'pull api web$' "$DOCKER_CALLS" || fail "as imagens da API e do painel não foram baixadas"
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

# doctor: comandos do servidor trocados por falsos, porque o resultado depende da máquina
cat >"$test_dir/bin/stat" <<'STAT'
#!/usr/bin/env bash
echo "${ENV_MODE:-600}"
STAT
cat >"$test_dir/bin/df" <<'DF'
#!/usr/bin/env bash
printf 'Filesystem 1024-blocks Used Available Capacity Mounted\n/dev/sda 1 1 %s 1%% /\n' "${FREE_KB:-52428800}"
DF
cat >"$test_dir/bin/getent" <<'GETENT'
#!/usr/bin/env bash
[ "$2" != "${NO_DNS:-}" ] || exit 2
echo '203.0.113.10 STREAM'
GETENT
cat >"$test_dir/bin/ss" <<'SS'
#!/usr/bin/env bash
if [ -n "${PORT_TAKEN:-}" ]; then echo 'LISTEN 0 511 0.0.0.0:80'; fi
SS
cat >"$test_dir/bin/openssl" <<'OPENSSL'
#!/usr/bin/env bash
case "$1" in
  s_client) [ -z "${BAD_TLS:-}" ] && echo certificado ;;
  x509) cat >/dev/null; [ -z "${EXPIRING:-}" ] ;;
esac
OPENSSL
chmod +x "$test_dir"/bin/*

says() { grep -q "$1" "$test_dir/output" || fail "o doctor não disse: $1"; }
echo 'ANTHROPIC_API_KEY=segredo-de-teste-123' >>.env
cp .env "$test_dir/env-antes"
: >"$DOCKER_CALLS"
run doctor || fail "o doctor recusou uma instância saudável"
says 'nenhuma falha encontrada'
cmp -s .env "$test_dir/env-antes" || fail "o doctor mudou o .env"
[ -z "$(git status --porcelain)" ] || fail "o doctor deixou arquivo no clone"
if [ -n "$(grep -Ev '^(info|image inspect|manifest inspect)|ps --status' "$DOCKER_CALLS")" ]; then
  fail "o doctor chamou um comando do Docker que não é de leitura"
fi
for key in ANTHROPIC_API_KEY POSTGRES_PASSWORD MCP_SECRETS_KEY BACKUP_PASSPHRASE; do
  secret="$(sed -n "s/^$key=//p" .env | tail -n 1)"
  if grep -qF -- "$secret" "$test_dir/output"; then fail "o doctor imprimiu $key"; fi
done

if ENV_MODE=644 run doctor; then fail "aceitou .env aberto"; fi
says 'permissão 644'
if NO_DNS=agentes.exemplo.com run doctor; then fail "aceitou domínio sem DNS"; fi
says 'agentes.exemplo.com não resolve'
if BAD_TLS=1 run doctor; then fail "aceitou certificado inválido"; fi
says 'não entregou um certificado válido'
if FREE_KB=1000000 run doctor; then fail "aceitou disco cheio"; fi
if NO_IMAGE=1 run doctor; then fail "aceitou imagem que não existe"; fi
if CADDY_DOWN=1 PORT_TAKEN=1 run doctor; then fail "aceitou porta ocupada"; fi
says 'porta 80 ocupada'
CADDY_DOWN=1 run doctor || fail "Caddy parado com portas livres é atenção, não falha"
says 'TLS de agentes.exemplo.com não conferido'
EXPIRING=1 run doctor || fail "certificado perto de vencer é atenção, não falha"
says 'vence em menos de 14 dias'
sed -i 's/^MCP_SECRETS_KEY=.*/MCP_SECRETS_KEY=   # preencha/' .env
if run doctor; then fail "aceitou variável obrigatória vazia"; fi
says 'sem valor em: MCP_SECRETS_KEY'

echo "instance.sh: provision retomável, upgrade completo e doctor só de leitura"
