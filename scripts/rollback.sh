#!/bin/sh
# Rollback (T-026) auf die vorherige Version.
# Aufruf: scripts/rollback.sh              nur Image zurück (ohne Migration dazwischen)
#         scripts/rollback.sh --restore-db  Image zurück und DB aus dem letzten Dump (nach einer Migration)
# Umgebung wie deploy.sh.
set -eu

COMPOSE_FILE="${COMPOSE_FILE:-compose.prod.yml}"
STATE_DIR="${STATE_DIR:-.deploy}"
dc() { docker compose -f "$COMPOSE_FILE" "$@"; }

[ -f "$STATE_DIR/vorher" ] || { echo "Keine vorherige Version bekannt ($STATE_DIR/vorher)" >&2; exit 1; }
ALT=$(cat "$STATE_DIR/vorher")
START=$(date +%s)
echo "== Rollback auf $ALT"
export WEB_IMAGE="$ALT"

if [ "${1:-}" = "--restore-db" ]; then
  DUMP=$(cat "$STATE_DIR/letzter_dump")
  [ -s "$DUMP" ] || { echo "Dump $DUMP fehlt" >&2; exit 1; }
  echo "== web stoppen, DB aus $DUMP wiederherstellen"
  dc stop web
  dc exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < "$DUMP"
fi

dc up -d --wait --force-recreate web
cp "$STATE_DIR/vorher" "$STATE_DIR/aktuell"
echo "== Rollback fertig in $(( $(date +%s) - START )) s"
