"""Zentrale Rundung wie Excel (T-050).

Excel rundet kaufmännisch: Die Hälfte wird von der Null weg gerundet
(ROUND_HALF_UP in Pythons decimal). Pythons eingebautes round() und der
Standardkontext von decimal nutzen dagegen Banker's Rounding. Deshalb darf
im Projekt nirgends anders gerundet werden als hier.
"""

from decimal import ROUND_HALF_UP, Context, Decimal

# Eigener Kontext: unabhängig vom globalen decimal-Kontext und mit genug
# Stellen, damit quantize() bei großen Beträgen nicht abbricht.
_KONTEXT = Context(prec=60, rounding=ROUND_HALF_UP)

GELD_STELLEN = 2


def runde(wert: Decimal | int, stellen: int = GELD_STELLEN) -> Decimal:
    """Rundet `wert` auf `stellen` Nachkommastellen, Hälfte weg von der Null.

    Float wird abgelehnt (Geld nur als Decimal). Negative `stellen` runden
    wie Excel vor dem Komma (-2 = auf Hunderter).
    """
    if isinstance(wert, bool) or not isinstance(wert, Decimal | int):
        raise TypeError(f"Decimal oder int erwartet, nicht {type(wert).__name__}")
    return _KONTEXT.quantize(Decimal(wert), Decimal(1).scaleb(-stellen))
