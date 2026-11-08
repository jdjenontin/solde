#!/usr/bin/env bash
# DATA-2 — dump the compose Postgres into DIR (default ./backups) as a
# `pg_dump -Fc` archive, then drop archives older than BACKUP_KEEP_DAYS.
#
#   scripts/backup.sh [DIR]
#
# Runs pg_dump inside the `postgres` service so the client always matches the
# server version. Env comes from .env (POSTGRES_USER/POSTGRES_DB), like compose.
set -euo pipefail

DIR="${1:-backups}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-30}"
USER_NAME="${POSTGRES_USER:-solde}"
DB_NAME="${POSTGRES_DB:-solde}"
COMPOSE="${COMPOSE:-docker compose}"

mkdir -p "$DIR"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$DIR/solde-$STAMP.dump"

# Write to a temp name and rename on success, so a failed dump never leaves a
# truncated file the rotation would happily keep.
$COMPOSE exec -T postgres pg_dump -Fc -U "$USER_NAME" "$DB_NAME" > "$OUT.part"
mv "$OUT.part" "$OUT"

# Tell the app (settings page: "dernière sauvegarde"). Best-effort: a database
# migrated before backup_runs existed simply doesn't get the record.
SIZE="$(wc -c < "$OUT" | tr -d ' ')"
$COMPOSE exec -T postgres psql -U "$USER_NAME" -d "$DB_NAME" -qc \
  "INSERT INTO backup_runs (filename, size_bytes) VALUES ('$(basename "$OUT")', $SIZE)" \
  >/dev/null 2>&1 || true

find "$DIR" -maxdepth 1 -name 'solde-*.dump' -mtime +"$KEEP_DAYS" -delete

echo "$OUT"
