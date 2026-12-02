"""Fixkosten periodengerecht verteilen (T-056). Rein, nur Decimal, kein Django.

Zwei Arten laut Kostenart:
- "Jahresbetrag / 12": ``jahresbetrag_zwoelftel``
- "über Laufzeit": ``ueber_laufzeit`` (Beginn- bis Endmonat, beide eingeschlossen)

Regel für Restcents (vorläufig, Excel-Abgleich offen: T-002/T-058; umstellbar über REST_AUF):
Der Betrag wird in ganzen Cent auf die Monate verteilt. Gleiche Anteile sind der
auf den Cent abgerundete Wert (zur Null hin); die übrigen Cents (Rest) bekommen die
**ersten Monate je einen Cent** zusätzlich. So ist die Summe über alle Monate immer
exakt der Ausgangsbetrag, und kein Monat weicht um mehr als einen Cent vom Nachbarn ab.
Beispiel 100,00 € auf 12 Monate: 4 Monate je 8,34 €, 8 Monate je 8,33 € (Summe 100,00 €).
Negative Beträge (Gutschriften) werden spiegelbildlich verteilt.
"""

from decimal import Decimal

from calc.rundung import runde

CENT = Decimal("0.01")

# Die EINE Stelle für die Restcent-Regel (umstellbar, sobald die Excel-Logik aus T-002/T-058
# geklärt ist): "erste" = die ersten Monate bekommen je einen Cent mehr, "letzte" = die letzten.
REST_AUF = "erste"


def _bekommt_restcent(index: int, rest: int, monate: int) -> bool:
    if REST_AUF == "erste":
        return index < rest
    if REST_AUF == "letzte":
        return index >= monate - rest
    raise ValueError(f"Unbekannte Restcent-Regel: {REST_AUF}")


def _pruefe_betrag(betrag: Decimal) -> int:
    """Gibt den Betrag in ganzen Cent zurück; lehnt float, NaN und Bruchteile von Cent ab."""
    if isinstance(betrag, bool) or not isinstance(betrag, Decimal):
        raise TypeError(f"Decimal erwartet, nicht {type(betrag).__name__}")
    if not betrag.is_finite():
        raise ValueError(f"Keine endliche Zahl: {betrag}")
    if runde(betrag) != betrag:
        raise ValueError(f"{betrag} ist kein ganzer Cent-Betrag (keine stille Rundung)")
    return int(betrag.scaleb(2))


def verteile(betrag: Decimal, monate: int) -> list[Decimal]:
    """Verteilt `betrag` auf `monate` Monate, Summe == betrag auf den Cent."""
    if isinstance(monate, bool) or not isinstance(monate, int) or monate < 1:
        raise ValueError("monate muss eine ganze Zahl >= 1 sein")
    cent = _pruefe_betrag(betrag)
    vorzeichen = -1 if cent < 0 else 1
    basis, rest = divmod(abs(cent), monate)
    return [
        Decimal(
            vorzeichen * (basis + (1 if _bekommt_restcent(i, rest, monate) else 0))
        ).scaleb(-2)
        for i in range(monate)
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
