"""Periodenzuordnung nach fester Regel (T-055, Gerüst).

Der Monat eines Vorgangs ist der Monat in Ortszeit Berlin (calc/zeit.py,
T-106). Offen ist nur, welchem Monat eine **Retoure** zugeordnet wird:

- BUCHUNGSMONAT: dem Monat der Retoure (sie mindert den Erlös, wenn sie
  passiert). Beispiel: Bestellung 30.11., Retoure 05.12. -> Retoure im Dezember.
- URSPRUNGSMONAT: dem Monat der Ursprungsbestellung (ältere Perioden
  ändern sich nachträglich). Beispiel: Retoure im November.

Welche Regel die Excel anwendet, legt T-002 fest. Bis dahin ist
`AKTIVE_REGEL` ein **vorläufiger** Wert (`REGEL_BESTAETIGT = False`); wird sie
bestätigt oder geändert, ändert sich nur diese eine Stelle. Bestellungen
(und alle anderen Vorgänge) werden immer nach ihrem eigenen Zeitpunkt
zugeordnet.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from calc.zeit import periode_von


class Regel(Enum):
    BUCHUNGSMONAT = "buchungsmonat"
    URSPRUNGSMONAT = "ursprungsmonat"


AKTIVE_REGEL = Regel.BUCHUNGSMONAT
REGEL_BESTAETIGT = False


@dataclass(frozen=True)
class Vorgang:
    class Art(Enum):
        BESTELLUNG = "bestellung"
        RETOURE = "retoure"

    art: Art
    zeitpunkt: datetime
    ursprung: datetime | None = None  # Zeitpunkt der Ursprungsbestellung (bei Retouren)


def periode_zuordnen(vorgang: Vorgang, regel: Regel | None = None) -> tuple[int, int]:
    """(Jahr, Monat), dem der Vorgang zugeordnet wird."""
    regel = regel or AKTIVE_REGEL
    if vorgang.art is Vorgang.Art.RETOURE and regel is Regel.URSPRUNGSMONAT:
        if vorgang.ursprung is None:
            raise ValueError(
                "Retoure ohne Ursprungsbestellung kann nicht nach Ursprungsmonat zugeordnet werden"
            )
        return periode_von(vorgang.ursprung)
    return periode_von(vorgang.zeitpunkt)
