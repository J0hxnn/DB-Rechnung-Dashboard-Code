#!/usr/bin/env bash
# Spielt docs/betrieb/caddy-netz.md mit Testcontainern durch, inklusive Rückweg (nur CI/Docker).
# Betreibers Stand: Caddy mit Einzeldatei-Caddyfile + eine Seite. Dann: Netz "plattform", Caddy anhängen,
# Site-Block anhängen, validate, reload, prüfen, Rückweg. Caddy darf nie neu starten.
set -euo pipefail

PREFIX="caddyprobe$$"
FNET="${PREFIX}_betreiber"
PNET="${PREFIX}_plattform"   # in Produktion heißt es "plattform"
CADDY="${PREFIX}_caddy"
FWEB="${PREFIX}_betreiberweb"
CWEB="controlling-web-${PREFIX}"
WORK="$(mktemp -d)"
PORT=18080

cleanup() {
  docker rm -f "$CADDY" "$FWEB" "$CWEB" >/dev/null 2>&1 || true
  docker network rm "$FNET" "$PNET" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT

fail() { echo "FEHLER: $*" >&2; docker logs "$CADDY" 2>&1 | tail -20 >&2 || true; exit 1; }
ok() { echo "ok: $*"; }
holen() { curl -s -m 5 -H "Host: $1" "http://127.0.0.1:${PORT}/" || true; }
warte() { for _ in $(seq 1 30); do [ "$(holen "$1")" = "$2" ] && return 0; sleep 1; done; return 1; }
start_info() { docker inspect -f '{{.State.StartedAt}} {{.RestartCount}}' "$CADDY"; }

mkdir -p "$WORK/betreiber" "$WORK/plattform"
echo "betreiber ok" > "$WORK/betreiber/index.html"
echo "controlling ok" > "$WORK/plattform/index.html"

# --- Betreibers Stand ---
docker network create "$FNET" >/dev/null
docker run -d --name "$FWEB" --network "$FNET" --network-alias betreiber-web \
  -v "$WORK/betreiber/index.html:/usr/share/nginx/html/index.html:ro" nginx:alpine >/dev/null
cat > "$WORK/Caddyfile" <<CADDYFILE
{
	auto_https off
}
:80 {
	reverse_proxy betreiber-web:80
}
CADDYFILE
docker run -d --name "$CADDY" --network "$FNET" -p "127.0.0.1:${PORT}:80" \
  -v "$WORK/Caddyfile:/etc/caddy/Caddyfile" caddy:2 >/dev/null
warte betreiber.test "betreiber ok" || fail "Betreibers Seite kommt nicht hoch"
ok "Schritt 1: Ausgangslage, Betreibers Seite antwortet"
START="$(start_info)"

# --- Schritt 2: Netz, 4: Plattform ---
docker network create "$PNET" >/dev/null
docker run -d --name "$CWEB" --network "$PNET" --network-alias controlling-web \
  -v "$WORK/plattform/index.html:/usr/share/nginx/html/index.html:ro" nginx:alpine >/dev/null
ok "Schritt 2/4: Netz und Plattform gestartet"

# --- Schritt 3: Caddy anhängen, ohne Neustart ---
docker network connect "$PNET" "$CADDY"
docker exec "$CADDY" wget -qO- http://controlling-web:80/ | grep -q "controlling ok" \
  || fail "Caddy erreicht die Plattform im Netz nicht"
[ "$(start_info)" = "$START" ] || fail "Caddy wurde beim Anhängen neu gestartet"
ok "Schritt 3: Caddy angehängt, kein Neustart, Plattform erreichbar"

# --- Schritt 5-6: sichern, Block in dieselbe Datei hinein anhängen ---
cp -a "$WORK/Caddyfile" "$WORK/Caddyfile.bak"
INODE_VOR="$(ls -i "$WORK/Caddyfile" | cut -d' ' -f1)"
cat >> "$WORK/Caddyfile" <<'BLOCK'

controlling.test:80 {
	encode gzip
	reverse_proxy controlling-web:80
}
BLOCK
[ "$(ls -i "$WORK/Caddyfile" | cut -d' ' -f1)" = "$INODE_VOR" ] || fail "Datei wurde ersetzt statt ergänzt"
docker exec "$CADDY" grep -q "controlling-web" /etc/caddy/Caddyfile || fail "Container sieht den neuen Block nicht"
ok "Schritt 5/6: gesichert, Block angehängt, Container sieht ihn"

# --- Schritt 7-8: validate, reload ---
docker exec "$CADDY" caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1 || fail "caddy validate"
docker exec "$CADDY" caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1 || fail "caddy reload"
ok "Schritt 7/8: validate und reload"

# --- Schritt 9-10: prüfen ---
warte controlling.test "controlling ok" || fail "Plattform antwortet nicht über Caddy"
[ "$(holen betreiber.test)" = "betreiber ok" ] || fail "Betreibers Seite nach dem Reload verändert"
[ "$(start_info)" = "$START" ] || fail "Caddy wurde neu gestartet"
ok "Schritt 9/10: Plattform und Betreibers Seite antworten, Caddy lief durch"

# --- Rückweg R2-R6 ---
cat "$WORK/Caddyfile.bak" > "$WORK/Caddyfile"
docker exec "$CADDY" caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1 || fail "R3 validate"
docker exec "$CADDY" caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1 || fail "R3 reload"
docker network disconnect "$PNET" "$CADDY"
warte controlling.test "betreiber ok" || fail "Rückweg: Plattform noch erreichbar"
[ "$(holen betreiber.test)" = "betreiber ok" ] || fail "Rückweg: Betreibers Seite verändert"
[ "$(start_info)" = "$START" ] || fail "Rückweg: Caddy wurde neu gestartet"
if docker inspect -f '{{json .NetworkSettings.Networks}}' "$CADDY" | grep -q "$PNET"; then
  fail "Rückweg: Caddy hängt noch im Netz plattform"
fi
ok "Rückweg: Block entfernt, Reload, Netz getrennt; Betreiber unverändert, Caddy nie neu gestartet"
echo "BESTANDEN"
