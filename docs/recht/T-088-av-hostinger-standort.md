# T-088 Auftragsverarbeitung Hostinger und Serverstandort – Entwurf W5

Stand: Entwurf. OFFEN (Johann): Die Belege (DPA-PDF, Screenshots) muss ein Mensch im hPanel holen.

## Bereits festgestellt (per API, lesend)
- VPS srvXXXXXXX, Plan KVM 2, Rechenzentrum-ID **19** (laut API; Ort nicht genannt).
- Ob ID 19 = Frankfurt oder woanders: **nicht belegt.** [H-LOC] sagt nur „Germany“. Ablesen im hPanel unter VPS > Übersicht.
- Hostinger-Firewall: keine angelegt.

## Aufgaben
| Nr | Was | Wer | Beleg |
|---|---|---|---|
| 1 | Hostinger-DPA als PDF herunterladen (gilt mit Annahme der AGB) | Mensch (hPanel/Hostinger-Rechtsseite) | PDF mit Datum und Kontoname im Dateinamen |
| 2 | Serverstandort im hPanel ablesen | Mensch | Screenshot |
| 3 | Standort der Backups/Snapshots im hPanel ablesen | Mensch | Screenshot |
| 4 | Liste der Unterauftragsverarbeiter einmal durchsehen (Soll) | Mensch/W5 | Notiz mit Datum |

## Vorlage Ablage
`docs/datenschutz/belege/` : `hostinger-dpa_<Stand>_<Konto>.pdf`, `standort-server_<Datum>.png`, `standort-backup_<Datum>.png`.

## Offen
- Falls der Standort nicht in der EU liegt: Rückmeldung an Orchestrator, dann Entscheidung nötig.
- Wenn Backups außerhalb von Hostinger liegen (T-082?), braucht der Backup-Anbieter einen eigenen AV-Vertrag.
