# T-083 Überwachung (Konzept, Entwurf W5)

Nichts eingerichtet; Konten bei externen Diensten legt ein Mensch an.

## Was überwacht wird
| Prüfung | Wie | Intervall | Alarm |
|---|---|---|---|
| Login-Seite erreichbar | externer Ping-Dienst (HTTP-Check auf `https://<domain>/login/`, erwartet 200) | 5 Minuten | Mail an beide Nutzer |
| Zertifikat-Ablauf | gleicher Dienst, Zertifikatsprüfung | täglich | Warnung ab 14 Tage Restlaufzeit |
| Backup-Lebenszeichen | Backup-Skript (T-081) ruft nach Erfolg eine Heartbeat-URL auf | täglich | Alarm nach **26 Stunden** ohne Ping |
| Speicher/RAM über 80 % (optional) | Skript per Cron, Mail über ADMINS bzw. Heartbeat-Fehlschlag | stündlich | Mail |

## Dienstwahl (Vorschlag)
Ein Dienst, der beides kann (HTTP-Check + Heartbeat/Dead-man-switch), z. B. Healthchecks.io (Heartbeat) plus UptimeRobot (HTTP, 5-Minuten-Takt in der Gratis-Stufe). Beide laufen außerhalb von Hostinger. Daten: nur URL und Mailadressen, keine Kundendaten; trotzdem in T-089 als Empfänger aufnehmen.
OFFEN (Johann): Dienst wählen und Konto anlegen, beide Nutzer als Alarmempfänger eintragen. Tarife/Preise vor Entscheidung prüfen.

## Heartbeat-URL
Als Secret `BACKUP_HEARTBEAT_URL` (T-041), nicht im Repo. Erwartete Periode 24 h, Karenz 2 h (= Alarm nach 26 h).

## Testalarm (Prüfkriterium)
1. Heartbeat-URL einmal nicht aufrufen bzw. Check pausieren, bis Alarm kommt. 2. Bestätigen, dass **beide** Nutzer die Mail bekommen. Datum eintragen: ________
