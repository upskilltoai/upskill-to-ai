# The nightly backup's image: Postgres's own pg_dump, curl, and backup.sh.
# Separate from the app's image, so the public website carries no database
# tools. Built and pushed by hand, not by CI, so a problem here can't block a
# release: rebuild it when backup.sh or the Postgres version changes.
#
# The major version must match production's Postgres (16). An older pg_dump
# refuses to dump a newer server, and a newer one can write a file that
# Postgres 16 can't restore cleanly.
FROM postgres:16-alpine@sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93

RUN apk add --no-cache curl

COPY --chmod=755 backup.sh /usr/local/bin/backup.sh

# An unprivileged user that comes with the Postgres image.
USER postgres

# Replaces the base image's entrypoint, which would start a database server.
ENTRYPOINT ["/usr/local/bin/backup.sh"]
CMD []
