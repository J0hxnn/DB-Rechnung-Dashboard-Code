# T-086 Gemeinsamer Passwortmanager-Tresor (Vorlage, Entwurf W5)

**Hier stehen nie echte Passwörter**, nur welche Einträge es geben muss.

OFFEN (Johann): Welcher Passwortmanager (muss gemeinsamen Tresor für 2 Nutzer können)? Eintragen: ________

Tresor „Controlling-Plattform“, beide Nutzer mit vollem Zugriff:

| Eintrag | Inhalt | Hinweis |
|---|---|---|
| hPanel (Hostinger) | Login, Wiederherstellungscodes, 2FA-Entscheidung (T-016) | Codes in separatem Feld |
| Domain/DNS | Registrar-Login, DNS-Zugang | – |
| SSH-Schlüssel Server | privater Schlüssel oder Verweis, Passphrase | nie nur auf einem Rechner |
| Datenbank-Zugang | DB-Nutzer, Passwort | gleich wie Secret der App |
| Plattform-Admin | Admin-Login der Plattform | – |
| Externes Backup-Ziel | Zugang des Kontos (Löschen erlaubt) | getrennt vom Schreibzugang des Servers |
| Backup-Schlüssel | restic-Passwort (T-081) | ohne ihn ist kein Restore möglich |
| Überwachung | Konto Ping-Dienst, Heartbeat-URL | T-083 |
| Mail-Versand | SMTP-Zugang | T-104 |

Prüfung: Jeder Nutzer kommt allein (ohne den anderen) an alle Einträge. Test mit Datum, ohne Passwörter zu notieren: ________
