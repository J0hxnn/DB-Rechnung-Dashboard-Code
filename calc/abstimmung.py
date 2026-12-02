"""Abstimmregeln als automatische Prüfung (T-057).

Drei Regeln, die vor jedem Ausweis einer Periode gelten:
1. Die Summe aller zugeordneten Fixkosten ist der Fixkostenblock der Periode
   (Differenz 0,00 €).
2. Kein Betrag wird doppelt belastet: Jeder Posten ist über alle seine
   Belastungen genau einmal in voller Höhe verteilt.
3. Einstufige und mehrstufige Sicht ergeben dasselbe Betriebsergebnis.
   Einstufig rechnet mit der Gesamtkostensumme der Quelle, mehrstufig mit den
   je Stufe zugeordneten Kosten. Nicht zugeordnete oder doppelt zugeordnete
   Kosten zeigen sich als Differenz.

Alles mit Decimal, ohne Rundung: Abstimmung heißt centgenau gleich.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from calc.formeln import db

NULL = Decimal(0)


@dataclass(frozen=True)
class Belastung:
    """Ein Anteil eines Postens, der einem Ziel (Stufe, Kanal, Firma …) belastet wird."""

    posten_id: str
    ziel: str
    betrag: Decimal


@dataclass(frozen=True)
class FixkostenErgebnis:
    ok: bool
    differenz: Decimal
    meldung: str


@dataclass(frozen=True)
class DoppelbelastungErgebnis:
    ok: bool
    doppelt: list[str]
    nicht_belastet: list[str]
    unbekannt: list[str]
    meldung: str


@dataclass(frozen=True)
class StufenSichtErgebnis:
    ok: bool
    einstufig: Decimal
    mehrstufig: Decimal
    differenz: Decimal
    meldung: str


@dataclass(frozen=True)
class Abstimmung:
    pruefungen: tuple[
        FixkostenErgebnis | DoppelbelastungErgebnis | StufenSichtErgebnis, ...
    ]
    fehler: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.fehler


def pruefe_fixkostenblock(
    zugeordnet: Iterable[Decimal], block: Decimal
) -> FixkostenErgebnis:
    """Regel 1: Summe der zugeordneten Fixkosten = Fixkostenblock."""
    differenz = block - sum(zugeordnet, NULL)
    if differenz == 0:
        return FixkostenErgebnis(
            True, differenz, "Fixkosten stimmen mit dem Block überein."
        )
    return FixkostenErgebnis(
        False,
        differenz,
        f"Fixkosten weichen vom Fixkostenblock ab: Differenz {differenz} "
        "(positiv = nicht zugeordnet, negativ = zu viel zugeordnet).",
    )


def pruefe_keine_doppelbelastung(
    posten: Mapping[str, Decimal], belastungen: Iterable[Belastung]
) -> DoppelbelastungErgebnis:
    """Regel 2: Jeder Posten ist über seine Belastungen genau einmal voll verteilt."""
    summen: dict[str, Decimal] = {}
    for b in belastungen:
        summen[b.posten_id] = summen.get(b.posten_id, NULL) + b.betrag
    unbekannt = sorted(set(summen) - set(posten))
    doppelt = sorted(i for i, betrag in posten.items() if summen.get(i, NULL) > betrag)
    nicht_belastet = sorted(
        i for i, betrag in posten.items() if summen.get(i, NULL) < betrag
    )
    teile = []
    if doppelt:
        teile.append("doppelt belastet: " + ", ".join(doppelt))
    if nicht_belastet:
        teile.append("nicht voll belastet: " + ", ".join(nicht_belastet))
    if unbekannt:
        teile.append("unbekannte Posten: " + ", ".join(unbekannt))
    ok = not teile
    meldung = (
        "Kein Betrag doppelt belastet."
        if ok
        else "Belastung fehlerhaft, " + "; ".join(teile) + "."
    )
    return DoppelbelastungErgebnis(ok, doppelt, nicht_belastet, unbekannt, meldung)


def pruefe_einstufig_mehrstufig(
    erloese: Decimal, gesamtkosten: Decimal, kosten_je_stufe: Sequence[Decimal]
) -> StufenSichtErgebnis:
    """Regel 3: Betriebsergebnis einstufig = Betriebsergebnis über alle Stufen."""
    einstufig = db(erloese, gesamtkosten)
    mehrstufig = erloese
    for kosten in kosten_je_stufe:
        mehrstufig = db(mehrstufig, kosten)
    differenz = mehrstufig - einstufig  # positiv = Kosten nicht einer Stufe zugeordnet
    if differenz == 0:
        return StufenSichtErgebnis(
            True, einstufig, mehrstufig, differenz, "Beide Sichten stimmen überein."
        )
    return StufenSichtErgebnis(
        False,
        einstufig,
        mehrstufig,
        differenz,
        f"Betriebsergebnis einstufig {einstufig} und mehrstufig {mehrstufig} weichen ab "
        f"(Differenz {differenz}; positiv = nicht zugeordnet, negativ = doppelt zugeordnet).",
    )


def abstimmen(
    *,
    fixkosten_zugeordnet: Iterable[Decimal],
    fixkostenblock: Decimal,
    posten: Mapping[str, Decimal],
    belastungen: Iterable[Belastung],
    erloese: Decimal,
    gesamtkosten: Decimal,
    kosten_je_stufe: Sequence[Decimal],
) -> Abstimmung:
    """Führt alle drei Regeln aus und sammelt die Fehlermeldungen."""
    pruefungen = (
        pruefe_fixkostenblock(fixkosten_zugeordnet, fixkostenblock),
        pruefe_keine_doppelbelastung(posten, belastungen),
        pruefe_einstufig_mehrstufig(erloese, gesamtkosten, kosten_je_stufe),
    )
    return Abstimmung(pruefungen, [p.meldung for p in pruefungen if not p.ok])
