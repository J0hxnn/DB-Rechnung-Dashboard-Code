"""Kennzahlen je Produkt nach Ads (T-118, T-119): reine Funktionen auf Decimal, ohne Django.

DB2 = DB1 − Ads direkt − Ads geschlüsselt (T-117). Es wird nicht gerundet; gerundet wird erst beim
Ausweis. Division durch 0 und nicht definierte Fälle ergeben `NV` ("n. v."); NV aus einer Vorstufe
wird durchgereicht.
"""

from decimal import Decimal

from calc.formeln import NV, Ergebnis, db_quote


def _d(wert, name: str):
    """Lässt NV durch und lehnt alles außer Decimal/int ab (kein float)."""
    if wert is NV:
        return NV
    if isinstance(wert, bool) or not isinstance(wert, Decimal | int):
        raise TypeError(f"{name}: Decimal erwartet, nicht {type(wert).__name__}")
    return Decimal(wert)


def ads(ads_direkt, ads_geschluesselt) -> Decimal:
    """Ads gesamt = direkt zugeordnet + geschlüsselt verteilt."""
    return _d(ads_direkt, "ads_direkt") + _d(ads_geschluesselt, "ads_geschluesselt")


def db2(db1, ads_direkt, ads_geschluesselt) -> Decimal:
    """DB2 (nach Ads) = DB1 − Ads direkt − Ads geschlüsselt."""
    return _d(db1, "db1") - ads(ads_direkt, ads_geschluesselt)


def marge(db_wert, nettoumsatz) -> Ergebnis:
    """DB-Marge = DB / Nettoumsatz (für DB1 und DB2); NV bei Nettoumsatz 0."""
    return db_quote(db_wert, nettoumsatz)


def tacos(ads_gesamt, nettoumsatz) -> Ergebnis:
    """TACoS = Ads / Gesamtumsatz; NV bei Umsatz 0."""
    return _verhaeltnis(ads_gesamt, nettoumsatz, "ads_gesamt", "nettoumsatz")


def poas(db1, ads_gesamt) -> Ergebnis:
    """POAS = DB1 / Ads (Gewinnschwelle 1); NV ohne Ads."""
    return _verhaeltnis(db1, ads_gesamt, "db1", "ads_gesamt")


def break_even_roas(db1_marge) -> Ergebnis:
    """Break-even-ROAS = 1 / DB1-Marge; nur bei positiver Marge definiert, sonst NV."""
    m = _d(db1_marge, "db1_marge")
    if m is NV or m <= 0:
        return NV
    return Decimal(1) / m


def roas(conversion_wert, ads_gesamt) -> Ergebnis:
    """ROAS = zugeordneter Umsatz (Conversion-Wert) / Ads; NV ohne Conversion-Wert oder ohne Ads."""
    if conversion_wert is None:
        return NV
    return _verhaeltnis(conversion_wert, ads_gesamt, "conversion_wert", "ads_gesamt")


def _verhaeltnis(zaehler, nenner, name_z: str, name_n: str) -> Ergebnis:
    z, n = _d(zaehler, name_z), _d(nenner, name_n)
    if z is NV or n is NV or n == 0:
        return NV
    return z / n
