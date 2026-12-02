# T-080 Datensicherungsplan (Entwurf)

Stand: Entwurf W5. Angaben in [eckigen Klammern] sind Annahmen.

**RPO/RTO:** Höchstens 24 Stunden Datenverlust; Plattform wieder nutzbar innerhalb von 2 Werktagen.

| Was | Wie oft | Wie lange | Wohin | Zuständig |
|---|---|---|---|---|
| PostgreSQL-Dump (`pg_dump -Fc`) | täglich [nachts] | [30 Tage täglich, 12 Monate monatlich] | externes Ziel, verschlüsselt (z. B. restic), nicht Hostinger | W5 einrichten, Johann Vertretung Betreiber/[Name] |
| Upload-Archiv (Rohdateien) | täglich | wie Löschkonzept (T-091) | wie oben | wie oben |
| Konfiguration (Compose, Caddy-Site-Block, .env-Vorlage ohne Werte) | bei Änderung, im Code-Repo | unbegrenzt | Git | Entwickler |
| Secrets, Backup-Schlüssel | bei Änderung | – | gemeinsamer Passwortmanager (T-086), nicht nur Server | beide Nutzer |

**Reihenfolge der Wiederherstellung:** 1. Server/Docker steht (T-014) → 2. Konfiguration aus Git → 3. Secrets aus Passwortmanager → 4. DB-Dump einspielen → 5. Uploads → 6. Zeilenzahlen und eine DB-Summe prüfen (T-082) → 7. Caddy-Site-Block, Login testen.

**Hostinger-Backup-Stufe:** Standard ist wöchentlich, täglich gegen Aufpreis. Snapshots gelten **nicht** als Backup (nur einer, verfällt nach einem Tag). Ein Hostinger-Restore überschreibt den ganzen Server, auch Betreibers Dienste.
OFFEN (Johann): Entscheidung wöchentlich oder täglich (Aufpreis im hPanel ablesen): ________
OFFEN (Johann): Externes Backup-Ziel (Anbieter, Standort EU, AV-Vertrag) und Aufbewahrungsfristen bestätigen.

Zugangsdaten des Servers am Ziel: nur Schreiben/Anhängen, kein Löschen/Überschreiben (T-081, testen).
