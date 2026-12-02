# Deploy (T-025, T-026, T-079)

## Ziel
Der Greenbomb-Server (`server.example.org`) hat schon einen Caddy in Docker (Betreibers Ordner `/pfad/zum/proxy`) und Live-Kundendienste. Die Plattform läuft **hinter diesem Caddy** unter `<domain>`. Betreibers Container werden nicht verändert. Ziel-Ordner der Plattform: `<projektordner>`.

## Aufbau (`compose.prod.yml`)
| Dienst | Aufgabe | Netz | Port |
|---|---|---|---|
| `web` | Django, gunicorn, WhiteNoise, läuft als uid 10001 | `intern` und `proxy` (Alias `controlling-web`) | keiner |
| `db` | `postgres:18`, läuft als `postgres`, Healthcheck | nur `intern` | keiner |
| `caddy` | nur mit Profil `caddy`: eigener Caddy | `intern` | 80, 443 (+443/udp) |

- `intern` ist ein eigenes Netz für db/web. `proxy` ist das **externe** Docker-Netz von Betreibers Caddy; sein Name steht in `PROXY_NETZ` (`.env`, Standard `proxy`).
- Es veröffentlicht kein Dienst einen Host-Port (außer dem optionalen eigenen Caddy).
- `web` und `db` laufen ohne Root (`user:`), `web` ohne Capabilities und mit `no-new-privileges`.

## Was Betreiber tun muss (einmalig)
1. Name des Docker-Netzes seines Caddy (`docker network ls`) und den Containernamen nennen; Johann trägt sie als `PROXY_NETZ` und `PROXY_CADDY` in die `.env` der Plattform ein. An Betreibers Container selbst ändert sich nichts: `web` tritt seinem Netz bei.
2. `deploy/caddy/controlling.caddy` in seinen Proxy-Ordner kopieren, einbinden (`import`) und `caddy validate` plus Reload. Der Block setzt `{$DOMAIN}` (Betreiber setzt `DOMAIN` in der Umgebung seines Caddy-Containers oder ersetzt den Platzhalter beim Kopieren), `reverse_proxy controlling-web:8000`, das Upload-Limit 20 MB (T-059) und die Header aus T-038 (HSTS, nosniff, Referrer-Policy, ohne Server-Header).
3. DNS: `<domain>` zeigt auf den Server.

Die CI prüft den Block mit `caddy validate`, stellt Betreibers Caddy als Container im Proxy-Netz nach und testet Ende zu Ende (Header, 413 bei über 20 MB, echte Client-IP im Sicherheitslog).

## Client-IP (TRUSTED_PROXIES)
Ohne Vorkehrung sieht Django nur die Adresse des Caddy; IP-Sperre (T-032) und Sicherheitslog (T-042) würden alle Nutzer als eine Adresse sehen. `TRUSTED_PROXIES` nimmt Adressen oder Netze (CIDR); nur von dort wird `X-Forwarded-For` geglaubt (letzter Eintrag, den der Caddy anhängt), gefälschte Einträge davor zählen nie. `deploy.sh` setzt den Wert:
1. steht `TRUSTED_PROXIES` in `.env`, gilt er;
2. mit `PROXY_CADDY=<Containername von Betreibers Caddy>` in `.env` nur dessen Adresse im Proxy-Netz (empfohlen, streng);
3. sonst das ganze Subnetz des Proxy-Netzes (jeder Container darin wäre vertraut, deploy.sh weist darauf hin).

Betreibers Caddy überschreibt `X-Forwarded-For` von Clients, solange er keinem vorgelagerten Proxy vertraut (Standard). Läge ein CDN davor, müsste das mit Betreiber geklärt werden.

## Nutzer und Passwörter (Admin, ohne Mail) (T-135)
Es gibt keinen Mailversand und keine Selbstbedienung: Nutzer und Passwörter verwaltet ein Admin in der Django-Admin (`/admin/`, Anmeldung wie jede andere über `/login/`).

1. **Ersten Admin anlegen** (einmalig, auf dem Server im Web-Container): `docker compose -f compose.prod.yml exec web python manage.py createsuperuser`. Benutzername frei wählen (kein E-Mail-Pflichtfeld nötig), Passwort mindestens 15 Zeichen.
2. **Nutzer anlegen:** `/admin/` → Nutzer → „Nutzer hinzufügen“: Benutzername und Startpasswort. Der Nutzer muss das Passwort bei der ersten Anmeldung ändern. Die Häkchen „Mitarbeiterstatus“ und „Superuser“ nur für Admins setzen; normale Nutzer kommen nicht in die Admin (403).
3. **Passwort setzen:** Nutzer öffnen → Link „Passwort“ im Feld Passwort → neues Passwort. Auch dann muss der Nutzer es bei der nächsten Anmeldung ändern. Dem Nutzer das Passwort auf sicherem Weg nennen (nicht per Mail).
4. **Sperren und entsperren:** In der Nutzerliste Konten markieren und die Aktion „Konten sperren“ bzw. „Konten entsperren“ wählen (oder den Haken „Aktiv“ im Nutzer). Gesperrte Konten können sich nicht anmelden, laufende Sitzungen enden sofort. Das eigene Konto sperrt die Aktion nicht.
5. **Sperre nach Fehlversuchen aufheben:** Nach zu vielen Fehlversuchen sperrt die Anmeldung das Konto bzw. die IP (T-032). Aktion „Sperre nach Fehlversuchen aufheben“ in der Nutzerliste (die Spalte „Gesperrt (Fehlversuche)“ zeigt es an) oder auf dem Server `manage.py axes_reset_username <name>`. Sie löst sich nach 30 Minuten auch von selbst.
6. **Passwort vergessen:** Die Seite „Passwort vergessen?“ auf der Anmeldeseite sagt nur: an den Admin wenden. Der Admin setzt ein neues Passwort (Schritt 3).

## Logs
Jeder Dienst in `compose.prod.yml` schreibt seine Docker-Logs mit `json-file`, höchstens 3 Dateien à 10 MB (gemeinsamer Anker `x-logging`); ein Test (`tests/test_compose_logging.py`) schlägt an, sobald ein Dienst das nicht hat.

## `.env` und Ordner
`<projektordner>` enthält `compose.prod.yml`, `scripts/`, `deploy/` (Klon oder Kopie des Code-Repos) und die `.env` (Vorlage `.env.prod.example`, nie im Repo). `deploy.sh` und `rollback.sh` arbeiten in diesem Ordner; `DEPLOY_DIR=<projektordner>` muss gesetzt sein (kein Standard).

## Image
Die CI baut auf `main` das Image und pusht es nach `ghcr.io/j0hxnn/db-rechnung-dashboard-code:<git-sha>`. Der Server braucht einmalig `docker login ghcr.io` mit einem Token mit `read:packages`.

## Deploy
`DEPLOY_DIR=<projektordner> scripts/deploy.sh ghcr.io/j0hxnn/db-rechnung-dashboard-code:<git-sha>`

Schritte: 1. `pg_dump -Fc` nach `.deploy/dumps/` → 2. Image ziehen → 3. `migrate` und `stufen_anlegen` (vor dem Start der neuen Version) → 4. `up -d --wait` → 5. Healthcheck im Container. Ein fehlgeschlagener Healthcheck bricht mit Exit 1 ab; die alte Version steht in `.deploy/vorher`.

## Rollback
- Ohne Migration zwischen den Versionen: `scripts/rollback.sh`
- Nach einer Migration: `scripts/rollback.sh --restore-db` (spielt den Dump aus Schritt 1 ein, danach alte Version)

## Eigener Caddy (Fallback)
Nur falls auf einem Server kein Proxy läuft: `COMPOSE_PROFILES=caddy` in `.env`, einmal `docker network create <PROXY_NETZ>` (die Datei verlangt das Netz immer), `DOMAIN` setzen. Der Caddy veröffentlicht 80 und 443, `/data` liegt auf dem Volume `caddy-data` (sonst gäbe es nach jedem Neustart neue Zertifikate). Er hat im Netz `intern` die feste Adresse `CADDY_IP` (Standard `10.254.77.10` im Subnetz `PROXY_SUBNET`, Standard `10.254.77.0/24`); das ist zugleich `TRUSTED_PROXIES`. Der Container läuft hier mit Standardbenutzer, aber ohne Capabilities außer `NET_BIND_SERVICE`. Die CI testet auch diese Variante (Job `compose-eigener-caddy`).

## Proben
`scripts/rollback_probe.sh` fährt Version 1 → 2 → zurück auf 1 (mit und ohne Dump) und misst die Dauer; die CI führt sie bei jedem PR aus (Artefakt `rollback-probe-log`).
