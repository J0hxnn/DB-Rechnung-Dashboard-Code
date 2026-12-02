"""Centgenaue Verteilung nach Gewichten, Largest Remainder (T-114). Rein, nur Decimal/ganze Zahlen.

Regel (T-114):
1. Gerechnet wird in **ganzen Cent**, exakt (Brüche statt Gleitkomma).
2. Jeder Empfänger bekommt zuerst den auf den Cent **abgerundeten** Anteil (zur Null hin).
3. Die übrigen Cents (Rest) gehen einzeln an die Empfänger mit dem **größten Rest** (Nachkomma-
   anteil des exakten Anteils). Bei **Gleichstand** entscheidet der Schlüssel (SKU) aufsteigend.
4. Die Summe der Anteile ist immer **genau** der Ausgangsbetrag.

Negative Beträge (Gutschriften) werden spiegelbildlich verteilt. Empfänger mit Gewicht 0
bekommen nie etwas. Die gleiche Logik trägt die Fixkosten-Verteilung (calc/fixkosten.py).
"""

from collections.abc import Mapping, Sequence
from decimal import Decimal
from fractions import Fraction
from typing import Any

from calc.rundung import runde


def betrag_in_cent(betrag: Decimal) -> int:
    """Betrag in ganzen Cent; lehnt float, NaN und Bruchteile von Cent ab (keine stille Rundung)."""
    if isinstance(betrag, bool) or not isinstance(betrag, Decimal):
        raise TypeError(f"Decimal erwartet, nicht {type(betrag).__name__}")
    if not betrag.is_finite():
        raise ValueError(f"Keine endliche Zahl: {betrag}")
    if runde(betrag) != betrag:
        raise ValueError(f"{betrag} ist kein ganzer Cent-Betrag (keine stille Rundung)")
    return int(betrag.scaleb(2))


def cent_in_betrag(cent: int) -> Decimal:
    return Decimal(cent).scaleb(-2)


def largest_remainder(
    cent: int, gewichte: Sequence[Decimal | int], vorrang: Sequence[Any]
) -> list[int]:
    """Verteilt `cent` ganze Cent nach `gewichte`; `vorrang[i]` entscheidet bei Gleichstand
    des Rests aufsteigend. Gibt die Cent je Eintrag zurück, Summe == cent."""
    if len(gewichte) != len(vorrang):
        raise ValueError("gewichte und vorrang müssen gleich lang sein")
    if not gewichte:
        raise ValueError("Keine Empfänger")
    bruch = []
    for g in gewichte:
        if isinstance(g, bool) or not isinstance(g, Decimal | int):
            raise TypeError(
                f"Gewicht muss Decimal oder int sein, nicht {type(g).__name__}"
            )
        if isinstance(g, Decimal) and not g.is_finite():
            raise ValueError(f"Gewicht keine endliche Zahl: {g}")
        if g < 0:
            raise ValueError("Gewichte dürfen nicht negativ sein")
        bruch.append(Fraction(g))
    summe = sum(bruch, Fraction(0))
    if summe == 0:
        if cent == 0:
            return [0] * len(gewichte)
        raise ValueError("Summe der Gewichte ist 0: es gibt nichts zum Verteilen")
    vorzeichen = -1 if cent < 0 else 1
    gesamt = abs(cent)
    exakt = [Fraction(gesamt) * b / summe for b in bruch]
    basis = [int(e) for e in exakt]  # abgerundet (alle >= 0)
    rest = gesamt - sum(basis)
    # größter Rest zuerst, bei Gleichstand Schlüssel aufsteigend
    reihenfolge = sorted(
        range(len(exakt)), key=lambda i: (-(exakt[i] - basis[i]), vorrang[i])
    )
    for i in reihenfolge[:rest]:
        basis[i] += 1
    return [vorzeichen * b for b in basis]


def verteile_nach_gewicht(
    betrag: Decimal, gewichte: Mapping[str, Decimal | int]
) -> dict[str, Decimal]:
    """Verteilt `betrag` auf die Schlüssel (z. B. SKU) im Verhältnis der Gewichte.

    Ergebnis in der Reihenfolge der aufsteigend sortierten Schlüssel; Σ == betrag exakt.
    Gleichstand beim Rest: Schlüssel aufsteigend (deterministisch, unabhängig von der
    Reihenfolge im Eingabe-Dict).
    """
    schluessel = sorted(gewichte)
    cents = largest_remainder(
        betrag_in_cent(betrag), [gewichte[k] for k in schluessel], schluessel
    )
    return {k: cent_in_betrag(c) for k, c in zip(schluessel, cents, strict=True)}


# Kurzname für Aufrufer (T-117): verteile(betrag, gewichte) == verteile_nach_gewicht(...)
verteile = verteile_nach_gewicht
