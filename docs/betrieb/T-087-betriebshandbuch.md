# T-087 Betriebshandbuch

Für die Controlling-Plattform auf dem **eigenen Server** mit eigenem Caddy. Stand: Entwurf W5, 2026-12-02. Angaben mit „OFFEN (Johann)“ liefert ein Mensch; sie stehen bewusst nicht hier, solange sie nicht bekannt sind. **Eine Kopie dieses Dokuments gehört zusätzlich außerhalb des Servers abgelegt** (OFFEN (Johann): Ort, z. B. Anhang im Passwortmanager).

## 1. Architektur
Drei Container aus `compose.prod.yml` (Details und Befehle: `docs/deploy.md`):

| Dienst | Aufgabe | Ports |
|---|---|---|
| `caddy` | HTTPS automatisch, leitet an `web:8000` (Caddyfile im Repo, Domain aus `.env`) | 80, 443 (auch UDP 443), als Einziger nach außen |
| `web` | Django mit gunicorn und WhiteNoise (Image aus der CI, `ghcr.io/…:<git-sha>`) | keine |
| `db` | PostgreSQL 18, Daten im Volume `db-data` | keine |

Login der Plattform: Passwort, bewusst ohne 2FA, zwei Nutzer. Datenquellen: Warenwirtschaft, TB.One, Avocado Store (manueller Upload). Es gibt keinen Django-Admin. Es teilt sich **nichts** mit anderen Diensten: Der Server gehört der Plattform allein.

## 2. Server und Standort
- Anbieter, Standort (Rechenzentrum, Land) und Backup-Standort: OFFEN (Johann). Der Standort muss in den Datenschutzhinweis (T-093, Umgebungsvariable `DATENSCHUTZ_STANDORT_TEXT`) und in die Auftragsverarbeitung (`docs/recht/T-088`) eingetragen werden.
- Zugang: SSH nur mit Schlüssel (Passwort-Login aus), Alias `db-rechnung`. Eine Firewall am Anbieter und `ufw` lassen nur 22, 80 und 443 ein (Go-live-Check `docs/betrieb/T-095-golive-check.md` prüft das von außen). Stand des Einrichtens: OFFEN.

## 3. Zuständigkeiten
| Aufgabe | Zuständig | Vertretung |
|---|---|---|
| Betrieb, Deploy, Updates | OFFEN (Johann) | OFFEN (Johann) |
| Backup-Kontrolle (täglicher Lebenszeichen-Alarm, Restore-Test) | OFFEN (Johann) | OFFEN (Johann) |
| Konto beim Server-Anbieter | OFFEN (Johann) | OFFEN (Johann) |
| Monatsabschluss und Monats-Review | Nutzer der Plattform | |

## 4. Deploy und Rollback
Alles in `docs/deploy.md`. Kurz:
- **Deploy:** `scripts/deploy.sh ghcr.io/j0hxnn/db-rechnung-dashboard-code:<git-sha>`. Das Skript sichert zuerst die Datenbank (`pg_dump -Fc` nach `.deploy/dumps/`), zieht das Image, führt `migrate` und `stufen_anlegen` aus und startet mit `up -d --wait`. Schlägt der Healthcheck fehl, bricht es ab; die alte Version steht in `.deploy/vorher`.
- **Rollback:** ohne Migration `scripts/rollback.sh`; nach einer Migration `scripts/rollback.sh --restore-db` (spielt den Dump aus dem Deploy zurück). Die CI übt beides bei jedem PR (`scripts/rollback_probe.sh`).
- **Caddy** läuft im selben Compose-Projekt; Änderungen am `Caddyfile` wirken mit `docker compose exec caddy caddy reload --config /etc/caddy/Caddyfile` ohne Neustart. Vorher `caddy validate`.
- **Domain und Zertifikate:** `DOMAIN` in `.env`; Zertifikate liegen im Volume `caddy-data` (nie löschen, sonst Rate-Limit der CA). DNS A/AAAA muss auf den Server zeigen.

## 5. Konfiguration und Geheimnisse
- `.env` auf dem Server (Vorlage `.env.prod.example`), **nicht im Repo**, Rechte 600, Kopie im Passwortmanager (T-086). Ablauf bei Leak: `docs/betrieb/T-041-secrets.md`.
- Wichtige Variablen: `DOMAIN`, `POSTGRES_PASSWORD`, `DJANGO_SECRET_KEY`. Optional: `DJANGO_ADMINS` (Adressen für Fehlermails, T-084), `APP_VERSION` (Git-SHA im Mailbetreff), `IMPRESSUM_URL`, `DATENSCHUTZ_VERANTWORTLICHER`, `DATENSCHUTZ_STANDORT_TEXT`, `SECURITY_LOG_FILE`.
- **Client-IP:** Hinter Caddy sieht Django zunächst nur die Proxy-Adresse. `TRUSTED_PROXIES` (Netze in CIDR-Schreibweise, kommagetrennt; Standard in `compose.prod.yml`: `172.16.0.0/12`, die Docker-Netze; PR #138) lässt die Plattform die echte IP aus `X-Forwarded-For` nehmen. Mehrere Proxys hintereinander werden übersprungen, was ein Client vorn in den Header schreibt, zählt nie. Die IP wirkt auf Kontosperre und Sicherheitsprotokoll. Läuft ein vorgeschalteter Caddy in einem anderen Netz, den Wert in `.env` anpassen.

## 6. Backup und Restore
- Plan und Zuständigkeit: `docs/betrieb/T-080-datensicherungsplan.md` (täglich verschlüsselt außerhalb des Servers, 30 Tage täglich, 12 Monate monatlich; Schlüssel zusätzlich im Passwortmanager). Skript: `scripts/backup.sh` (restic, DB-Dump plus Uploads), Hinweise: `docs/betrieb/T-081-backup.md`.
- **Restore-Test:** vor dem Go-live und danach quartalsweise gegen die echte Sicherung (`docs/betrieb/T-082-restore-test.md`); das Verfahren übt die CI wöchentlich (`restore-probe`, Protokoll als Artefakt). Ein Wiederherstellen über die Snapshot- oder Backup-Funktion des Anbieters überschreibt den ganzen Server: nur im Notfall, nie zum Testen.
- Externes Backup-Ziel (Anbieter, Standort, Löschschutz): OFFEN (Johann).
- Reihenfolge im Ernstfall: Server steht → `docker compose` mit `.env` aus dem Passwortmanager → Datenbank-Dump einspielen → Uploads → Login und eine Summe prüfen.

## 7. Updates
Monatlicher Termin (erster Dienstag), Ablauf, Fristen und Liste nicht eingespielter Patches: `docs/betrieb/T-085-update-routine.md`. Anwendung: Abhängigkeiten über Dependabot und `pip-audit` in der CI, Deploy immer mit Dump vorher. Betriebssystem: automatische Sicherheitsupdates (`unattended-upgrades`) mit Neustartregel, Stand auf dem neuen Server: OFFEN. Langfristig: Django 6.2 LTS bis Dezember 2027, Ubuntu-Release-Upgrade vor Mai 2029 (Kalenderdateien in `docs/betrieb/kalender/`).

## 8. Überwachung, Logs, Alarme
- Überwachung von außen (Login-Seite alle 5 Minuten, Zertifikatsablauf, Backup-Lebenszeichen nach 26 Stunden ohne Meldung): `docs/betrieb/T-083-ueberwachung.md`. Dienst und Konto: OFFEN (Johann).
- Fehlermails: `DJANGO_ADMINS`; die Mails enthalten keine Nutzer-, Anfrage- oder Variablendaten (T-084). Versand über den SMTP-Zugang (T-104, OFFEN).
- Logs: Docker-Logs der Container (Rotation 10 MB × 5, `deploy/compose-logging.yml`), Sicherheitsprotokoll (90 Tage), Zugriffslogs 14 Tage (`docs/recht/T-091-loeschkonzept.md`).

## 9. Wiederkehrende Aufgaben der Plattform
- **Monatsabschluss:** Seite „Perioden“ (`/perioden/`). Ein abgeschlossener Monat nimmt keine Importe und keine Stammdatenänderungen mit Wirkung mehr an; Ads müssen vorher zugeordnet oder bewusst auf Firmenebene gebucht sein. Wiederöffnen nur mit Begründung, wird protokolliert.
- **Monats-Review:** `manage.py monats_review` (idempotent). Timer-Vorlage `deploy/systemd/monats-review.timer` (am 3. jeden Monats); Einspielen auf dem Server: OFFEN. Seite: `/auswertung/monatsreview/`.

## 10. RPO und RTO
Höchstens 24 Stunden Datenverlust; die Plattform ist innerhalb von 2 Werktagen wieder nutzbar.

## 11. Datenpanne
Ablauf in `docs/recht/T-092-datenpanne.md`: Entscheidung durch Johann, Meldung an die Landesdatenschutzbehörde binnen 72 Stunden (außer voraussichtlich kein Risiko), jede Panne intern dokumentieren. Datenschutz- und Verfahrensunterlagen: `docs/recht/`.

## 12. Go-live und Support
- Vor dem Go-live: Go-live-Check (`docs/betrieb/T-095-golive-check.md`), Restore-Test, Passwortmanager-Tresor vollständig (T-086), Kurzanleitung für die Nutzer (`docs/betrieb/kurzanleitung.html`).
- Support des Server-Anbieters: Zugang und Supportweg OFFEN (Johann); Zugangsdaten nur im Passwortmanager.
