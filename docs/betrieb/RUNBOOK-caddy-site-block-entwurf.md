# Runbook (Entwurf): Plattform hinter dem vorhandenen Caddy einhängen

Erst ausführen, wenn W1 ein deploybares Image hat und der Task Manager freigibt. Betrifft Betreibers Seiten: Reload, kein Neustart.

Ist-Stand: Container `aufgaben-app-caddy-1`, Caddyfile als **Einzeldatei-Mount** `/pfad/zum/Caddyfile` -> `/etc/caddy/Caddyfile`. Netz `aufgaben-app_default`. Daten/Zertifikate in Volumes `aufgaben-app_caddy_data/config`.
Achtung Einzeldatei-Mount: Wird die Datei per „neue Datei + ersetzen“ geschrieben (neuer Inode), sieht der Container weiter die alte. Daher direkt in die Datei schreiben (`cat > datei`, nicht `mv`), danach im Container prüfen.

1. Vorher: Betreibers Seiten notieren und mit `curl -sI https://<seite>` Status prüfen (Ausgangslage).
2. Sichern: `cp -a Caddyfile Caddyfile.bak-$(date +%F-%H%M)` (Ablage im selben Ordner).
3. Container der Plattform ins Netz `aufgaben-app_default` hängen (Compose `networks: external`), **ohne Host-Port**.
4. Site-Block ans Ende anfügen (`>>`), Domain/Port nach Absprache:
   `controlling.<domain> { encode gzip; reverse_proxy <container>:<port> }`
5. Prüfen: `docker exec aufgaben-app-caddy-1 caddy validate --config /etc/caddy/Caddyfile` und `diff` Host-Datei gegen Container-Datei (`docker exec … cat`).
6. Nur bei „Valid configuration“: `docker exec aufgaben-app-caddy-1 caddy reload --config /etc/caddy/Caddyfile`. Kein `docker restart`.
7. Danach: Betreibers Seiten wie in Schritt 1 prüfen (gleiche Statuscodes), neue Domain prüfen, Zertifikat holt Caddy selbst (DNS A-Eintrag muss vorher stehen).
8. Rollback: `cp -a Caddyfile.bak-<ts> Caddyfile` (in die Datei hinein schreiben, s. o.), erneut validate + reload, Seiten prüfen. Plattform-Container danach stoppen.
