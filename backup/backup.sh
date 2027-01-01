#!/bin/sh
# Takes one backup: dumps the production database to a single file and saves it
# in a private storage bucket. Runs nightly as a Cloud Run Job, in the image
# built from the Dockerfile beside this file.
#
# Settings, all from the environment:
#   DATABASE_URL    a read-only login, over the *direct* connection (pg_dump
#                   doesn't work through a connection pooler). Starts with
#                   postgresql://, not the app's postgresql+psycopg://
# and then one of:
#   BACKUP_BUCKET   the bucket to save to, with SENTRY_CRON_URL, the address
#                   that hears "started", "ok" and "error"
#   BACKUP_DIR      a folder to save to instead, for trying it out locally
#                   (`make backup-rehearsal`); nothing is sent anywhere

# -e: stop at the first command that fails. -u: an unset variable is an error.
# Without -e, a failed dump would still be uploaded and reported as a success.
set -eu

: "${DATABASE_URL:?is not set}"
if [ -z "${BACKUP_DIR:-}" ]; then
    # Both, or nothing runs: a backup nobody is watching can stop unnoticed.
    : "${BACKUP_BUCKET:?is not set (or set BACKUP_DIR to try it locally)}"
    : "${SENTRY_CRON_URL:?is not set}"
fi

name="upskill-$(TZ=America/Toronto date +%F-%H%M%S).dump"
file="/tmp/$name"
run_id=$(cat /proc/sys/kernel/random/uuid)

# Tell Sentry how this run is going. The id ties a run's messages together.
# Sentry being down must not stop a backup, so a failure here only warns.
report() {
    if [ -n "${BACKUP_DIR:-}" ]; then return 0; fi
    curl --fail --silent --show-error --max-time 10 --retry 2 --output /dev/null \
        "$SENTRY_CRON_URL?check_in_id=$run_id&status=$1" ||
        echo "warning: could not report '$1' to Sentry" >&2
}

# Runs however the script ends, so a failure at any line is reported.
finish() {
    code=$?
    rm -f "$file"
    if [ "$code" -eq 0 ]; then report ok; else report error; fi
    exit "$code"
}

save_to_bucket() {
    # Google gives a running job a short-lived token for its own service
    # account at this address, so there is no stored key.
    token=$(curl --fail --silent --show-error --max-time 10 --retry 3 \
        --header "Metadata-Flavor: Google" \
        "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token" |
        sed -n 's/.*"access_token" *: *"\([^"]*\)".*/\1/p')
    : "${token:?was not in the reply from Google}"

    # ifGenerationMatch=0: only if no file has this name, so never overwrite.
    # The token goes in through stdin to keep it out of the process list.
    printf 'Authorization: Bearer %s\n' "$token" |
        curl --fail --silent --show-error --max-time 300 --output /dev/null \
            --request POST --header @- \
            --header "Content-Type: application/octet-stream" \
            --upload-file "$file" \
            "https://storage.googleapis.com/upload/storage/v1/b/$BACKUP_BUCKET/o?uploadType=media&ifGenerationMatch=0&name=$name"
}

trap finish EXIT
report in_progress

# The custom format is compressed, and pg_restore can list or pick from it.
pg_dump --format=custom --no-password --file="$file" --dbname="$DATABASE_URL"
size=$(wc -c <"$file")

if [ -n "${BACKUP_DIR:-}" ]; then
    cp "$file" "$BACKUP_DIR/$name"
else
    save_to_bucket
fi

echo "backup saved: $name ($size bytes)"
