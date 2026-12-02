# Deploy (T-025, T-026, T-079)

## Layout
Die Plattform läuft auf einem eigenen Server. `compose.prod.yml` enthält drei Dienste:

| Dienst | Aufgabe | Ports |
|---|---|---|
| `caddy` | `caddy:2`, HTTPS automatisch, leitet an `web:8000` | veröffentlicht **80 und 443** (443 auch UDP für HTTP/3) |
| `web` | Django mit gunicorn und WhiteNoise | keine |
| `db` | `postgres:18` mit Healthcheck | keine |

Nur Caddy veröffentlicht Ports. `web` startet erst bei gesunder DB, Caddy erst bei gesundem `web`. Alle Dienste `restart: unless-stopped`.

## Domain und Zertifikate
Die Domain steht in `.env` als `DOMAIN` (Vorlage `.env.prod.example`) und wird für Caddy, `ALLOWED_HOSTS` und `CSRF_TRUSTED_ORIGINS` verwendet. Der Caddyfile (`Caddyfile`) enthält nur `{$DOMAIN}` und `reverse_proxy web:8000`.
Caddys Zertifikate und Konto liegen in `/data` auf dem Volume `caddy-data`; ohne dieses Volume würde nach jedem Neustart ein neues Zertifikat angefordert (Rate-Limits der CA).
Voraussetzung auf dem Server: DNS A/AAAA zeigt auf den Server, Firewall lässt 80 und 443 durch, kein anderer Dienst belegt die Ports.

## Image
Die CI baut auf `main` das Image und pusht es nach `ghcr.io/j0hxnn/db-rechnung-dashboard-code:<git-sha>`.
Der Server braucht einmalig `docker login ghcr.io` mit einem Token mit `read:packages`.

## Deploy
`scripts/deploy.sh ghcr.io/j0hxnn/db-rechnung-dashboard-code:<git-sha>`

Schritte: 1. `pg_dump -Fc` nach `.deploy/dumps/` → 2. Image ziehen → 3. `migrate` und `stufen_anlegen` (Standardstufen DB1/DB2, idempotent; beides vor dem Start der neuen Version) → 4. `up -d --wait` → 5. Healthcheck im Container.
Ein fehlgeschlagener Healthcheck bricht mit Exit 1 ab; die alte Version steht in `.deploy/vorher`.

## Rollback
- Ohne Migration zwischen den Versionen: `scripts/rollback.sh`
- Nach einer Migration: `scripts/rollback.sh --restore-db` (spielt den Dump aus Schritt 1 ein, danach alte Version)

## Probe
`scripts/rollback_probe.sh` fährt Version 1 → 2 → zurück auf 1 (mit und ohne Dump) und misst die Dauer. Die CI führt sie im Job `compose-prod` bei jedem PR aus; das Protokoll hängt als Artefakt `rollback-probe-log` am Lauf. Der Job prüft außerdem, dass nur Caddy Ports veröffentlicht, HTTPS über Caddy antwortet (Domain `localhost`, internes Zertifikat) und HTTP auf HTTPS umleitet.
