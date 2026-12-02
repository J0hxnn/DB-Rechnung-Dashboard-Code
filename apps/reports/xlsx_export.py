"""Generischer Excel-Export (T-072): eine Tabelle aus Decimal-Werten und Text wird zur xlsx.

Regeln:
- Beträge sind Zahlenzellen mit dem Format ``#,##0.00 "€"``. Das ist die englische Schreibweise
  in der Datei; ein deutsches Excel zeigt sie als ``#.##0,00 €``.
- Texte, die mit einem Formelzeichen beginnen, werden entschärft (Apostroph davor) und immer
  als Text geschrieben, nie als Formel.
- Beträge werden nicht gerundet. Werte, die als Excel-Zahl (Double, 15 Stellen) nicht
  exakt darstellbar wären, lösen einen Fehler aus statt still zu verfälschen.
"""

import io
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

import xlsxwriter
from django.http import HttpResponse

GELD_FORMAT = '#,##0.00 "€"'  # in deutschem Excel: #.##0,00 €
MAX_ZEILEN = 1_048_576
# Zeichen, mit denen Excel/LibreOffice eine Formel beginnen: = + - @, Tab, CR, LF und die
# Vollbreiten-Varianten ＝ ＋ － ＠ (U+FF1D, U+FF0B, U+FF0D, U+FF20).
_FORMEL_ANFANG = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")
_BLATT_VERBOTEN = re.compile(r"[\[\]:*?/\\]")


@dataclass(frozen=True)
class Spalte:
    titel: str
    art: Literal["text", "geld", "zahl"] = "text"


def entschaerfen(text: str) -> str:
    """Stellt Texten, die wie eine Formel beginnen, einen Apostroph voran."""
    return "'" + text if text.startswith(_FORMEL_ANFANG) else text


def _als_excel_zahl(
    wert: Decimal,
) -> float:  # float-ok: Excel speichert Zahlen als Double
    if not wert.is_finite():
        raise ValueError(f"Keine endliche Zahl: {wert}")
    zahl = float(wert)  # float-ok: nur zur Ausgabe, exakt per Decimal(repr()) geprüft
    if Decimal(repr(zahl)) != wert:
        raise ValueError(
            f"Wert {wert} ist in Excel nicht exakt darstellbar (mehr als 15 Stellen)"
        )
    return zahl


def summen(
    spalten: Sequence[Spalte], zeilen: Iterable[Sequence[object]]
) -> dict[int, Decimal]:
    """Exakte Spaltensummen (Decimal) für Geld- und Zahlspalten, Schlüssel = Spaltenindex."""
    ergebnis = {i: Decimal(0) for i, s in enumerate(spalten) if s.art != "text"}
    for zeile in zeilen:
        for i in ergebnis:
            wert = zeile[i]
            if wert is not None:
                ergebnis[i] += Decimal(wert)  # type: ignore[arg-type]
    return ergebnis


def tabelle_zu_xlsx(
    spalten: Sequence[Spalte],
    zeilen: Iterable[Sequence[object]],
    blattname: str = "Export",
    summenzeile: bool = False,
) -> bytes:
    """Erzeugt die xlsx als Bytes. ``zeilen``: je Zeile ein Wert pro Spalte; Geld/Zahl als
    Decimal (oder None), Text als str (oder None)."""
    if not blattname or len(blattname) > 31 or _BLATT_VERBOTEN.search(blattname):
        raise ValueError("Ungültiger Blattname")
    zeilen = list(zeilen)
    if len(zeilen) + 2 > MAX_ZEILEN:
        raise ValueError("Zu viele Zeilen für ein Excel-Blatt")
    puffer = io.BytesIO()
    mappe = xlsxwriter.Workbook(
        puffer,
        {
            "in_memory": True,
            "strings_to_formulas": False,
            "strings_to_numbers": False,
            "strings_to_urls": False,
        },
    )
    blatt = mappe.add_worksheet(blattname)
    kopf = mappe.add_format({"bold": True})
    geld = mappe.add_format({"num_format": GELD_FORMAT})
    zahl = mappe.add_format({"num_format": "#,##0.00"})
    fett_geld = mappe.add_format({"num_format": GELD_FORMAT, "bold": True})
    fett_zahl = mappe.add_format({"num_format": "#,##0.00", "bold": True})

    for c, spalte in enumerate(spalten):
        blatt.write_string(0, c, entschaerfen(spalte.titel), kopf)
    for r, zeile in enumerate(zeilen, start=1):
        if len(zeile) != len(spalten):
            raise ValueError(f"Zeile {r} hat {len(zeile)} statt {len(spalten)} Werte")
        for c, (spalte, wert) in enumerate(zip(spalten, zeile, strict=True)):
            if wert is None:
                continue
            if spalte.art == "text":
                blatt.write_string(r, c, entschaerfen(str(wert)))
            else:
                if not isinstance(wert, Decimal):
                    raise TypeError(
                        f"Spalte {spalte.titel!r}: Decimal erwartet, nicht {type(wert).__name__}"
                    )
                blatt.write_number(
                    r, c, _als_excel_zahl(wert), geld if spalte.art == "geld" else zahl
                )
    if summenzeile:
        r = len(zeilen) + 1
        blatt.write_string(r, 0, "Summe", kopf)
        for c, wert in summen(spalten, zeilen).items():
            blatt.write_number(
                r,
                c,
                _als_excel_zahl(wert),
                fett_geld if spalten[c].art == "geld" else fett_zahl,
            )
    blatt.freeze_panes(1, 0)
    blatt.autofit()
    mappe.close()
    return puffer.getvalue()


XLSX_TYP = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def xlsx_antwort(inhalt: bytes, dateiname: str) -> HttpResponse:
    """HTTP-Antwort für den Download (Dateiname wird bereinigt)."""
    sauber = re.sub(r"[^A-Za-z0-9._-]", "_", dateiname)
    if not sauber.lower().endswith(".xlsx"):
        sauber += ".xlsx"
    antwort = HttpResponse(inhalt, content_type=XLSX_TYP)
    antwort["Content-Disposition"] = f'attachment; filename="{sauber}"'
    antwort["X-Content-Type-Options"] = "nosniff"
    return antwort
