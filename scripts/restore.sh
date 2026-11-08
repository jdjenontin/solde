#!/usr/bin/env bash
# DATA-2 — restore a `pg_dump -Fc` archive into the compose Postgres.
#
#   scripts/restore.sh FILE            # into $POSTGRES_DB (replaces its contents)
#   RESTORE_DB=other scripts/restore.sh FILE   # into another database (created if missing)
#
# `--clean --if-exists` drops every object first, so the target ends up
# identical to the archive: the app must be stopped (`docker compose stop app`)
# before restoring the live database.
set -euo pipefail

FILE="${1:?usage: scripts/restore.sh FILE}"
USER_NAME="${POSTGRES_USER:-solde}"
DB_NAME="${RESTORE_DB:-${POSTGRES_DB:-solde}}"
COMPOSE="${COMPOSE:-docker compose}"

[ -s "$FILE" ] || { echo "restore: $FILE is missing or empty" >&2; exit 1; }

# Create the target if it isn't there yet (the round-trip check restores into a
# scratch database; a disaster restore on a fresh volume has no DB either).
$COMPOSE exec -T postgres psql -U "$USER_NAME" -d postgres -v ON_ERROR_STOP=1 -qtAc \
  "SELECT 1 FROM pg_database WHERE datname = '$DB_NAME'" | grep -q 1 \
  || $COMPOSE exec -T postgres createdb -U "$USER_NAME" "$DB_NAME"

$COMPOSE exec -T postgres pg_restore --clean --if-exists --no-owner --no-privileges \
  -U "$USER_NAME" -d "$DB_NAME" < "$FILE"

echo "restored $FILE into $DB_NAME"
