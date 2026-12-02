# T-091 Löschkonzept – Entwurf W5

OFFEN (Johann): Fristen sind Vorschläge, Johann/Steuerberater bestätigen. Handelsrechtliche Aufbewahrung gilt für Buchungsbelege in der Buchhaltung, nicht für die Kopien hier (siehe T-094).

| Datenart | Wo | Vorschlag Dauer | Löschweg |
|---|---|---|---|
| Rohdateien (Uploads/Importe) | Server-Dateisystem | [nach erfolgreichem Import 90 Tage] | Cron-Job löscht Datei; Test: Datei danach wirklich weg (Dateisystem, nicht nur DB) |
| Importdaten (Datenbank) | DB | [bis zur Abnahme der Periode, sonst laufend] | Löschskript je Periode |
| Anwendungs-/Proxy-Logs (IP) | Container-Logs, Caddy | [14 Tage] | logrotate/Docker `max-file` |
| journald | Server | Größenlimit (`SystemMaxUse`), T-015 | journald.conf |
| Backups | [Ziel T-081] | [30 Tage Rotation] | Retention im Backup-Werkzeug; gelöschte Daten verschwinden aus Backups erst nach Ablauf |
| Nutzerkonten | DB | Löschen bei Ausscheiden | Admin-Funktion |

## Prüfkriterium Test
Upload-Datei anlegen, löschen, danach im Dateisystem und in Backups (nach Frist) nicht mehr auffindbar. Ergebnis hier eintragen: ________
