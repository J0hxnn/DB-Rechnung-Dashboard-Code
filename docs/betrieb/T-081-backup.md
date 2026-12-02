# T-081 Backup-Skript (Entwurf W5)

Skript: `scripts/backup.sh` (restic, DB-Dump `pg_dump -Fc` + Uploads, verschlüsselt). **Nicht ausgeführt, nicht auf dem Server installiert.**

## Aufruf (später, per Cron/systemd-Timer auf dem Server)
Umgebungsvariablen aus einer Datei mit Rechten 600, nicht im Repo (T-041).

## Ziel ohne Löschrecht für den Server
Der Server-Zugang soll am Ziel nur anhängen dürfen. Mit restic geht das z. B. über **restic REST-Server im `--append-only`-Modus** oder ein Ziel mit Objekt-Sperre/getrennten Schlüsseln. Aufräumen (`restic forget --keep-daily 30 --keep-monthly 12 --prune`) macht ein getrennter Zugang (Johann, nicht der Server).
OFFEN (Johann): Ziel auswählen (EU-Standort, AV-Vertrag, Kosten prüfen) und Append-only-Variante festlegen.

## Prüfkriterien (noch zu testen)
- [ ] Täglicher Dump + Uploads verschlüsselt am Ziel.
- [ ] Test: Server-Zugangsdaten können am Ziel nicht löschen/überschreiben.
- [ ] Repo-Passwort zusätzlich im Passwortmanager (T-086).
- [ ] Restore-Test nach T-082.
