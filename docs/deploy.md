# Deploy (T-025, T-026)

## Layout
Auf dem VPS läuft ein vorhandener Caddy auf 80/443. `compose.prod.yml` enthält nur `db` und `web`, **keine veröffentlichten Ports**.
`web` hängt zusätzlich im externen Docker-Netz `plattform` (Alias `db-rechnung-web`); `db` nur im internen Netz.

Einmalig auf dem Server: `docker network create plattform`, den Caddy-Container an dieses Netz hängen, Site-Block:

    dashboard.example.invalid {
        reverse_proxy db-rechnung-web:8000
    }

Geheimnisse: `.env` neben `compose.prod.yml`, Vorlage `.env.prod.example`, nie im Repo.

## Image
Die CI baut auf `main` das Image und pusht es nach `ghcr.io/j0hxnn/db-rechnung-dashboard-code:<git-sha>`.
Der Server braucht einmalig `docker login ghcr.io` mit einem Token mit `read:packages`.

## Deploy
`scripts/deploy.sh ghcr.io/j0hxnn/db-rechnung-dashboard-code:<git-sha>`

Schritte: 1. `pg_dump -Fc` nach `.deploy/dumps/` → 2. Image ziehen → 3. `migrate` (vor dem Start der neuen Version) → 4. `up -d --wait web` → 5. Healthcheck im Container.
Ein fehlgeschlagener Healthcheck bricht mit Exit 1 ab; die alte Version steht in `.deploy/vorher`.

## Rollback
- Ohne Migration zwischen den Versionen: `scripts/rollback.sh`
- Nach einer Migration: `scripts/rollback.sh --restore-db` (spielt den Dump aus Schritt 1 ein, danach alte Version)

## Probe
`scripts/rollback_probe.sh` fährt Version 1 → 2 → zurück auf 1 (mit und ohne Dump) und misst die Dauer. Die CI führt sie im Job `compose-prod` bei jedem PR aus; das Protokoll hängt als Artefakt `rollback-probe-log` am Lauf.
