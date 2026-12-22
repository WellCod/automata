# Backup do banco para um bucket S3 compatível (Fase 52, OPS-01). Mesmo major do servidor:
# pg_dump mais velho que o Postgres recusa o dump.
FROM postgres:17-alpine
RUN apk add --no-cache aws-cli openssl python3
COPY backup.sh restore.sh dump.sh backup_integrity.py /usr/local/bin/
RUN chmod +x /usr/local/bin/backup.sh /usr/local/bin/restore.sh
# volume lido pela API: nasce com o dono deste diretório
RUN install -d -o postgres -g postgres -m 755 /backup-status
USER postgres
ENTRYPOINT ["/usr/local/bin/backup.sh"]
CMD ["loop"]
