"""Sicheres Einlesen von Importdateien (T-060).

- Makros werden nie ausgeführt (keep_vba=False, es gibt keinen Office-Prozess).
- Formeln werden nie ausgewertet: gelesen wird nur der von Excel gespeicherte
  Wert (data_only=True); fehlt er, kommt None.
- defusedxml ist installiert; openpyxl nutzt es dann automatisch gegen
  XXE und Entity-Expansion. Das prüft `pruefe_xml_schutz`.
"""

from openpyxl import load_workbook


class DateiNichtLesbar(Exception):
    """Datei lässt sich nicht (sicher) einlesen."""


def pruefe_xml_schutz():
    """Bricht ab, wenn defusedxml fehlt (sonst wäre openpyxl ungeschützt)."""
    try:
        import defusedxml  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("defusedxml fehlt: xlsx-Import ist deaktiviert") from exc


def lese_xlsx(datei, blatt=None):
    """Liefert die Zeilen eines Blatts als Liste von Tupeln (Rohwerte)."""
    pruefe_xml_schutz()
    try:
        mappe = load_workbook(datei, read_only=True, data_only=True, keep_vba=False)
    except Exception as exc:
        raise DateiNichtLesbar("Die Excel-Datei lässt sich nicht einlesen.") from exc
    try:
        ws = mappe[blatt] if blatt else mappe.worksheets[0]
        return [tuple(z) for z in ws.iter_rows(values_only=True)]
    finally:
        mappe.close()
