# T-078 Monats-Review (einfache Form mit T-077)

**Was:** `manage.py monats_review [--periode JJJJ-MM] [--neu]` erstellt für die zuletzt abgeschlossene Periode einen Bericht und speichert ihn (Tabelle Monats-Review, genau einer je Periode). Seite: `/auswertung/monatsreview/` (jüngstes) und `/auswertung/monatsreview/<Perioden-ID>/`.

**Inhalt:** Kennzahlen (Nettoerlös, variable Kosten, DB) gegen Vormonat und Vorjahr · DB2 (nach Ads) gesamt mit DB1, Ads direkt/geschlüsselt/Firmenebene und Vormonat · Top 5 und Flop 5 nach DB2 · „Ads, aber negativer DB2“ · die 5 größten Abweichungen beim DB gegen den Vormonat (Kanal/Artikel) · Kanäle/Artikel mit negativem DB · Import-Warnungen · Ergebnis der Abstimmregeln (Regel 3 geprüft; Fixkostenblock und Doppelbelastung „nicht geprüft“, solange es die Daten nicht gibt).

**Idempotent:** Ein vorhandenes Review bleibt unverändert; `--neu` überschreibt. Der Timer darf deshalb mehrfach laufen.

**Timer (Vorlage, nicht eingespielt):** `deploy/systemd/monats-review.timer` (am 3. jeden Monats, 06:15) und `.service` (ruft den Befehl im Web-Container auf). Kein Procrastinate/Worker.

**Noch nicht enthalten (Folgeaufgaben):** Plan-Vergleich (wenn Plan-Upload steht), Excel/PDF, Mail an beide Nutzer mit Link (braucht SMTP, T-104). Bis dahin: Link zur Seite weitergeben.
