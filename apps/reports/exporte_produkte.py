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


def _faktor(wert: object, mit_ads: bool) -> Decimal | None:
    """Verhältniszahl (POAS, ROAS …) auf zwei Stellen; leere Zelle bei NV oder ohne Ads-Daten."""
    if not mit_ads or wert is NV or not isinstance(wert, Decimal):
        return None
    return runde(wert, 2)


def _schluessel(z: Db2Zeile) -> str:
    """Verteilschlüssel je Zeile; bei DB1 mit dem Hinweis (T-113); die Summenzeile hat keinen."""
    if z.artikel_id is None:
        return ""
    return z.schluessel_text + (" (verschleiert Verluste)" if z.verschleiert else "")


def _hinweise(ergebnis: Db2Ergebnis, spaltenzahl: int) -> list[tuple[object, ...]]:
    """Warnungen und Abstimmung unter der Tabelle: Der Export trägt die Hinweise der Verteilung mit."""
    texte = [f"Hinweis: {w}" for w in ergebnis.warnungen]
    if ergebnis.abstimmung is not None:
        texte.append(f"Abstimmung: {ergebnis.abstimmung.meldung}")
    return [(t, *([None] * (spaltenzahl - 1))) for t in texte]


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
            _prozent(z.tacos) if ergebnis.ads_verfuegbar else None,
            _faktor(z.poas, ergebnis.ads_verfuegbar),
            _faktor(z.break_even_roas, ergebnis.ads_verfuegbar),
            _faktor(
                z.roas if z.conversion_wert is not None else None,
                ergebnis.ads_verfuegbar,
            ),
            z.plattform_umsatz,
            _faktor(z.plattform_roas, True),
            _schluessel(z),
        )

    spalten = [
        Spalte("Produkt"),
        Spalte("Nettoumsatz", "geld"),
        Spalte("DB1", "geld"),
        Spalte("DB1-Marge in %", "zahl"),
        Spalte("Ads direkt", "geld"),
        Spalte("Ads geschlüsselt", "geld"),
        Spalte("DB2 (nach Ads)", "geld"),
        Spalte("DB2-Marge in %", "zahl"),
        Spalte("TACoS in %", "zahl"),
        Spalte("POAS", "zahl"),
        Spalte("Break-even-ROAS", "zahl"),
        Spalte("ROAS", "zahl"),
        Spalte("Plattform-Umsatz (Info)", "geld"),
        Spalte("Plattform-ROAS (Info)", "zahl"),
        Spalte("Verteilschlüssel"),
    ]
    return tabelle_zu_xlsx(
        spalten,
        [zeile(z) for z in zeilen]
        + [zeile(ergebnis.summe())]
        + _hinweise(ergebnis, len(spalten)),
        blattname=blattname,
    )
