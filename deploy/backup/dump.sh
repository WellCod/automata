# shellcheck shell=sh
# Gerar o SQL lê também os blocos de dados, sem abrir conexão com o banco.
validate_dump() {
  pg_restore --exit-on-error --file=/dev/null "$@"
}

# O helper usa o mesmo diretório dos scripts, tanto na imagem quanto no teste.
backup_integrity() {
  python3 "$(dirname "$0")/backup_integrity.py" "$@"
}
