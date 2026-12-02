"""Rundungszeitpunkt je Größe (T-051, Gerüst).

Jede gerundete Größe steht hier mit Zeitpunkt (je Zeile oder auf die Summe),
Nachkommastellen und Begründung. Die Plattform rundet über `runde` und
`summe_gerundet` nur an den hier eingetragenen Stellen.

Status: Die Einträge sind **vorläufig** (`bestaetigt=False`), solange der
Abgleich mit der Excel (T-002, T-058) fehlt. `unbestaetigte()` listet sie.

Zu Abweichungen: Excel rechnet intern mit Gleitkomma, die Plattform mit
Decimal. Dadurch kann ein Wert um 1 Cent abweichen. Solche Fälle werden im
Abgleich (T-057/T-058) einzeln geklärt und beim betroffenen Eintrag unter
`hinweis` dokumentiert. `abweichung_je_zeile_gegen_summe` macht den
Unterschied zwischen beiden Rundungszeitpunkten messbar.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from calc.rundung import runde


class Zeitpunkt(Enum):
    JE_ZEILE = "je_zeile"
    AUF_SUMME = "auf_summe"


@dataclass(frozen=True)
class Rundungsregel:
    groesse: str
    zeitpunkt: Zeitpunkt
    stellen: int
    hinweis: str
    bestaetigt: bool = False


_REGELN = (
    Rundungsregel(
        "netto_aus_brutto",
        Zeitpunkt.JE_ZEILE,
        2,
        "Bruttobetrag je Umsatzzeile durch (1 + Steuersatz), auf Cent (T-053).",
    ),
    Rundungsregel(
        "einstandskosten",
        Zeitpunkt.JE_ZEILE,
        2,
        "Einstandspreis mal Menge je Zeile; Preis hat 4 Nachkommastellen, Ergebnis Cent.",
    ),
    Rundungsregel(
        "gebuehr_provision",
        Zeitpunkt.JE_ZEILE,
        2,
        "Provision je Bestellung aus Satz mal Erlös plus Pauschale (T-054).",
    ),
    Rundungsregel(
        "gebuehr_zahlung",
        Zeitpunkt.JE_ZEILE,
        2,
        "Zahlungsgebühr je Bestellung aus Satz mal Erlös plus Pauschale (T-054).",
    ),
)

REGELN: dict[str, Rundungsregel] = {r.groesse: r for r in _REGELN}


def regel(groesse: str) -> Rundungsregel:
    try:
        return REGELN[groesse]
    except KeyError:
        raise KeyError(f"Keine Rundungsregel für Größe {groesse!r}") from None


def unbestaetigte() -> list[str]:
    """Größen, deren Rundungszeitpunkt noch nicht gegen die Excel bestätigt ist."""
    return sorted(name for name, r in REGELN.items() if not r.bestaetigt)


def summe_gerundet(
    werte: Iterable[Decimal], zeitpunkt: Zeitpunkt, stellen: int
) -> Decimal:
    """Summe, gerundet je Zeile oder erst auf die Summe."""
    if zeitpunkt is Zeitpunkt.JE_ZEILE:
        return sum((runde(w, stellen) for w in werte), runde(Decimal(0), stellen))
    return runde(sum(werte, Decimal(0)), stellen)


def abweichung_je_zeile_gegen_summe(werte: Iterable[Decimal], stellen: int) -> Decimal:
    """Wie viel die Rundung je Zeile von der Rundung auf die Summe abweicht."""
    liste = list(werte)
    return summe_gerundet(liste, Zeitpunkt.JE_ZEILE, stellen) - summe_gerundet(
        liste, Zeitpunkt.AUF_SUMME, stellen
    )
