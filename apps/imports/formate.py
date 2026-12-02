"""Deutsche Zahlen- und Datumsformate lesen (T-064).

Beträge werden direkt aus Text in Decimal umgewandelt, nie über float.
Mehrdeutige Werte liefern eine Warnung statt stillem Raten.
"""

import csv
import datetime as dt
import io
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation


class FormatFehler(ValueError):
    """Wert ist kein lesbarer Betrag/Datum (Meldung auf Deutsch)."""


@dataclass(frozen=True)
class Gelesen:
    wert: object
    warnungen: tuple[str, ...] = field(default_factory=tuple)


_DE_VOLL = re.compile(r"^[+-]?\d{1,3}(\.\d{3})+(,\d+)?$")  # 1.234,56 / 1.234.567
_DE_KOMMA = re.compile(r"^[+-]?\d+,\d+$")  # 1234,56
_PLAIN = re.compile(r"^[+-]?\d+(\.\d+)?$")  # 1234 / 1234.56
_EN_VOLL = re.compile(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$")  # 1,234.56
_DREIER = re.compile(r"^[+-]?\d{1,3}[.,]\d{3}$")  # 1.234 oder 1,234: mehrdeutig


def parse_betrag(roh):
    """Text/int/Decimal -> Gelesen(Decimal). float ist hier nicht erlaubt."""
    if isinstance(roh, bool | float):
        raise FormatFehler("Betrag liegt als Gleitkommazahl vor; Text erwartet.")
    if isinstance(roh, int | Decimal):
        return Gelesen(Decimal(roh))
    original = str(roh).replace("\u00a0", " ").strip()
    text = original.replace(" ", "")
    text = text.removesuffix("€").removesuffix("EUR").strip()
    if not text:
        raise FormatFehler("Betrag fehlt.")
    warnungen = ()
    if _DREIER.match(text):
        # "1.234" kann 1234 (deutsch) oder 1,234 (englisch) sein; "1,234" analog.
        warnungen = (f"Mehrdeutiger Wert „{text}“: als deutsche Schreibweise gelesen.",)
        norm = text.replace(".", "").replace(",", ".")
    elif _DE_VOLL.match(text):
        norm = text.replace(".", "").replace(",", ".")
    elif _DE_KOMMA.match(text):
        norm = text.replace(",", ".")
    elif _PLAIN.match(text):
        norm = text
    elif _EN_VOLL.match(text):
        warnungen = (f"Wert „{text}“ ist englisch geschrieben (1,234.56).",)
        norm = text.replace(",", "")
    else:
        raise FormatFehler(f"„{original}“ ist kein gültiger Betrag.")
    try:
        return Gelesen(Decimal(norm), warnungen)
    except InvalidOperation:
        raise FormatFehler(f"„{original}“ ist kein gültiger Betrag.") from None


_DATUM_DE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})$")
_DATUM_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_EXCEL_NULL = dt.date(1899, 12, 30)


def excel_seriendatum(zahl):
    """Excel-Datumszahl (1900-System) -> date. Serie 60 (fiktiver 29.02.1900) ist ungültig."""
    zahl = int(zahl)  # Uhrzeitanteil wird verworfen
    if zahl == 60:
        raise FormatFehler("Excel-Datumszahl 60 (29.02.1900) gibt es nicht.")
    if not 1 <= zahl <= 2958465:
        raise FormatFehler(
            f"Excel-Datumszahl {zahl} liegt außerhalb des gültigen Bereichs."
        )
    if zahl < 60:
        return dt.date(1899, 12, 31) + dt.timedelta(days=zahl)
    return _EXCEL_NULL + dt.timedelta(days=zahl)


def parse_datum(roh):
    """Text (TT.MM.JJJJ, TT.MM.JJ, JJJJ-MM-TT), Excel-Zahl, date/datetime -> Gelesen(date)."""
    if isinstance(roh, dt.datetime):
        return Gelesen(roh.date())
    if isinstance(roh, dt.date):
        return Gelesen(roh)
    if isinstance(roh, int | float) and not isinstance(roh, bool):
        return Gelesen(excel_seriendatum(roh))
    text = str(roh).strip()
    if not text:
        raise FormatFehler("Datum fehlt.")
    warnungen = ()
    if m := _DATUM_DE.match(text):
        tag, monat, jahr = int(m[1]), int(m[2]), m[3]
        if len(jahr) == 2:
            j = int(jahr)
            jahr_voll = 2000 + j if j <= 69 else 1900 + j
            warnungen = (f"Zweistelliges Jahr in „{text}“ als {jahr_voll} gelesen.",)
        else:
            jahr_voll = int(jahr)
    elif m := _DATUM_ISO.match(text):
        jahr_voll, monat, tag = int(m[1]), int(m[2]), int(m[3])
    elif _PLAIN.match(text) and "." not in text:
        return Gelesen(
            excel_seriendatum(int(text)), (f"„{text}“ als Excel-Datumszahl gelesen.",)
        )
    else:
        raise FormatFehler(f"„{text}“ ist kein gültiges Datum (erwartet TT.MM.JJJJ).")
    try:
        return Gelesen(dt.date(jahr_voll, monat, tag), warnungen)
    except ValueError:
        raise FormatFehler(f"„{text}“ ist kein existierendes Datum.") from None


def erkenne_trennzeichen(text):
    """Semikolon oder Komma, bestimmt an den ersten nichtleeren Zeilen (Anführungszeichen beachtet).

    Eine Kommentarzeile vor dem Kopf (z. B. „# Bitte beachten Sie …“) enthält kein Trennzeichen
    und zählt deshalb nicht mit: Gewählt wird das Zeichen, das in mehr der ersten 20 Zeilen
    vorkommt; bei Gleichstand gilt das Semikolon (deutsche Exporte).
    """
    zeilen = [z for z in text.splitlines() if z.strip()][:20]
    mit_semikolon = mit_komma = 0
    for zeile in zeilen:
        ohne_zitate = re.sub(r'"[^"]*"', "", zeile)
        mit_semikolon += ";" in ohne_zitate
        mit_komma += "," in ohne_zitate
    return ";" if mit_semikolon and mit_semikolon >= mit_komma else ","


def lese_csv_text(text):
    """CSV-Text -> Liste von Zeilen (Listen von Strings); Trennzeichen wird erkannt."""
    return list(
        csv.reader(io.StringIO(text, newline=""), delimiter=erkenne_trennzeichen(text))
    )
