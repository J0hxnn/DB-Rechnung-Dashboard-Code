"""Pauschale gegen Ist: Abgleich der Provision je Bestellung und je Monat (T-099 Teil 2), rein.

Die Pauschale ist die hinterlegte Regel (Satz des Kanals auf den Erlös nach Retoure, Excel-Kette
in calc/vorgang.py), das Ist ist die Nettogebühr der Provisionsabrechnung (calc/provision.py,
Erstattungen mindern). Beide Seiten sind **netto** und je Bestellnummer **ungerundet**; gerundet
wird erst die Summe auf den Cent (Leitlinie).

DB1 rechnet weiter mit der Pauschale. Dieser Abgleich zeigt nur die Differenz; es gibt keine
automatische Umstellung auf die Ist-Werte. Gibt es für den Zeitraum keine Abrechnung, ist die
Pauschale ein **geschätzter** Wert (`geschaetzt`).

Differenz = Ist − Pauschale: positiv heißt, die Abrechnung war teurer als die Pauschale.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from calc.rundung import runde

NULL = Decimal(0)


def _pruefe(werte: Mapping[str, Decimal], name: str) -> None:
    for schluessel, wert in werte.items():
        if isinstance(wert, bool) or not isinstance(wert, Decimal):
            raise TypeError(
                f"{name}[{schluessel!r}]: Decimal erwartet, nicht {type(wert).__name__}"
            )


@dataclass(frozen=True)
class Bestellabgleich:
    bestellnummer: str
    pauschale: Decimal | None  # None: Bestellung nicht in den Daten
    ist: Decimal | None  # None: Bestellung nicht in der Abrechnung

    @property
    def status(self) -> str:
        if self.pauschale is not None and self.ist is not None:
            return "beide"
        return "nur_ist" if self.pauschale is None else "nur_pauschale"

    @property
    def differenz(self) -> Decimal | None:
        if self.pauschale is None or self.ist is None:
            return None
        return self.ist - self.pauschale


@dataclass(frozen=True)
class MonatsAbgleich:
    bestellungen: tuple[Bestellabgleich, ...]

    def _summe(self, status: str, feld: str) -> Decimal:
        return sum(
            (getattr(b, feld) for b in self.bestellungen if b.status == status), NULL
        )

    def _anzahl(self, status: str) -> int:
        return sum(1 for b in self.bestellungen if b.status == status)

    # Bestellungen in Abrechnung und Daten: nur diese sind direkt vergleichbar
    @property
    def anzahl_vergleichbar(self) -> int:
        return self._anzahl("beide")

    @property
    def pauschale_vergleichbar(self) -> Decimal:
        return runde(self._summe("beide", "pauschale"))

    @property
    def ist_vergleichbar(self) -> Decimal:
        return runde(self._summe("beide", "ist"))

    @property
    def differenz_vergleichbar(self) -> Decimal:
        return runde(
            sum(
                (b.differenz for b in self.bestellungen if b.differenz is not None),
                NULL,
            )
        )

    @property
    def abweichung_vergleichbar(self) -> Decimal | None:
        """Differenz in Anteilen der Pauschale (0,1 = 10 % teurer); None ohne Pauschale."""
        pauschale = self._summe("beide", "pauschale")
        if pauschale == 0:
            return None
        diff = sum(
            (b.differenz for b in self.bestellungen if b.differenz is not None), NULL
        )
        return diff / pauschale

    @property
    def anzahl_nur_ist(self) -> int:
        return self._anzahl("nur_ist")

    @property
    def ist_nur(self) -> Decimal:
        return runde(self._summe("nur_ist", "ist"))

    @property
    def anzahl_nur_pauschale(self) -> int:
        return self._anzahl("nur_pauschale")

    @property
    def pauschale_nur(self) -> Decimal:
        return runde(self._summe("nur_pauschale", "pauschale"))

    @property
    def ist_gesamt(self) -> Decimal:
        return runde(sum((b.ist for b in self.bestellungen if b.ist is not None), NULL))

    @property
    def pauschale_gesamt(self) -> Decimal:
        return runde(
            sum(
                (b.pauschale for b in self.bestellungen if b.pauschale is not None),
                NULL,
            )
        )

    @property
    def geschaetzt(self) -> bool:
        """Ohne Abrechnung ist die Pauschale nur eine Schätzung."""
        ohne_ist = all(b.ist is None for b in self.bestellungen)
        return bool(self.bestellungen) and ohne_ist


def vergleiche(
    pauschale_je_bestellung: Mapping[str, Decimal],
    ist_je_bestellung: Mapping[str, Decimal],
) -> MonatsAbgleich:
    """Stellt Pauschale und Ist je Bestellnummer gegenüber (sortiert nach Bestellnummer)."""
    _pruefe(pauschale_je_bestellung, "pauschale")
    _pruefe(ist_je_bestellung, "ist")
    nummern = sorted(set(pauschale_je_bestellung) | set(ist_je_bestellung))
    return MonatsAbgleich(
        tuple(
            Bestellabgleich(n, pauschale_je_bestellung.get(n), ist_je_bestellung.get(n))
            for n in nummern
        )
    )
