"""Zeichenkodierung von CSV-Dateien erkennen (T-065).

Reihenfolge: BOM (UTF-8/UTF-16), dann striktes UTF-8, dann Windows-1252
(Excel-Standard für „CSV“ unter Windows). Eine BOM wird nie Teil des Textes.
"""

from .formate import FormatFehler

_BOMS = (
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe", "utf-16"),
    (b"\xfe\xff", "utf-16"),
)


def erkenne_kodierung(daten):
    for bom, name in _BOMS:
        if daten.startswith(bom):
            return name
    try:
        daten.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        daten.decode("cp1252")
        return "cp1252"
    except UnicodeDecodeError:
        raise FormatFehler("Die Zeichenkodierung der Datei ist unbekannt.") from None


def dekodiere(daten):
    """Bytes -> (Text ohne BOM, erkannte Kodierung)."""
    name = erkenne_kodierung(daten)
    text = daten.decode(name)
    return text.removeprefix("﻿"), name
