#!/bin/sh
# Deploy (T-026): DB-Dump -> neues Image ziehen -> migrate -> stufen_anlegen -> Start -> Healthcheck.
# Aufruf: scripts/deploy.sh <image>   z. B. ghcr.io/j0hxnn/db-rechnung-dashboard-code:<git-sha>
# Läuft im Zielordner (Standard /home/johann/projekte/controlling, DEPLOY_DIR überschreibt):
# dort liegen compose.prod.yml, .env (Geheimnisse, siehe .env.prod.example) und .deploy/.
# Umgebung: COMPOSE_FILE (Standard compose.prod.yml), STATE_DIR (Standard .deploy),
#           PULL=0 überspringt `docker compose pull` (lokal gebaute Images, CI-Probe).
set -eu
. "$(dirname "$0")/lib_deploy.sh"

[ $# -eq 1 ] || { echo "Aufruf: $0 <image>" >&2; exit 2; }
NEU="$1"
PULL="${PULL:-1}"
setze_trusted_proxies

mkdir -p "$STATE_DIR/dumps"
START=$(date +%s)
echo "== Deploy $NEU"

# 1. DB-Dump (nur wenn die DB schon läuft; beim ersten Deploy gibt es nichts zu sichern)
if dc ps --status running --services 2>/dev/null | grep -qx db; then
  DUMP="$STATE_DIR/dumps/$(date -u +%Y%m%dT%H%M%SZ).dump"
  echo "== 1/5 pg_dump -> $DUMP"
  dc exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$DUMP"
  [ -s "$DUMP" ] || { echo "Dump ist leer, Abbruch" >&2; rm -f "$DUMP"; exit 1; }
  echo "$DUMP" > "$STATE_DIR/letzter_dump"
else
  echo "== 1/5 keine laufende DB, Dump übersprungen"
fi

# Vorherige Version merken (für Rollback)
if [ -f "$STATE_DIR/aktuell" ]; then cp "$STATE_DIR/aktuell" "$STATE_DIR/vorher"; fi
export WEB_IMAGE="$NEU"

# 2. Image ziehen
if [ "$PULL" = "1" ]; then
  echo "== 2/5 Image ziehen"
  dc pull web
else
  echo "== 2/5 Pull übersprungen (PULL=0)"
fi

# 3. DB starten, migrate und stufen_anlegen VOR dem Start der neuen Version
echo "== 3/5 migrate"
dc up -d --wait db
dc run --rm --no-deps web python manage.py migrate --noinput
# Standardstufen DB1/DB2 samt Kostenarten sicherstellen (idempotent, T-108)
dc run --rm --no-deps web python manage.py stufen_anlegen

# 4. Start (web, danach caddy)
echo "== 4/5 Start (wartet auf Healthcheck)"
dc up -d --wait

# 5. Healthcheck im Container (kein Port auf dem Host): alles unter 500 gilt als lebendig
echo "== 5/5 Healthcheck"
CODE=$(dc exec -T web python -c '
import os, urllib.request as u, urllib.error as e
h = os.environ["DJANGO_ALLOWED_HOSTS"].split(",")[0]
r = u.Request("http://127.0.0.1:8000/", headers={"Host": h, "X-Forwarded-Proto": "https"})
try:
    print(u.urlopen(r).status)
except e.HTTPError as x:
    print(x.code)
')
echo "HTTP $CODE"
if [ "$CODE" -lt 200 ] || [ "$CODE" -ge 500 ]; then
  echo "Healthcheck fehlgeschlagen. Rollback: scripts/rollback.sh" >&2
  exit 1
fi

echo "$NEU" > "$STATE_DIR/aktuell"
echo "== fertig in $(( $(date +%s) - START )) s"
