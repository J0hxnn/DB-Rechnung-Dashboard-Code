"""Fixkosten periodengerecht verteilen (T-056). Rein, nur Decimal, kein Django.

Zwei Arten laut Kostenart:
- "Jahresbetrag / 12": ``jahresbetrag_zwoelftel``
- "über Laufzeit": ``ueber_laufzeit`` (Beginn- bis Endmonat, beide eingeschlossen)

Regel für Restcents (vorläufig, Excel-Abgleich offen: T-002/T-058; umstellbar über REST_AUF):
Der Betrag wird in ganzen Cent auf die Monate verteilt (Largest Remainder, calc/verteilung.py;
bei gleichen Gewichten gleichen sich alle Reste, der Gleichstand entscheidet). Gleiche Anteile
sind der auf den Cent abgerundete Wert (zur Null hin); die übrigen Cents (Rest) bekommen die
**ersten Monate je einen Cent** zusätzlich. So ist die Summe über alle Monate immer
exakt der Ausgangsbetrag, und kein Monat weicht um mehr als einen Cent vom Nachbarn ab.
Beispiel 100,00 € auf 12 Monate: 4 Monate je 8,34 €, 8 Monate je 8,33 € (Summe 100,00 €).
Negative Beträge (Gutschriften) werden spiegelbildlich verteilt.
"""

from decimal import Decimal

from calc.verteilung import betrag_in_cent, cent_in_betrag, largest_remainder

# Die EINE Stelle für die Restcent-Regel (umstellbar, sobald die Excel-Logik aus T-002/T-058
# geklärt ist): "erste" = die ersten Monate bekommen je einen Cent mehr, "letzte" = die letzten.
REST_AUF = "erste"


def _vorrang(monate: int) -> list[int]:
    """Wer bei gleichem Rest zuerst einen Cent bekommt (aufsteigend sortiert)."""
    if REST_AUF == "erste":
        return list(range(monate))
    if REST_AUF == "letzte":
        return [-i for i in range(monate)]
    raise ValueError(f"Unbekannte Restcent-Regel: {REST_AUF}")


def verteile(betrag: Decimal, monate: int) -> list[Decimal]:
    """Verteilt `betrag` auf `monate` Monate, Summe == betrag auf den Cent.

    Gleiche Gewichte; die Restcents verteilt dieselbe Largest-Remainder-Logik wie T-114
    (calc/verteilung.py), der Gleichstand folgt REST_AUF.
    """
    if isinstance(monate, bool) or not isinstance(monate, int) or monate < 1:
        raise ValueError("monate muss eine ganze Zahl >= 1 sein")
    cent = betrag_in_cent(betrag)
    return [
        cent_in_betrag(c)
        for c in largest_remainder(cent, [1] * monate, _vorrang(monate))
    ]


def jahresbetrag_zwoelftel(jahresbetrag: Decimal) -> list[Decimal]:
    """Jahresbetrag / 12: zwölf Monatsbeträge (Januar bis Dezember)."""
    return verteile(jahresbetrag, 12)


def _monatsindex(jahr_monat: tuple[int, int]) -> int:
    jahr, monat = jahr_monat
    if not (1 <= monat <= 12):
        raise ValueError(f"Monat {monat} ungültig")
    return jahr * 12 + (monat - 1)


def ueber_laufzeit(
    betrag: Decimal, beginn: tuple[int, int], ende: tuple[int, int]
) -> dict[tuple[int, int], Decimal]:
    """Verteilt `betrag` auf alle Monate von `beginn` bis `ende` (Jahr, Monat), beide inklusive."""
    von, bis = _monatsindex(beginn), _monatsindex(ende)
    if bis < von:
        raise ValueError("ende liegt vor beginn")
    anteile = verteile(betrag, bis - von + 1)
    ergebnis: dict[tuple[int, int], Decimal] = {}
    for i, anteil in enumerate(anteile):
        jahr, monat0 = divmod(von + i, 12)
        ergebnis[(jahr, monat0 + 1)] = anteil
    return ergebnis
