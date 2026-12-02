"""Schlüsselvergleich (T-124): DB2 je Produkt unter zwei Verteilschlüsseln nebeneinander.

Zeigt, wie stark der Verteilschlüssel das Ergebnis prägt. Beide Rechnungen laufen über denselben
Rechenkern wie die Produktansicht (db2_je_produkt), nur mit einem für alle Kostentöpfe
vorgegebenen Schlüssel. Ads direkt sind vom Schlüssel unabhängig.
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.imports.models import Kanal, Periode
from calc.ads_verteilung import Schluessel

from .db2 import Db2Ergebnis, Db2Zeile, db2_je_produkt

SCHLUESSEL = {s.value: s for s in Schluessel}


@dataclass(frozen=True)
class VergleichsZeile:
    artikel_id: int
    name: str
    db1: Decimal
    ads_a: Decimal
    ads_b: Decimal
    db2_a: Decimal
    db2_b: Decimal

    @property
    def differenz(self) -> Decimal:
        """DB2 unter B minus DB2 unter A."""
        return self.db2_b - self.db2_a

    @property
    def kippt(self) -> bool:
        """Das Vorzeichen des DB2 wechselt: unter einem Schlüssel Gewinn, unter dem anderen Verlust."""
        return (self.db2_a < 0) != (self.db2_b < 0)


@dataclass(frozen=True)
class Schluesselvergleich:
    a: Schluessel
    b: Schluessel
    zeilen: list[VergleichsZeile]
    ergebnis_a: Db2Ergebnis
    ergebnis_b: Db2Ergebnis

    @property
    def warnungen(self) -> list[str]:
        hinweis = [
            f"Verteilschlüssel {s.value}: verschleiert Verluste"
            for s in (self.a, self.b)
            if s is Schluessel.DB1
        ]
        return hinweis + [
            w
            for w in dict.fromkeys(
                self.ergebnis_a.warnungen + self.ergebnis_b.warnungen
            )
            if "verschleiert Verluste" not in w
        ]


def vergleiche(
    periode: Periode, a: Schluessel, b: Schluessel, kanal: Kanal | None = None
) -> Schluesselvergleich:
    ea = db2_je_produkt(periode, kanal, vorgabe=a)
    eb = db2_je_produkt(periode, kanal, vorgabe=b)
    zeilen_b: dict[int | None, Db2Zeile] = {z.artikel_id: z for z in eb.zeilen}
    zeilen = []
    for za in ea.zeilen:
        zb = zeilen_b.get(za.artikel_id)
        if zb is None:  # beide Rechnungen haben dieselben Produkte; defensiv
            continue
        assert za.artikel_id is not None
        zeilen.append(
            VergleichsZeile(
                za.artikel_id, za.name, za.db1, za.ads, zb.ads, za.db2, zb.db2
            )
        )
    zeilen.sort(key=lambda z: (-abs(z.differenz), z.name))
    return Schluesselvergleich(a, b, zeilen, ea, eb)
