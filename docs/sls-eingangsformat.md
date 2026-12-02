# SLS-Versandrechnungen (Import-Vorlage, T-133)

Die Abrechnung des Versanddienstleisters („SLS“) je Paket. Land und Versandkosten kommen von hier in
die Vorgänge (DB1). Format wie das Excel-Blatt `tbl_SLS Rechnungen`; der Import erkennt die Spalten
**ohne Zuordnung** an ihren Überschriften. Seite: `/sls/import/` (Upload mit Vorschau, danach übernehmen).

Beispiel: `tests/fixtures/sls/rechnungen.csv` (erfunden, keine echten Daten).

## Spalten

| Spalte | Pflicht | Inhalt |
|---|---|---|
| `Historydatum` | ja | Datum der Rechnungszeile (`TT.MM.JJJJ`, `JJJJ-MM-TT` oder Excel-Datum) |
| `Belegnummer` | ja | Belegnummer der SLS-Rechnung (10-stellig); Teil des Schlüssels eines Pakets |
| `Auftragsnummer` | ja | **Schlüssel zu den Vorgängen** (7-stellig, siehe unten) |
| `Länderbezeichnung` | ja | Zielland des Pakets (bestimmt auch den Rückversand-Satz) |
| `Versandart` | nein | |
| `Gewicht` | nein | in kg |
| `Paketnummer` | nein | gehört mit der Belegnummer zum Schlüssel eines Pakets |
| `Anz. Art.` | ja | Anzahl Artikel im Paket, mindestens 1 |
| `Pick`, `Pack`, `Pack weitere Art.`, `Versandpreis` | nein | Teilbeträge in Euro (fehlend = 0) |
| `Gesamt` | ja | Gesamtkosten des Pakets in Euro |

`URL zur Sendungsverfolgung` und weitere Spalten werden gelesen, aber nicht gespeichert.

## Rechnung

- In der Excel gilt `Gesamt = Pick + Pack + Pack weitere Art. + Versandpreis` (alle 8006 Zeilen des
  Blatts). Weicht eine Zeile ab, warnt die Vorschau; **Gesamt aus der Datei zählt**.
- **Versand je Artikel** (`Vorgang.sls_je_artikel` in `calc/vorgang.py`) = Gesamt / Anz. Art. der Zeile.
  Ungerundet; gerundet wird erst beim Ausweis.
- **Verknüpfung (wie die Excel):** Die Excel schlägt mit der Vorgangs-Belegnummer (7-stellig, in der
  Plattform `Datenzeile.position`) als **Zahl** in der Spalte **Auftragsnummer** der SLS-Rechnungen nach
  (`XLOOKUP(Belegnummer*1, …)`), nicht in der 10-stelligen SLS-Belegnummer. Beispiel (erfunden):
  Vorgang `2608554` trifft die SLS-Zeile mit Auftragsnummer `2608554` (SLS-Belegnummer z. B.
  `2600000042`). `02608554` und `2608554.0` treffen dieselbe Zeile; `A-77` ist keine Zahl und trifft nie.
  Es gilt der **erste Treffer** (Reihenfolge der Datei, bei mehreren Importen der ältere), keine Summe über
  mehrere Zeilen: Versand je Artikel = Gesamt / Anz. Art. dieser Zeile, Land = deren Länderbezeichnung.
  In der Beispiel-Excel haben 16 von 7989 Auftragsnummern mehr als eine Rechnungszeile (8 davon mit
  unterschiedlichen Werten); dort entscheidet der erste Treffer.
- `apps/sls/verknuepfung.py` → `sls_je_beleg(belege)` liefert je Vorgangs-Belegnummer Versand je Artikel
  und Land. Ein Beleg ohne Treffer fehlt im Ergebnis (der Rechenkern nimmt dann 0 und das Standardland).
  Für die Sonderposition Artikel 1000 (Versand) ist der Hinversand 0, das regelt `calc/vorgang.py`.

## Kontrollsumme

Die Vorschau zeigt Gesamt und Artikelzahl. Nach der Übernahme stimmt `services.stimme_ab` Datei,
gespeicherte Kontrollsumme und übernommene Zeilen ab (Gesamt, Versandpreis, Artikel); Abweichung = Fehler.

## Blockiert / Warnung

- **Blockiert:** Pflichtspalte fehlt oder leer, Datum nicht lesbar, Anz. Art. kleiner 1, unlesbare Zahl,
  gleiche Belegnummer **und** Paketnummer zweimal in der Datei.
- **Warnung:** Gesamt weicht von der Summe der Teilbeträge ab, negativer Betrag, gleiche Belegnummer
  ohne Paketnummer zweimal.
- **Zweiter Import:** Belegnummer + Paketnummer, die schon übernommen sind, melden eine Kollision;
  „ersetzen“ nimmt den alten Import zurück. Dieselbe Datei zweimal wird als Dublette erkannt.
