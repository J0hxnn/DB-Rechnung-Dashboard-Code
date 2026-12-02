"""Excel-Downloads der Auswertungsseiten (T-072), über den generischen Export in xlsx_export.py."""

from decimal import Decimal

from calc.formeln import NV
from calc.rundung import runde

from .auswertung import DbZeile
from .kennzahlen import ANZAHL, PROZENT, KennzahlAnzeige
from .xlsx_export import Spalte, tabelle_zu_xlsx


def rangliste_xlsx(zeilen: list[DbZeile], bezeichnung: str, blattname: str) -> bytes:
    """Rangliste (Reihenfolge wie auf der Seite) mit Summenzeile; Beträge sind schon auf Cent gerundet."""
    return tabelle_zu_xlsx(
        [
            Spalte(bezeichnung),
            Spalte("Nettoerlös", "geld"),
            Spalte("Variable Kosten", "geld"),
            Spalte("Deckungsbeitrag", "geld"),
        ],
        [(z.name, z.erloese, z.variable_kosten, z.db) for z in zeilen],
        blattname=blattname,
        summenzeile=True,
    )


def _anzeigewert(wert: object, art: str) -> Decimal | None:
    """Nur für die Anzeige gerundet: Geld auf Cent, Quoten in Prozent mit zwei Stellen; NV = leere Zelle."""
    if wert is None or wert is NV or not isinstance(wert, Decimal):
        return None
    return runde(wert * 100, 2) if art == PROZENT else runde(wert, 2)


def kennzahlen_xlsx(anzeigen: list[KennzahlAnzeige], blattname: str) -> bytes:
    """Kennzahlen mit Vormonat, Vorjahr und Plan. Quoten stehen in Prozent (Spalte Einheit)."""
    zeilen = []
    for a in anzeigen:
        art = a.kennzahl.art
        zeilen.append(
            (
                a.kennzahl.name,
                "%" if art == PROZENT else "Anzahl" if art == ANZAHL else "€",
                _anzeigewert(a.aktuell, art),
                _anzeigewert(a.vormonat, art),
                _anzeigewert(a.vorjahr, art),
                _anzeigewert(a.plan, art),
            )
        )
    return tabelle_zu_xlsx(
        [
            Spalte("Kennzahl"),
            Spalte("Einheit"),
            Spalte("Ist", "zahl"),
            Spalte("Vormonat", "zahl"),
            Spalte("Vorjahr", "zahl"),
            Spalte("Plan", "zahl"),
        ],
        zeilen,
        blattname=blattname,
    )
