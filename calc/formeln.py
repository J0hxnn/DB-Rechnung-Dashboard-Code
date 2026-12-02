"""Formelkatalog der Deckungsbeitragsrechnung (T-052).

Alle Größen sind Decimal (int ist erlaubt, float wird abgelehnt). Es wird
nicht gerundet; gerundet wird erst beim Ausweis mit `calc.rundung.runde`
(Rundungszeitpunkt: T-051).

Division durch null liefert `NV` ("n. v.") statt eines Absturzes. Ein
Break-even gibt es nur bei positivem Stück-DB bzw. positiver DB-Quote;
sonst ist er nicht definiert und ebenfalls `NV`. `NV` aus einer Vorstufe
wird durchgereicht.

Hinweis: Das DB-Volumen zieht die variablen Kosten genau einmal ab
(DB = Erlöse − variable Kosten), anders als eine Quellformel im Lexikon.
"""

from decimal import Decimal


class _NichtVerfuegbar:
    """Definierter Zustand „n. v.“ (nicht verfügbar), Singleton."""

    _instanz = None

    def __new__(cls):
        if cls._instanz is None:
            cls._instanz = super().__new__(cls)
        return cls._instanz

    def __repr__(self):
        return "NV"

    def __str__(self):
        return "n. v."

    def __bool__(self):
        return False


NV = _NichtVerfuegbar()

Ergebnis = Decimal | _NichtVerfuegbar


def _d(wert, name: str = "Wert"):
    """Lässt NV durch und lehnt alles außer Decimal/int ab (kein float)."""
    if wert is NV:
        return NV
    if isinstance(wert, bool) or not isinstance(wert, Decimal | int):
        raise TypeError(f"{name}: Decimal erwartet, nicht {type(wert).__name__}")
    return Decimal(wert)


def stueck_db(preis, variable_stueckkosten) -> Decimal:
    """Stück-DB = Preis − variable Stückkosten."""
    return _d(preis, "preis") - _d(variable_stueckkosten, "variable_stueckkosten")


def db(erloese, variable_kosten) -> Decimal:
    """DB = Erlöse − variable Kosten."""
    return _d(erloese, "erloese") - _d(variable_kosten, "variable_kosten")


def betriebsergebnis(db_summe, fixkosten) -> Decimal:
    """Betriebsergebnis = DB − Fixkosten."""
    return _d(db_summe, "db_summe") - _d(fixkosten, "fixkosten")


def db_quote(db_summe, nettoumsatz) -> Ergebnis:
    """DB-Quote = DB / Nettoumsatz; NV bei Nettoumsatz 0."""
    db_summe, nettoumsatz = _d(db_summe, "db_summe"), _d(nettoumsatz, "nettoumsatz")
    if NV in (db_summe, nettoumsatz) or nettoumsatz == 0:
        return NV
    return db_summe / nettoumsatz


def breakeven_menge(fixkosten, stueck_db_wert) -> Ergebnis:
    """Break-even-Menge = Fixkosten / Stück-DB; NV bei Stück-DB <= 0."""
    fixkosten, stueck_db_wert = (
        _d(fixkosten, "fixkosten"),
        _d(stueck_db_wert, "stueck_db"),
    )
    if NV in (fixkosten, stueck_db_wert) or stueck_db_wert <= 0:
        return NV
    return fixkosten / stueck_db_wert


def breakeven_umsatz(fixkosten, db_quote_wert) -> Ergebnis:
    """Break-even-Umsatz = Fixkosten / DB-Quote; NV bei DB-Quote <= 0."""
    fixkosten, db_quote_wert = _d(fixkosten, "fixkosten"), _d(db_quote_wert, "db_quote")
    if NV in (fixkosten, db_quote_wert) or db_quote_wert <= 0:
        return NV
    return fixkosten / db_quote_wert


def sicherheitsspanne(umsatz, breakeven_umsatz_wert) -> Ergebnis:
    """Sicherheitsspanne = (Umsatz − Break-even-Umsatz) / Umsatz; NV bei Umsatz 0."""
    umsatz, be = _d(umsatz, "umsatz"), _d(breakeven_umsatz_wert, "breakeven_umsatz")
    if NV in (umsatz, be) or umsatz == 0:
        return NV
    return (umsatz - be) / umsatz


def durchschnitt(summe, anzahl) -> Ergebnis:
    """Durchschnitt = Summe / Anzahl (z. B. DB je Beleg, DB je Artikelzeile); NV bei Anzahl 0."""
    summe, anzahl = _d(summe, "summe"), _d(anzahl, "anzahl")
    if NV in (summe, anzahl) or anzahl == 0:
        return NV
    return summe / anzahl
