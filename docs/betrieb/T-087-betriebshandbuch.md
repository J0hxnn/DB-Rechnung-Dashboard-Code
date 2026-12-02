# T-087 Betriebshandbuch (Entwurf)

Stand: Entwurf W5. Kopie bitte zusätzlich außerhalb des Servers ablegen (OFFEN (Johann): Ablageort, z. B. Passwortmanager-Anhang oder Drive).

## 1. Architektur
Controlling-Plattform (Django, PostgreSQL, HTMX) im Container, **hinter dem vorhandenen Caddy** (Container `aufgaben-app-caddy-1`) mit eigenem Site-Block. Der Server (Hostinger KVM 2, Ubuntu 24.04) ist **geteilt** mit Betreibers Diensten und JoFlo/Claude Code. Login der Plattform: Passwort, bewusst ohne 2FA, 2 Nutzer.
Datenquellen: Warenwirtschaft, TB.One, Avocado Store.

## 2. Serverstandort
OFFEN (Johann): Standort im hPanel ablesen (Rechenzentrum-ID 19, Ort nicht belegt), siehe docs/recht/T-088. Eintragen: ________

## 3. Zuständigkeiten
| Aufgabe | Zuständig | Vertretung |
|---|---|---|
| Betrieb, Deploy | OFFEN (Johann) | OFFEN (Johann) |
| Backup-Kontrolle | OFFEN (Johann) | OFFEN (Johann) |
| Hostinger-Konto | Johann | OFFEN (Johann) |

## 4. Deploy und Rollback
Neues Image bauen → auf Server ziehen → Container neu starten. Der Caddy gehört zum eigenen Server der Plattform (Deploy und Rollback: siehe die Deploy-Doku aus PR #97). Rollback: vorheriges Image-Tag starten. OFFEN: Dieses Handbuch ist noch für den geteilten Server geschrieben und wird für den neuen eigenen Server überarbeitet.

## 5. Backup und Restore
Plan: docs/betrieb/T-080-datensicherungsplan.md. Restore-Test vor Go-live, dann quartalsweise (T-082), Protokoll mit Datum/Dauer/Ergebnis. **Ein Hostinger-Restore überschreibt den ganzen Server (auch Betreibers Dienste) – nicht im Betrieb testen.**

## 6. Update-Routine
Ubuntu: unattended-upgrades aktiv; ausstehender Neustart und offene Updates klärt Johann mit Betreiber (Server geteilt). Anwendung: Abhängigkeiten über `uv.lock`, Tests grün vor Deploy. Zertifikate erneuert Caddy selbst; Überwachung warnt vor Ablauf (T-083).

## 7. RPO/RTO
Max. 24 Stunden Datenverlust, nutzbar innerhalb von 2 Werktagen.

## 8. Datenpanne
Ablauf: docs/recht/T-092-datenpanne.md (Meldung binnen 72 Stunden an die Landesdatenschutzbehörde, außer voraussichtlich kein Risiko; jede Panne intern dokumentieren).

## 9. Hostinger-Support
Zugang über hPanel (Konto Johann). OFFEN (Johann): Kundennummer/Supportweg eintragen, nicht Passwörter. Passwörter nur im Passwortmanager (T-086).
