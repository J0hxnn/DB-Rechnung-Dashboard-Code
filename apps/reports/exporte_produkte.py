"""Excel-Download der Produktansicht (T-118) über den generischen Export in xlsx_export.py."""

from decimal import Decimal

from calc.formeln import NV
from calc.rundung import runde

from .db2 import Db2Ergebnis, Db2Zeile
from .xlsx_export import Spalte, tabelle_zu_xlsx


def _prozent(marge: object) -> Decimal | None:
    """Marge in Prozent mit zwei Stellen (nur Anzeige); NV = leere Zelle."""
    if marge is NV or not isinstance(marge, Decimal):
        return None
    return runde(marge * 100, 2)


def produkte_xlsx(
    ergebnis: Db2Ergebnis, zeilen: list[Db2Zeile], blattname: str
) -> bytes:
    """Reihenfolge wie auf der Seite, mit eigener Summenzeile: Die Margen der Summenzeile stammen aus
    den Summen, nicht aus einer Summe der Margen. Der Verteilschlüssel steht im Export."""

    def zeile(z: Db2Zeile) -> tuple[object, ...]:
        return (
            z.name,
            z.nettoumsatz,
            z.db1,
            _prozent(z.db1_marge),
            z.ads_direkt,
            z.ads_geschluesselt,
            z.db2,
            _prozent(z.db2_marge),
            z.schluessel_text,
        )

    return tabelle_zu_xlsx(
        [
            Spalte("Produkt"),
            Spalte("Nettoumsatz", "geld"),
            Spalte("DB1", "geld"),
            Spalte("DB1-Marge in %", "zahl"),
            Spalte("Ads direkt", "geld"),
            Spalte("Ads geschlüsselt", "geld"),
            Spalte("DB2 (nach Ads)", "geld"),
            Spalte("DB2-Marge in %", "zahl"),
            Spalte("Verteilschlüssel"),
        ],
        [zeile(z) for z in zeilen] + [zeile(ergebnis.summe())],
        blattname=blattname,
    )
