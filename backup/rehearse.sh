#!/bin/sh
# Proves the backup image works, on this machine only: dumps the local
# database with it, restores the file into a throwaway database, and compares
# row counts table by table. Run with `make backup-rehearsal`.
set -eu

db() { docker compose exec -T db "$@"; }

count_rows() {  # $1: database. Prints "table count" lines.
    db psql -U upskill -d "$1" -At -F ' ' -v ON_ERROR_STOP=1 -c "
        select table_name, (xpath('/row/n/text()', query_to_xml(
            format('select count(*) as n from public.%I', table_name), false, true, '')))[1]
        from information_schema.tables
        where table_schema = 'public' and table_type = 'BASE TABLE' order by 1"
}

work=$(mktemp -d)
scratch=backup_rehearsal
trap 'rm -rf "$work"; db dropdb -U upskill --if-exists "$scratch" >/dev/null 2>&1' EXIT
chmod 777 "$work"  # the container writes here as its own user

docker build --quiet --tag upskill-backup backup >/dev/null
docker run --rm --network "container:$(docker compose ps -q db)" \
    --volume "$work:/out" --env BACKUP_DIR=/out \
    --env DATABASE_URL=postgresql://upskill:upskill@localhost:5432/upskill \
    upskill-backup

db dropdb -U upskill --if-exists "$scratch" 2>/dev/null
db createdb -U upskill "$scratch"
db pg_restore -U upskill -d "$scratch" --exit-on-error <"$(ls "$work"/*.dump)"

count_rows upskill >"$work/before"
count_rows "$scratch" >"$work/after"
test -s "$work/before"  # no tables at all would compare as equal
diff "$work/before" "$work/after"
cat "$work/after"
echo "✓ restored; every table has the same number of rows"
