"""Verknüpfung der SLS-Rechnungen mit den Vorgängen über die Belegnummer (T-133).

Versand je Artikel wie in calc/vorgang.py (`Vorgang.sls_je_artikel`): Gesamtkosten des Pakets
geteilt durch die Anzahl Artikel im Paket. Hat ein Beleg mehrere Rechnungszeilen (mehrere Pakete),
zählt die Summe der Gesamtkosten durch die Summe der Artikel. Ungerundet; gerundet wird erst beim
Ausweis. Ein Beleg ohne Rechnung fehlt im Ergebnis (calc.vorgang rechnet dann mit 0 und dem
Standardland).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from apps.imports.models import Import

from .models import SlsRechnung

NULL = Decimal(0)
BLOCK = 500  # Parametergrenze der Datenbank


@dataclass(frozen=True)
class SlsInfo:
    je_artikel: Decimal
    land: str


def sls_je_beleg(belege: Iterable[str]) -> dict[str, SlsInfo]:
    liste = sorted(set(belege))
    gesamt: dict[str, Decimal] = {}
    artikel: dict[str, int] = {}
    land: dict[str, str] = {}
    for i in range(0, len(liste), BLOCK):
        zeilen = SlsRechnung.objects.filter(
            belegnummer__in=liste[i : i + BLOCK],
            import_lauf__status=Import.Status.UEBERNOMMEN,
        ).order_by("historydatum", "id")
        for z in zeilen:
            gesamt[z.belegnummer] = gesamt.get(z.belegnummer, NULL) + z.gesamt
            artikel[z.belegnummer] = artikel.get(z.belegnummer, 0) + z.anzahl_artikel
            land[z.belegnummer] = z.land  # die jüngste Zeile gilt
    return {
        b: SlsInfo(gesamt[b] / artikel[b], land[b]) for b in gesamt if artikel[b] > 0
    }
