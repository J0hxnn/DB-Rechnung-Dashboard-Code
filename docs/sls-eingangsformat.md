# SLS-Versandrechnungen (Import-Vorlage, T-133)

Die Abrechnung des Versanddienstleisters („SLS“) je Paket. Land und Versandkosten kommen von hier in
die Vorgänge (DB1). Format wie das Excel-Blatt `tbl_SLS Rechnungen`; der Import erkennt die Spalten
**ohne Zuordnung** an ihren Überschriften. Seite: `/sls/import/` (Upload mit Vorschau, danach übernehmen).

Beispiel: `tests/fixtures/sls/rechnungen.csv` (erfunden, keine echten Daten).

## Spalten

| Spalte | Pflicht | Inhalt |
|---|---|---|
| `Historydatum` | ja | Datum der Rechnungszeile (`TT.MM.JJJJ`, `JJJJ-MM-TT` oder Excel-Datum) |
| `Belegnummer` | ja | Schlüssel zur Verknüpfung mit den Vorgängen |
| `Auftragsnummer` | nein | |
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
- **Versand je Artikel** (`Vorgang.sls_je_artikel` in `calc/vorgang.py`) = Gesamt / Anz. Art. Hat ein
  Beleg mehrere Pakete, gilt Σ Gesamt / Σ Anz. Art. Ungerundet; gerundet wird erst beim Ausweis. Für die
  Sonderposition Artikel 1000 (Versand) ist der Hinversand 0, das regelt `calc/vorgang.py`.
- **Verknüpfung:** `apps/sls/verknuepfung.py` → `sls_je_beleg(belege)` liefert je Belegnummer Versand je
  Artikel und Land. Ein Beleg ohne Rechnung fehlt im Ergebnis (der Rechenkern nimmt dann 0 und das
  Standardland).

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
