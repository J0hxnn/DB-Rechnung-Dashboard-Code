#!/usr/bin/env bash
# T-081 Tägliche verschlüsselte Sicherung (Entwurf, nicht ausgeführt).
# Werkzeug: restic (verschlüsselt, inkrementell). Alle Werte aus der Umgebung, keine Secrets im Code.
# Pflicht-Variablen:
#   RESTIC_REPOSITORY      Ziel, z. B. sftp:USER@HOST:/pfad   (Platzhalter, OFFEN Johann: Ziel wählen)
#   RESTIC_PASSWORD_FILE   Datei mit Repo-Passwort (zusätzlich im Passwortmanager, T-086)
#   DB_CONTAINER           Name des Postgres-Containers
#   DB_NAME, DB_USER
#   UPLOAD_DIR             Verzeichnis der Uploads
#   BACKUP_HEARTBEAT_URL   Heartbeat (T-083), optional
set -euo pipefail

: "${RESTIC_REPOSITORY:?fehlt}" "${RESTIC_PASSWORD_FILE:?fehlt}"
: "${DB_CONTAINER:?fehlt}" "${DB_NAME:?fehlt}" "${DB_USER:?fehlt}" "${UPLOAD_DIR:?fehlt}"
KEEP_DAILY="${KEEP_DAILY:-30}"
KEEP_MONTHLY="${KEEP_MONTHLY:-12}"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
umask 077

# 1. DB-Dump (Custom-Format, direkt in Datei; Passwort kommt aus der Container-Umgebung)
docker exec "$DB_CONTAINER" pg_dump -U "$DB_USER" -Fc "$DB_NAME" > "$TMP/db.dump"
[ -s "$TMP/db.dump" ] || { echo "Dump leer" >&2; exit 1; }

# 2. Verschlüsselt ablegen (DB und Uploads in einem Snapshot)
restic backup --tag controlling "$TMP/db.dump" "$UPLOAD_DIR"

# 3. Aufbewahrung. Bewusst OHNE --prune: Der Server-Zugang darf am Ziel nicht löschen.
#    Aufräumen (forget --prune) macht ein getrennter Zugang, siehe docs/betrieb/T-081-backup.md.

# 4. Lebenszeichen erst nach Erfolg
if [ -n "${BACKUP_HEARTBEAT_URL:-}" ]; then
  curl -fsS -m 20 --retry 3 "$BACKUP_HEARTBEAT_URL" > /dev/null
fi
echo "Backup ok: $(date -Is)"
