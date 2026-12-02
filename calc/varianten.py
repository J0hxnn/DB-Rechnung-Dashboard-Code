"""Ads eines Marktplatz-Artikels auf seine Varianten-SKUs verteilen (T-127). Rein, nur Decimal.

Ein Marktplatz-Artikel (About-You-Product-ID, Otto-Artikelnummer) kann mehrere Varianten haben,
also mehrere SKUs der Warenwirtschaft. Seine Werbekosten werden im Verhältnis des **Nettoumsatzes
der SKU im selben Kanal und Monat** verteilt, centgenau nach Largest Remainder
(``calc.verteilung.verteile``, Gleichstand nach SKU aufsteigend). Regeln:
- Eine SKU ohne Umsatz oder mit negativem Umsatz (nur Retouren) zählt mit Gewicht 0.
- Hat keine SKU Umsatz, wird **gleich** verteilt.
- Die SKU „1000“ (Versand) bekommt nie Ads und wird aus der Liste entfernt.
- Doppelte SKUs zählen einmal. Bleibt keine SKU übrig, ist das ein Fehler (nicht verteilbar).
"""

from collections.abc import Collection, Mapping, Sequence
from decimal import Decimal

from calc.verteilung import verteile

NULL = Decimal(0)
KEINE_ADS = frozenset({"1000"})  # Versand


def verteile_auf_skus(
    betrag: Decimal,
    skus: Sequence[str],
    nettoumsatz: Mapping[str, Decimal],
    ausgeschlossen: Collection[str] = KEINE_ADS,
) -> dict[str, Decimal]:
    """Verteilt `betrag` auf die SKUs, Σ == betrag auf den Cent."""
    kandidaten = sorted({s for s in skus if s not in ausgeschlossen})
    if not kandidaten:
        raise ValueError("Keine SKU, auf die Ads verteilt werden dürfen")
    gewichte: dict[str, Decimal | int] = {}
    for sku in kandidaten:
        umsatz = nettoumsatz.get(sku, NULL)
        if isinstance(umsatz, bool) or not isinstance(umsatz, Decimal):
            raise TypeError(
                f"Nettoumsatz von {sku}: Decimal erwartet, nicht {type(umsatz).__name__}"
            )
        gewichte[sku] = max(umsatz, NULL)
    if all(g == 0 for g in gewichte.values()):
        gewichte = dict.fromkeys(kandidaten, 1)  # ohne Umsatz gleich verteilen
    return verteile(betrag, gewichte)
