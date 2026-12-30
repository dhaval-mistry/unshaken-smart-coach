# The same PostgreSQL version as the database, and rclone to copy files to the storage.
FROM postgres:17-alpine
RUN apk add --no-cache rclone
COPY --chmod=755 backup.sh /usr/local/bin/backup
# All settings come from the environment, so there is no settings file.
ENV RCLONE_CONFIG=/dev/null RCLONE_RETRIES=2 RCLONE_LOW_LEVEL_RETRIES=2 RCLONE_CONTIMEOUT=10s RCLONE_TIMEOUT=30s
USER postgres
ENTRYPOINT ["backup"]
CMD ["nightly"]
