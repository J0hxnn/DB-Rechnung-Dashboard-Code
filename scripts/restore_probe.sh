#!/usr/bin/env bash
# T-082 Restore-Probe: Live-DB -> scripts/backup.sh (restic, verschlüsselt) -> restic restore
# -> frische DB -> Zeilenzahlen und Summen vergleichen. Schreibt ein Protokoll.
# Läuft in der CI (workflow restore-probe) gegen einen Postgres-Container, NIE gegen Produktion.
# Pflicht: DB_CONTAINER, DB_USER, DB_NAME. Optional: PROTOKOLL (Standard restore-protokoll.md).
set -euo pipefail
cd "$(dirname "$0")/.."
: "${DB_CONTAINER:?}" "${DB_USER:?}" "${DB_NAME:?}"
PROTOKOLL="${PROTOKOLL:-restore-protokoll.md}"
ARBEIT="$(mktemp -d)"
trap 'rm -rf "$ARBEIT"' EXIT
export RESTIC_REPOSITORY="$ARBEIT/repo"
export RESTIC_PASSWORD_FILE="$ARBEIT/passwort"
export UPLOAD_DIR="$ARBEIT/uploads"
export BACKUP_HEARTBEAT_URL=""
head -c 24 /dev/urandom | base64 > "$RESTIC_PASSWORD_FILE"
mkdir -p "$UPLOAD_DIR" && echo "synthetische Uploaddatei" > "$UPLOAD_DIR/probe.txt"
restic init -q

psql_in() { docker exec -i "$DB_CONTAINER" psql -U "$DB_USER" -d "$1" -tA -v ON_ERROR_STOP=1; }

# Zeilenzahl je Tabelle und Summe der Beträge, stabil sortiert
kennzahlen() {
  local db="$1" t
  for t in $(echo "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1;" | psql_in "$db"); do
    echo "zeilen $t $(echo "SELECT count(*) FROM \"$t\";" | psql_in "$db")"
  done
  echo "summe_betrag $(echo "SELECT COALESCE(SUM(betrag),0) FROM imports_datenzeile;" | psql_in "$db")"
}

start=$(date +%s)
kennzahlen "$DB_NAME" > "$ARBEIT/live.txt"

DB_CONTAINER="$DB_CONTAINER" DB_USER="$DB_USER" DB_NAME="$DB_NAME" scripts/backup.sh

# Wiederherstellen in eine frische, leere Datenbank
restic restore latest --target "$ARBEIT/wiederhergestellt" -q
DUMP="$(find "$ARBEIT/wiederhergestellt" -name db.dump | head -1)"
[ -s "$DUMP" ] || { echo "Kein Dump im Snapshot" >&2; exit 1; }
echo "DROP DATABASE IF EXISTS restore_probe;" | psql_in postgres
echo "CREATE DATABASE restore_probe;" | psql_in postgres
docker exec -i "$DB_CONTAINER" pg_restore -U "$DB_USER" -d restore_probe --no-owner < "$DUMP"
kennzahlen restore_probe > "$ARBEIT/restore.txt"
[ -f "$ARBEIT/wiederhergestellt$UPLOAD_DIR/probe.txt" ] && uploads="ja" || uploads="NEIN"
ende=$(date +%s)

if diff -u "$ARBEIT/live.txt" "$ARBEIT/restore.txt" > "$ARBEIT/diff.txt" && [ "$uploads" = "ja" ]; then
  ergebnis="BESTANDEN"
else
  ergebnis="FEHLGESCHLAGEN"
fi
{
  echo "# Restore-Probe (T-082)"
  echo
  echo "- Datum: $(date -u +%F\ %T) UTC"
  echo "- Dauer: $((ende - start)) Sekunden"
  echo "- Ergebnis: **$ergebnis**"
  echo "- Upload-Archiv wiederhergestellt: $uploads"
  echo
  echo "## Kennzahlen Live"; echo '```'; cat "$ARBEIT/live.txt"; echo '```'
  echo "## Kennzahlen wiederhergestellt"; echo '```'; cat "$ARBEIT/restore.txt"; echo '```'
  [ "$ergebnis" = "BESTANDEN" ] || { echo "## Abweichung"; echo '```'; cat "$ARBEIT/diff.txt"; echo '```'; }
} > "$PROTOKOLL"
echo "$ergebnis (Protokoll: $PROTOKOLL)"
[ "$ergebnis" = "BESTANDEN" ]
