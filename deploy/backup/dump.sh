# Gerar o SQL lê também os blocos de dados, sem abrir conexão com o banco.
validate_dump() {
  pg_restore --exit-on-error --file=/dev/null "$@"
}
