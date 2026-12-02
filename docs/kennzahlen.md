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
