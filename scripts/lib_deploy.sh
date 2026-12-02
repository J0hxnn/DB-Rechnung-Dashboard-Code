# Gemeinsame Funktionen für deploy.sh und rollback.sh (wird mit `.` eingebunden).
# Zielordner auf dem Server (Compose-Dateien, .env, .deploy/): DEPLOY_DIR muss gesetzt sein,
# es gibt keinen Standard (CI und Proben setzen ihn auf $PWD).

DEPLOY_DIR="${DEPLOY_DIR:-}"
[ -n "$DEPLOY_DIR" ] || { echo "DEPLOY_DIR fehlt (Zielordner, z. B. DEPLOY_DIR=<projektordner>)" >&2; exit 2; }
[ -d "$DEPLOY_DIR" ] || { echo "Zielordner $DEPLOY_DIR fehlt (DEPLOY_DIR setzen)" >&2; exit 2; }
cd "$DEPLOY_DIR"

COMPOSE_FILE="${COMPOSE_FILE:-compose.prod.yml}"
STATE_DIR="${STATE_DIR:-.deploy}"
dc() { docker compose -f "$COMPOSE_FILE" "$@"; }

# Wert aus der Umgebung, sonst aus .env (ohne Anführungszeichen); sonst leer.
envwert() {
  eval "wert=\${$1:-}"
  if [ -z "$wert" ] && [ -f .env ]; then
    wert=$(sed -n "s/^$1=//p" .env | tail -n 1 | sed "s/^[\"']//; s/[\"']\$//")
  fi
  printf '%s' "$wert"
}

# TRUSTED_PROXIES passend zum Proxy ableiten (Django glaubt X-Forwarded-For nur von dort):
#  1. Wert in Umgebung/.env gilt immer.
#  2. Eigener Caddy (Profil caddy): sein fester Eintrag aus dem Compose-Standard bleibt.
#  3. PROXY_CADDY (Containername von Betreibers Caddy): nur dessen Adresse im Proxy-Netz.
#  4. Sonst das ganze Subnetz des Proxy-Netzes (weniger streng: jeder Container darin wäre vertraut).
setze_trusted_proxies() {
  tp=$(envwert TRUSTED_PROXIES)
  if [ -z "$tp" ]; then
    profile=$(envwert COMPOSE_PROFILES)
    netz=$(envwert PROXY_NETZ); netz="${netz:-proxy}"
    caddy=$(envwert PROXY_CADDY)
    case ",$profile," in
      *,caddy,*) tp="" ;;
      *)
        if [ -n "$caddy" ]; then
          tp=$(docker inspect -f "{{ (index .NetworkSettings.Networks \"$netz\").IPAddress }}" "$caddy" 2>/dev/null || true)
        fi
        if [ -z "$tp" ]; then
          tp=$(docker network inspect -f '{{ (index .IPAM.Config 0).Subnet }}' "$netz" 2>/dev/null || true)
          [ -n "$tp" ] && echo "Hinweis: PROXY_CADDY nicht gesetzt, vertraue dem ganzen Netz $tp" >&2
        fi
        [ -n "$tp" ] || { echo "TRUSTED_PROXIES nicht ermittelbar: Netz $netz fehlt (PROXY_NETZ prüfen)" >&2; exit 2; }
        ;;
    esac
  fi
  [ -n "$tp" ] && export TRUSTED_PROXIES="$tp"
  echo "TRUSTED_PROXIES=${TRUSTED_PROXIES:-<Standard aus compose.prod.yml>}"
}
