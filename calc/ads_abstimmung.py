"""Abstimmung der Ads-Verteilung (T-115). Rein, nur Decimal, ohne Django.

Je Periode gilt:
1. Σ direkt + Σ geschlüsselt + Σ Firmenebene (bewusst gebucht) + Σ nicht zugeordnet = Σ Ads-Kosten,
   Differenz 0,00 € (centgenau, keine Rundung).
2. Jeder Kostensatz wird genau einmal verteilt: Die Buchungen eines Satzes ergeben zusammen genau
   seinen Betrag (nicht doppelt, nicht zu wenig, keine Buchung auf einen unbekannten Satz).
   Dafür dient `calc.abstimmung.pruefe_keine_doppelbelastung`.
3. Der Monatsabschluss ist nur möglich, wenn nichts „nicht zugeordnet“ ist. Ads, die bewusst auf
   Firmenebene gebucht sind, zählen als zugeordnet.

Arten einer Buchung: direkt (Produkt-ID bzw. Kampagne gehört zu einem Produkt), geschluesselt
(Kostentopf Kanal/Produktgruppe, verteilt nach Schlüssel, T-113/T-114), firma (bewusst auf
Firmenebene), nicht_zugeordnet (weder noch).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from calc.abstimmung import Belastung, pruefe_keine_doppelbelastung

NULL = Decimal(0)
ARTEN = ("direkt", "geschluesselt", "firma", "nicht_zugeordnet")


@dataclass(frozen=True)
class AdsBuchung:
    """Ein Teil eines Kostensatzes und wohin er verbucht wurde."""

    satz_id: str
    art: str
    ziel: str
    betrag: Decimal

    def __post_init__(self) -> None:
        if self.art not in ARTEN:
            raise ValueError(f"Art {self.art!r} unbekannt, erlaubt: {', '.join(ARTEN)}")
        if isinstance(self.betrag, bool) or not isinstance(self.betrag, Decimal):
            raise TypeError(
                f"betrag: Decimal erwartet, nicht {type(self.betrag).__name__}"
            )


@dataclass(frozen=True)
class AdsAbstimmung:
    summe_ads: Decimal
    summe_direkt: Decimal
    summe_geschluesselt: Decimal
    summe_firma: Decimal
    summe_nicht_zugeordnet: Decimal
    differenz: Decimal
    doppelt: list[str] = field(default_factory=list)
    nicht_verteilt: list[str] = field(default_factory=list)
    unbekannt: list[str] = field(default_factory=list)
    meldungen: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Summen stimmen und jeder Satz ist genau einmal verteilt."""
        return not self.meldungen

    @property
    def abschlussfaehig(self) -> bool:
        """Monatsabschluss erlaubt: abgestimmt und nichts nicht zugeordnet."""
        return self.ok and self.summe_nicht_zugeordnet == NULL


def stimme_ab(
    saetze: Mapping[str, Decimal], buchungen: Iterable[AdsBuchung]
) -> AdsAbstimmung:
    """Stimmt die Buchungen gegen die Kostensätze (id -> Betrag netto) ab."""
    buchungen = list(buchungen)
    summen = dict.fromkeys(ARTEN, NULL)
    for b in buchungen:
        summen[b.art] += b.betrag
    summe_ads = sum(saetze.values(), NULL)
    verbucht = sum(summen.values(), NULL)
    differenz = verbucht - summe_ads  # positiv = zu viel verbucht, negativ = Ads fehlen

    meldungen: list[str] = []
    if differenz != 0:
        meldungen.append(
            f"Verbucht {verbucht} statt Ads-Kosten {summe_ads} (Differenz {differenz})."
        )
    regel2 = pruefe_keine_doppelbelastung(
        saetze, [Belastung(b.satz_id, f"{b.art}:{b.ziel}", b.betrag) for b in buchungen]
    )
    if not regel2.ok:
        meldungen.append(regel2.meldung)
    if summen["nicht_zugeordnet"] != 0:
        meldungen.append(
            f"{summen['nicht_zugeordnet']} Ads sind nicht zugeordnet (zuordnen oder bewusst auf "
            "Firmenebene buchen)."
        )
    return AdsAbstimmung(
        summe_ads=summe_ads,
        summe_direkt=summen["direkt"],
        summe_geschluesselt=summen["geschluesselt"],
        summe_firma=summen["firma"],
        summe_nicht_zugeordnet=summen["nicht_zugeordnet"],
        differenz=differenz,
        doppelt=regel2.doppelt,
        nicht_verteilt=regel2.nicht_belastet,
        unbekannt=regel2.unbekannt,
        meldungen=meldungen,
    )
