# Caddy: Plattform über das externe Docker-Netz „plattform“ anbinden

**Nicht ausgeführt.** Das passiert erst nach Absprache von Johann mit Betreiber. Der Ablauf wird in der CI mit Testcontainern durchgespielt (`scripts/caddy_netz_probe.sh`, Workflow `caddy-netz`, einschließlich Rückweg).

## Ausgangslage (Bestandsaufnahme 2026-12-02)
- Betreibers Caddy: Container `aufgaben-app-caddy-1`, veröffentlicht 80/443, Netz `aufgaben-app_default`.
- Caddyfile ist ein **Einzeldatei-Mount**: `/pfad/zum/Caddyfile` → `/etc/caddy/Caddyfile`.
- Der Server ist geteilt. Betreibers Seiten dürfen nie ausfallen: **Reload statt Neustart**, nichts am Caddy-Container neu erstellen.

## Zielbild
Die Plattform (`web`) hängt ausschließlich im externen Netz `plattform`, **ohne Host-Port**. Betreibers Caddy hängt zusätzlich in diesem Netz und leitet `controlling.<domain>` an `controlling-web:8000` weiter.

## Vorbereitung (einmalig, vor der Absprache klären)
- Domain/DNS: `controlling.<domain>` zeigt per A-Eintrag auf den Server (Caddy holt das Zertifikat selbst).
- `compose.prod.yml` der Plattform: `web` mit `networks: [plattform]` und `container_name: controlling-web` (oder Netzwerk-Alias), `networks: plattform: external: true`.
- Betreiber zeigt den Namen seines Caddy-Containers (`docker ps`), hier: `aufgaben-app-caddy-1`.

## Ablauf (jeder Schritt einzeln, Ergebnis prüfen)
Variablen: `CADDY=aufgaben-app-caddy-1`, `CF=/pfad/zum/Caddyfile`.

1. **Ausgangslage festhalten.** Für jede Seite von Betreiber `curl -sI https://<seite> | head -1` und Statuscode notieren. `docker inspect -f '{{.State.StartedAt}} {{.RestartCount}}' $CADDY` notieren (muss am Ende gleich sein).
2. **Netz anlegen** (idempotent): `docker network inspect plattform >/dev/null 2>&1 || docker network create plattform`
3. **Caddy anhängen, ohne Neustart:** `docker network connect plattform $CADDY`
4. **Plattform starten** (Compose der Plattform, Dienst `web` im Netz `plattform`). Prüfen: `docker exec $CADDY wget -qO- http://controlling-web:8000/` antwortet.
5. **Caddyfile sichern:** `cp -a $CF $CF.bak-$(date +%F-%H%M)`
6. **Site-Block anhängen, in dieselbe Datei hinein** (nicht ersetzen: bei Einzeldatei-Mounts sähe der Container sonst weiter die alte Datei):
   ```
   cat >> $CF <<'BLOCK'

   controlling.<domain> {
   	encode gzip
   	reverse_proxy controlling-web:8000
   }
   BLOCK
   ```
7. **Prüfen:** `docker exec $CADDY caddy validate --config /etc/caddy/Caddyfile` muss „Valid configuration“ melden. Sonst Rückweg ab Schritt R2.
8. **Reload, kein Neustart:** `docker exec $CADDY caddy reload --config /etc/caddy/Caddyfile`
9. **Betreibers Seiten prüfen:** alle Seiten aus Schritt 1 liefern denselben Statuscode, `StartedAt` und `RestartCount` von `$CADDY` sind unverändert.
10. **Plattform prüfen:** `https://controlling.<domain>/login/` erreichbar, Zertifikat gültig.
11. **Dauerhaft machen** (Betreiber, in seiner `compose.yml`, damit ein späteres `docker compose up` das Netz nicht verliert):
    ```yaml
    services:
      caddy:
        networks: [default, plattform]
    networks:
      plattform:
        external: true
    ```
    Diese Änderung wirkt erst bei einem späteren Neuerstellen des Containers; sie ist **kein** Schritt für den Live-Betrieb.

## Rückweg (jederzeit, auch nach Schritt 8)
- **R1.** Plattform stoppen (optional, wenn nur Anbindung zurückgenommen wird).
- **R2.** Site-Block entfernen: gesicherte Datei **in** die Datei zurückschreiben: `cat $CF.bak-<zeitstempel> > $CF` (nicht `mv`/`cp` über die Datei).
- **R3.** `docker exec $CADDY caddy validate --config /etc/caddy/Caddyfile`, dann `docker exec $CADDY caddy reload --config /etc/caddy/Caddyfile`.
- **R4.** Caddy abhängen: `docker network disconnect plattform $CADDY`. Netz `plattform` darf bleiben.
- **R5.** Zeile aus Betreibers Compose (Schritt 11) wieder entfernen, falls schon eingefügt.
- **R6.** Prüfen: Betreibers Seiten wie in Schritt 1, `controlling.<domain>` liefert nicht mehr die Plattform, `StartedAt`/`RestartCount` unverändert.

## Was die CI prüft
`scripts/caddy_netz_probe.sh` baut Betreibers Stand nach (Caddy mit Einzeldatei-Caddyfile, Dummy-Seite), legt `plattform` an, hängt Caddy ohne Neustart an, hängt den Site-Block an, validiert, lädt neu und prüft Betreibers Seite plus Plattform. Danach der Rückweg R2 bis R4 mit denselben Prüfungen. Das belegt das Verfahren, nicht Betreibers echte Konfiguration.

OFFEN (Johann): Absprache mit Betreiber (Zeitpunkt, Name des Caddy-Containers, seine Compose-Änderung), Domain für die Plattform.
