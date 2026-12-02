# Referenzmonate für den Excel-Abgleich (T-058)

Jeder Unterordner ist ein Monat. Der Test `tests/test_golden.py` rechnet die Rohdaten mit `calc/`
nach und vergleicht jede Zelle aus `erwartet.csv` centgenau (Toleranz 0,00 €).

Dateien je Monat (UTF-8, Trennzeichen `;`, Dezimalpunkt, erste Zeile = Kopf):

| Datei | Spalten |
|---|---|
| `daten.csv` | `kanal;artikel;kostenart;betrag;basis;steuersatz` (artikel/kostenart leer = keiner; steuersatz als Anteil, z. B. 0.19, nur bei brutto) |
| `stufen.csv` | `stufe;reihenfolge` |
| `kostenarten.csv` | `kostenart;stufe` (jede Kostenart genau einer Stufe) |
| `erwartet.csv` | `ebene;schluessel;feld;wert`; Ebene `gesamt` (schluessel leer), `kanal`, `artikel`; Feld `erloese`, `kosten:<Stufe>`, `db:<Stufe>` |

Neuer Monat: Ordner anlegen, fertig; der Test findet ihn selbst. Bei Abweichung listet der Bericht
Zelle, Excel-Wert, Plattform-Wert und Differenz.

`2026-03-synthetisch` ist erfunden und von Hand nachgerechnet; es enthält keine echten Daten.
Echte Monate aus der Excel kommen hier erst nach Freigabe durch Johann hinein (keine Echtdaten im Repo,
sofern nicht ausdrücklich anonymisiert freigegeben).
