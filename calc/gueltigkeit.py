"""Werte mit „gültig ab“ (T-046): welcher Eintrag gilt an einem Stichtag?

Ein Eintrag gilt ab seinem Datum bis zum Tag vor dem nächsten Eintrag. Eine
spätere Änderung verändert damit nie die Berechnung früherer Perioden.
"""

from collections.abc import Iterable
from datetime import date
from typing import Protocol


class GueltigkeitsFehler(ValueError):
    """Für den Stichtag gibt es keinen eindeutigen gültigen Eintrag."""


class MitGueltigAb(Protocol):
    @property
    def gueltig_ab(self) -> date: ...


def gueltiger_eintrag[T: MitGueltigAb](eintraege: Iterable[T], stichtag: date) -> T:
    """Der Eintrag mit dem spätesten `gueltig_ab` am oder vor dem Stichtag."""
    infrage = [e for e in eintraege if e.gueltig_ab <= stichtag]
    if not infrage:
        raise GueltigkeitsFehler(f"Kein Eintrag gültig am {stichtag}")
    neuestes = max(e.gueltig_ab for e in infrage)
    treffer = [e for e in infrage if e.gueltig_ab == neuestes]
    if len(treffer) > 1:
        raise GueltigkeitsFehler(f"Mehrere Einträge mit gültig ab {neuestes}")
    return treffer[0]
