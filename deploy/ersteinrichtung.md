# Ersteinrichtung auf dem Greenbomb-Server (T-087, nur Dokumentation)

Schritt für Schritt, mit genauen Befehlen. **Nichts davon wurde ausgeführt.** Hintergrund: `docs/deploy.md`.
Zielordner: `/home/johann/projekte/controlling`. Der Server ist geteilt (Betreibers Live-Dienste laufen mit):
nichts anfassen, was nicht in dieser Liste steht, und keine Befehle wie `docker compose down` in fremden Ordnern.

Wer macht was: Schritte 1 bis 9 macht Johann (bzw. die Worker-Session mit seinem Zugang), Schritt 8 (Caddy) macht **Betreiber**.

## 0. Vorher bereitlegen
- SSH-Zugang als `johann` auf den Server, Rechte für `docker` (Gruppe `docker`) und für Schritt 7 `sudo`.
- GitHub-Token (Classic, nur `read:packages`) für das Image und, falls der Code per `git clone` kommt, ein Lesezugriff auf das Repo (Deploy-Key oder Token mit `repo` lesend). Beides in den Passwortmanager, nicht in Dateien im Repo.
- Von Betreiber: Name des Docker-Netzes seines Caddy und Name seines Caddy-Containers (Schritt 4).
- DNS: `controlling.greenbomb.shop` zeigt auf den Server (macht Betreiber bzw. Johann im DNS).
- Die Git-SHA des Images, das deployt werden soll: Commit auf `main` mit grüner CI (die CI pusht `ghcr.io/j0hxnn/db-rechnung-dashboard-code:<git-sha>`).

## 1. Ordner anlegen
```sh
mkdir -p /home/johann/projekte/controlling
cd /home/johann/projekte/controlling
```

## 2. Code holen und am Image anmelden
Auf dem Server liegen nur `compose.prod.yml`, `scripts/` und `deploy/` (das Image enthält den Code). Zwei Wege:

**a) Klon (empfohlen, `git pull` aktualisiert die Skripte):**
```sh
git clone git@github.com:J0hxnn/DB-Rechnung-Dashboard-Code.git .
git checkout <git-sha>          # dieselbe SHA wie das Image
```
**b) Nur die drei Teile kopieren (vom Laptop):**
```sh
scp -r compose.prod.yml scripts deploy johann@<server>:/home/johann/projekte/controlling/
```
Am Image-Register anmelden (einmalig; das Token mit `read:packages` wird über stdin gelesen, nicht als Argument):
```sh
docker login ghcr.io -u J0hxnn --password-stdin
# Token einfügen, Enter, dann Strg+D
```
Die Anmeldedaten landen in `~/.docker/config.json`; Rechte prüfen: `chmod 600 ~/.docker/config.json`.

## 3. `.env` aus der Vorlage füllen
```sh
cp .env.prod.example .env
chmod 600 .env
openssl rand -base64 36        # Wert für POSTGRES_PASSWORD
python3 -c "import secrets; print(secrets.token_urlsafe(64))"   # Wert für DJANGO_SECRET_KEY
nano .env
```
Einzutragen: `POSTGRES_PASSWORD`, `DJANGO_SECRET_KEY`, `DOMAIN=controlling.greenbomb.shop`, `PROXY_NETZ`, `PROXY_CADDY` (Schritt 4). Beide Geheimnisse zusätzlich in den Passwortmanager (T-086). **Nicht** ändern, sobald die DB angelegt ist: `POSTGRES_PASSWORD` steckt dann im Volume.
Bleibt `COMPOSE_PROFILES` auskommentiert, wird kein eigener Caddy gestartet (richtig hier: Betreibers Caddy ist der Proxy).

## 4. PROXY_NETZ und PROXY_CADDY ablesen
Nur lesen:
```sh
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Ports}}' | grep -i caddy
docker network ls
docker network inspect <netz> --format '{{range .Containers}}{{.Name}} {{.IPv4Address}}{{"\n"}}{{end}}'
```
- `PROXY_CADDY` = Name des Caddy-Containers aus der ersten Liste (Betreibers Ordner `/pfad/zum/proxy`).
- `PROXY_NETZ` = das Netz, in dem dieser Container hängt. Ablesen: `docker inspect -f '{{json .NetworkSettings.Networks}}' <caddy-container>` (die Schlüssel sind die Netznamen).
- Gegenprobe: `docker network inspect <PROXY_NETZ>` listet den Caddy-Container unter `Containers`. Der Wert `PROXY_CADDY` sorgt dafür, dass die App `X-Forwarded-For` nur von dessen einer Adresse glaubt (streng); fehlt er, vertraut `deploy.sh` dem ganzen Netz und warnt.
Beide Werte in `.env` eintragen. Das Netz muss als **externes** Netz existieren (Betreibers Netz), `web` tritt ihm mit dem Alias `controlling-web` bei; an Betreibers Container ändert sich nichts.

## 5. Deploy
```sh
cd /home/johann/projekte/controlling
scripts/deploy.sh ghcr.io/j0hxnn/db-rechnung-dashboard-code:<git-sha>
```
Das Skript: (kein Dump beim ersten Mal) → Image ziehen → DB starten, `migrate` und `stufen_anlegen` → `up -d --wait` → Healthcheck im Container. Erwartet am Ende `HTTP 200` oder `HTTP 302` (unter 500 gilt als lebendig) und `== fertig in … s`.
Bricht es ab: Meldung lesen, `docker compose -f compose.prod.yml logs --tail=100 web`; Rückweg `scripts/rollback.sh` (beim ersten Deploy gibt es nichts zurückzurollen, dann Ursache beheben und erneut ausführen).

## 6. Ersten Admin anlegen
```sh
docker compose -f compose.prod.yml exec web python manage.py createsuperuser
```
Benutzername frei, Passwort mindestens 15 Zeichen, in den Passwortmanager. Weitere Nutzer danach über `/admin/` (siehe `docs/deploy.md`, Abschnitt Nutzer und Passwörter). Die Anmeldung läuft erst, wenn Betreibers Caddy den Block kennt (Schritt 8).

## 7. Timer für das Monats-Review (braucht `sudo`)
Die Vorlagen unter `deploy/systemd/` zeigen noch auf `/srv/controlling`; beim Einspielen den Pfad anpassen:
```sh
sed 's#/srv/controlling#/home/johann/projekte/controlling#' deploy/systemd/monats-review.service | sudo tee /etc/systemd/system/monats-review.service >/dev/null
sudo cp deploy/systemd/monats-review.timer /etc/systemd/system/monats-review.timer
sudo systemctl daemon-reload
sudo systemctl enable --now monats-review.timer
systemctl list-timers monats-review.timer          # nächster Lauf: der 3. um 06:15
```
Probelauf einmal von Hand (idempotent, schreibt nur, wenn für die zuletzt abgeschlossene Periode noch kein Review existiert; ohne abgeschlossene Periode passiert nichts):
```sh
docker compose -f compose.prod.yml exec -T web python manage.py monats_review
```
Logs: `journalctl -u monats-review.service -n 50`.

## 8. Caddy-Block an Betreiber übergeben (Betreiber macht validate und reload)
Johann gibt Betreiber `deploy/caddy/controlling.caddy` und diese Bitte:
1. Datei in den Proxy-Ordner kopieren (`/pfad/zum/proxy`) und per `import` einbinden.
2. **Er** führt `caddy validate` aus und danach den Reload seines Caddy.
3. Rückmeldung an Johann, wenn der Reload durch ist.
Wir validieren und laden Betreibers Caddy **nicht** selbst. Danach von außen prüfen:
```sh
curl -sI https://controlling.greenbomb.shop/login/ | head -5     # 200, Strict-Transport-Security, kein Server-Header
```

## 9. A9 (T-009): `docker ps` prüfen und Hinweis an Betreiber
Nur lesen:
```sh
docker ps --format 'table {{.Names}}\t{{.Ports}}'
```
Erwartet: Nur Betreibers Caddy zeigt veröffentlichte Ports (`0.0.0.0:80->80`, `443`). Unsere Container (`controlling-web-1`, `controlling-db-1` o. ä.) dürfen **keinen** Host-Port zeigen. Taucht bei uns ein `0.0.0.0:…->` auf: sofort stoppen und melden.
Hinweis an Betreiber (Hintergrund `docs/betrieb/T-009-firewall-vorschlag.md`): Docker umgeht ufw bei veröffentlichten Ports; die Hostinger-Firewall wäre die zweite Schicht. Regelvorschlag (eingehend): TCP 22, 80, 443 offen, optional UDP 41641 (Tailscale), sonst alles verwerfen. Zuweisen und aktivieren entscheidet Betreiber, weil der Server geteilt ist; danach Test von außen (SSH, https, Tailscale).

## 10. Optional: nächtlicher pg_dump — NUR NACH JOHANNS JA
Zurückgestellt (T-080, T-081); nicht einrichten, solange Johann nicht ausdrücklich zugestimmt hat. Der Dump liegt dann auf demselben Server und ersetzt keine Sicherung außerhalb (die ist offen, `docs/betrieb/T-081-backup.md`); `deploy.sh` sichert vor jedem Deploy ohnehin.
```sh
# als johann: crontab -e, eine Zeile (täglich 02:30, 14 Tage behalten)
30 2 * * * cd /home/johann/projekte/controlling && mkdir -p .deploy/dumps && docker compose -f compose.prod.yml exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > .deploy/dumps/nacht-$(date -u +\%Y\%m\%d).dump && find .deploy/dumps -name 'nacht-*.dump' -mtime +14 -delete
```
Prüfen am nächsten Tag: `ls -l .deploy/dumps/nacht-*.dump` (Datei nicht leer). Wiederherstellung: `docs/betrieb/T-082-restore-test.md`.

## Abschluss-Check
- [ ] `docker compose -f compose.prod.yml ps`: `web` und `db` healthy.
- [ ] https://controlling.greenbomb.shop/login/ erreichbar, Anmeldung mit dem Admin klappt.
- [ ] `systemctl list-timers monats-review.timer` zeigt den nächsten Lauf.
- [ ] `docker ps`: keine Host-Ports bei unseren Containern.
- [ ] Geheimnisse im Passwortmanager, `.env` mit Rechten 600, nicht im Repo.
