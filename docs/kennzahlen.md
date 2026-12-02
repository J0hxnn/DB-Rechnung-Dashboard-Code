# Kennzahlen der Startseite (T-073)

Die KPI-Startseite (`/`) zeigt höchstens acht Kennzahlen, je mit Vormonat, Vorjahr und (wenn
hinterlegt) Plan. Die Liste folgt der Excel (`docs/rechenlogik.md`, Abschnitt 7 „Überblick“) und steht
an einer Stelle: `KENNZAHLEN` in `apps/reports/kennzahlen.py`.

| Kennzahl | Rechnung | Excel |
|---|---|---|
| Nettoumsatz | Summe der Erlöszeilen, netto (Versand im Erlös, Artikel 1000) | ja |
| **Deckungsbeitrag** (hervorgehoben) | Erlöse − variable Kosten (Stufen mit Bezug Artikel/Bestellung) | „Summe DB“ |
| DB-Quote | DB / Nettoumsatz | – |
| Belege | Anzahl verschiedener Belegnummern der Erlöszeilen (Excel: Spalte Belegnummer, 7-stellige Zahl; Feld `position` der Datenzeile, Einstellung `BELEG_FELD` in `auswertung.py`) | „Anzahl Belege“ |
| DB je Beleg | DB / Belege | „DB je Beleg“ |
| Artikelzeilen | Erlöszeilen mit Artikel, **ohne Artikel 1000** (Versand) | „Anzahl Artikelzeilen“ |
| DB je Artikelzeile | DB / Artikelzeilen | „DB je Artikelzeile“ |
| Betriebsergebnis | DB − Fixkosten (Stufen ohne Bezug Artikel/Bestellung) | – |

Division durch 0 (kein Beleg, keine Artikelzeile, kein Umsatz) zeigt „n. v.“, nie einen Fehler. Alles
rechnet mit Decimal über `calc/formeln.py`, gerundet wird erst bei der Anzeige.

**Nicht in der Liste:** Break-even-Umsatz und Sicherheitsspanne stehen als `ZUSATZ_KENNZAHLEN` bereit
(kein Teil der Excel); wer sie zeigen will, nimmt sie in `KENNZAHLEN` auf (höchstens acht). Die
**Retourenquote** fehlt, bis die Retourendaten als Quelle feststehen [E].

**Offen [E]:** Welche Stufen variabel und welche fix sind (`VARIABLE_BEZUGSOBJEKTE`). Die Belegnummer liegt in `position` (`BELEG_FELD`), wie es die WaWi-Vorlage ablegt;
bei Daten, deren Belegnummer in `bestellnummer` steht, dort umstellen.

## Überblick Kanal × Land (T-070)

`/auswertung/ueberblick/` bildet das Excel-Blatt „Überblick“ nach (Filter Zeitraum, Kanal, Artikel wie
die Monatstabelle; Excel-Export je Block). Fünf Blöcke, je Kanal eine Zeile, je Land eine Spalte, rechts
die Zeilensumme, unten die Summenzeile:

1. **Summe DB** = Erlöse − variable Kosten je Kanal und Land (Excel: `SUMIFS(DB €, MP, Land)`)
2. **Anzahl Belege** = verschiedene Belegnummern (Excel: `UNIQUE(FILTER(Belegnummer …))`)
3. **DB je Beleg** = Block 1 / Block 2 (Excel-Block „Bestellung“)
4. **Anzahl Artikelzeilen** ohne Artikel 1000 (Excel: `COUNTIFS(Artikelnummer <> 1000 …)`)
5. **DB je Artikelzeile** = Block 1 / Block 4 (Excel-Block „Artikel“)

Summen- und Zeilensummen der Verhältnisse sind Summe DB durch Summe der Anzahl (wie `C10/C19` in der
Excel), nie die Summe von Verhältnissen. Ein Verhältnis ohne Nenner bleibt leer (wie `IFERROR`). Das **Land**
eines Belegs kommt aus den SLS-Rechnungen (Vorgangs-Belegnummer = SLS-Auftragsnummer, erster Treffer,
`docs/sls-eingangsformat.md`); ohne Treffer steht der Beleg unter „unbekannt“. Die Länder stehen nach Anzahl
Belege absteigend. Die Kanalreihenfolge der Excel (AY, Shopify, AVO, LIM, OTT, GAL, BOL) lässt sich in
`KANAL_REIHENFOLGE` (`apps/reports/ueberblick.py`) eintragen, sobald die Kanalnamen der Stammdaten feststehen.

**Offen [E]:** Johann bestätigt die Übereinstimmung am Bildschirm für einen Referenzmonat.
