#!/usr/bin/env bash
# DATA-2 acceptance — prove a backup restores: dump the (migrated + seeded)
# database, restore it into a scratch database, and compare per-table row
# counts. Run by CI; safe locally against the dev stack (the scratch DB is
# dropped at the end; the live DB is only read).
set -euo pipefail

cd "$(dirname "$0")/.."

USER_NAME="${POSTGRES_USER:-solde}"
DB_NAME="${POSTGRES_DB:-solde}"
SCRATCH_DB="${SCRATCH_DB:-solde_restore_check}"
COMPOSE="${COMPOSE:-docker compose}"
WORK="$(mktemp -d)"
trap '$COMPOSE exec -T postgres dropdb --if-exists -U "$USER_NAME" "$SCRATCH_DB" >/dev/null 2>&1 || true; rm -rf "$WORK"' EXIT

psql_in() {  # psql_in DB SQL — one value per line, no decoration
  $COMPOSE exec -T postgres psql -U "$USER_NAME" -d "$1" -v ON_ERROR_STOP=1 -qtA -c "$2"
}

# Row counts of every user table, sorted, as "table|count" lines.
counts() {
  psql_in "$1" "
    SELECT format('%s|%s', c.relname, (xpath('/row/c/text()',
      query_to_xml(format('SELECT count(*) AS c FROM %I', c.relname), false, true, '')))[1]::text)
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relkind = 'r'
      -- The record of a dump is written after the dump, so never inside it.
      AND c.relname <> 'backup_runs'
    ORDER BY c.relname"
}

DUMP="$(scripts/backup.sh "$WORK")"
echo "dumped: $DUMP ($(wc -c < "$DUMP") bytes)"

$COMPOSE exec -T postgres dropdb --if-exists -U "$USER_NAME" "$SCRATCH_DB"
RESTORE_DB="$SCRATCH_DB" scripts/restore.sh "$DUMP"

counts "$DB_NAME" > "$WORK/before.txt"
counts "$SCRATCH_DB" > "$WORK/after.txt"

if ! diff -u "$WORK/before.txt" "$WORK/after.txt"; then
  echo "backup round-trip FAILED: row counts differ after restore" >&2
  exit 1
fi

TABLES="$(wc -l < "$WORK/before.txt")"
USERS="$(psql_in "$SCRATCH_DB" 'SELECT count(*) FROM users')"
[ "$USERS" -ge 1 ] || { echo "round-trip FAILED: restored users table is empty" >&2; exit 1; }
echo "backup round-trip OK: $TABLES tables, row counts identical, $USERS user(s) restored"
