# T-085 Update-Routine (Entwurf W5)

## Fester Monatstermin
**Jeden ersten Dienstag im Monat** (Kalendereintrag: `kalender/update-monatlich.ics`). Zuständig und Vertretung: OFFEN (Johann), siehe Betriebshandbuch (T-087).

Ablauf (ca. 1 Stunde):
1. Dependabot-PRs durchsehen (T-023), `uv lock --upgrade` nur für das, was nicht automatisch kam.
2. Sicherheitsprüfung: CI-Schritt `pip-audit` grün? Fristen aus AGENTS.md: kritisch 7 Tage, hoch 30 Tage (gelten auch außerhalb des Termins).
3. Tests lokal/CI grün, Änderungen per PR auf `main`.
4. **Vor dem Deploy ein Dump:** `scripts/backup.sh` läuft (oder manuell auslösen) und das Lebenszeichen (T-083) ist frisch.
5. Deploy nach Betriebshandbuch (T-087), Caddy nur per Reload (Runbook).
6. Nachprüfung: Login-Seite erreichbar, Zertifikat gültig, ein Beispielbericht stimmt, Betreibers Seiten laufen.
7. Eintrag in die Tabelle unten.

## Nicht eingespielte Patches (mit Begründung)
| Datum | Paket/Patch | Warum nicht eingespielt | Wiedervorlage |
|---|---|---|---|
| | | | |

## Betriebssystem (geteilter Server)
Ubuntu-Updates (`unattended-upgrades`) und Neustart klärt Johann mit Betreiber; sie betreffen auch Betreibers Dienste. Stand 2026-12-02: Neustart ausstehend, offene Updates (siehe Bestandsaufnahme).

## Langfristige Termine (Kalender)
| Termin | Inhalt | Datei |
|---|---|---|
| 2027-09-01 Beginn, **2027-12-01 spätestens fertig** | Upgrade auf Django 6.2 LTS (danach keine Sicherheitsupdates mehr für 6.1) | `kalender/django-6-2-lts.ics` |
| 2028-09-01 Beginn, **2029-03-01 spätestens fertig** | Ubuntu-Release-Upgrade vor Ende des Standard-Supports (Mai 2029); mit Betreiber abstimmen | `kalender/ubuntu-release-upgrade.ics` |

Die `.ics`-Dateien in den Kalender importieren (Doppelklick). Ich habe nichts selbst in einen Kalender eingetragen.
OFFEN (Johann): Termine importieren und prüfen, ob Django 6.2 LTS und die Ubuntu-Fristen zum Zeitpunkt noch stimmen (Release-Seiten von Django und Ubuntu).
