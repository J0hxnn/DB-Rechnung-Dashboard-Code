#!/bin/sh
# Rollback-Probe (T-026): Version 1 deployen, Version 2 deployen, zurück auf Version 1.
# Prüft: Rollback < 300 s, und nach "Migration" (Datenänderung zwischen den Versionen)
# stellt --restore-db den Stand von Version 1 wieder her. Erwartet die Umgebungsvariablen
# aus .env.prod.example (in der CI gesetzt). Baut beide Images lokal, kein Pull.
set -eu

export COMPOSE_FILE=compose.prod.yml STATE_DIR="${STATE_DIR:-.deploy-probe}" PULL=0 DEPLOY_DIR="${DEPLOY_DIR:-$PWD}"
dc() { docker compose -f "$COMPOSE_FILE" "$@"; }
shell_kanal() { dc exec -T web python manage.py shell -c "$1"; }

docker build -q -t dbr-probe:v1 --label probe=v1 . >/dev/null
docker build -q -t dbr-probe:v2 --label probe=v2 . >/dev/null

echo "##### Version 1 deployen"
scripts/deploy.sh dbr-probe:v1
shell_kanal "from apps.imports.models import Kanal; Kanal.objects.get_or_create(name='probe-v1')"

echo "##### Version 2 deployen (erzeugt vorher einen Dump)"
scripts/deploy.sh dbr-probe:v2
shell_kanal "from apps.imports.models import Kanal; Kanal.objects.get_or_create(name='probe-v2')"

echo "##### Rollback auf Version 1 mit Dump (Fall: Migration lief)"
START=$(date +%s)
scripts/rollback.sh --restore-db
DAUER=$(( $(date +%s) - START ))
echo "Rollback-Dauer: ${DAUER} s (Grenze 300 s)"

AKTUELL=$(cat "$STATE_DIR/aktuell")
[ "$AKTUELL" = "dbr-probe:v1" ] || { echo "FEHLER: aktuell ist $AKTUELL" >&2; exit 1; }
LAUFEND=$(dc ps --format '{{.Image}}' web)
[ "$LAUFEND" = "dbr-probe:v1" ] || { echo "FEHLER: laufendes Image ist $LAUFEND" >&2; exit 1; }
NAMEN=$(shell_kanal "from apps.imports.models import Kanal; print(','.join(sorted(Kanal.objects.values_list('name', flat=True))))" | tail -1)
echo "Kanäle nach Rollback: $NAMEN"
[ "$NAMEN" = "probe-v1" ] || { echo "FEHLER: DB nicht auf Stand v1 (erwartet probe-v1)" >&2; exit 1; }
[ "$DAUER" -lt 300 ] || { echo "FEHLER: Rollback dauerte ${DAUER} s" >&2; exit 1; }

echo "##### Rollback ohne Dump (Fall: keine Migration)"
scripts/deploy.sh dbr-probe:v2
START=$(date +%s)
scripts/rollback.sh
DAUER2=$(( $(date +%s) - START ))
echo "Rollback-Dauer ohne Dump: ${DAUER2} s (Grenze 300 s)"
[ "$DAUER2" -lt 300 ] || { echo "FEHLER: Rollback dauerte ${DAUER2} s" >&2; exit 1; }
echo "PROBE OK"
