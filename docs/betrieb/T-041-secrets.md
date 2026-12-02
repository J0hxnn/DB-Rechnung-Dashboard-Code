# T-041 Secrets verwalten

## Regel
Geheimnisse (`DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, SMTP-Zugang, Backup-Schlüssel, Heartbeat-URL) stehen **nie im Repo**. Sie liegen in einer Datei **außerhalb des Repos**, Besitzer = Dienstnutzer, Rechte `600`. Vorlage der Namen: `.env.example` (ohne Werte).

## Anwendung (`config/secrets.py`)
- `NAME_FILE=/pfad/datei` → Wert aus der Datei; Start bricht ab, wenn die Datei im Repo liegt oder Rechte über 600 hat.
- sonst Umgebungsvariable `NAME` (Compose: `env_file:` auf die Datei außerhalb des Repos).
- Ohne `DJANGO_SECRET_KEY` bricht der Start ab (Produktion immer, Entwicklung nur mit `DJANGO_DEBUG=1` und Dummy).

## Server (später, nicht eingerichtet)
`/srv/controlling/secrets.env`, `chmod 600`, Besitzer Dienstnutzer. Kopie der Werte im gemeinsamen Passwortmanager (T-086).

## Ablauf bei Leak (Geheimnis ausgeflossen)
1. Betroffenes Geheimnis benennen, Zeitpunkt festhalten. Bei Personenbezug Ablauf Datenpanne (docs/recht/T-092).
2. Neues Geheimnis erzeugen (`python -c "import secrets; print(secrets.token_urlsafe(64))"`).
3. In der Secrets-Datei und im Passwortmanager ersetzen, Container neu starten.
4. Folgen: neuer `DJANGO_SECRET_KEY` meldet alle Nutzer ab (gewollt). DB-Passwort: zuerst in PostgreSQL ändern (`ALTER USER`), dann Datei. Backup-Schlüssel: neues restic-Repo-Passwort (`restic key`), alten Schlüssel entfernen.
5. Im Git-Verlauf gefunden: Geheimnis gilt als verbrannt (Schritt 2–3), Historie nur zusätzlich bereinigen.
6. Sicherheits-Protokoll (T-042) auf verdächtige Logins prüfen; Vorfall dokumentieren.
