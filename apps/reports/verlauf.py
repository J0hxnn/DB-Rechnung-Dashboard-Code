"""Datenaufbereitung für die Diagramme (T-076): Verlauf über 12 Monate und DB je Kanal."""

from dataclasses import dataclass
from decimal import Decimal

from apps.imports.models import Periode
from calc.formeln import NV
from calc.rundung import runde

from .auswertung import db_je_kanal
from .kennzahlen import vorperiode, werte_der_periode

# Kernkennzahlen im Verlauf (Schlüssel aus KENNZAHLEN); die erste ist die hervorgehobene Reihe.
VERLAUF_KENNZAHLEN = ("betriebsergebnis", "db", "umsatz")
NAMEN = {
    "betriebsergebnis": "Betriebsergebnis",
    "db": "Deckungsbeitrag",
    "umsatz": "Nettoumsatz",
}


@dataclass(frozen=True)
class Reihe:
    name: str
    werte: list[Decimal | None]  # None = Lücke (keine Daten oder nicht verfügbar)


def _rund(wert) -> Decimal | None:
    return runde(wert, 2) if isinstance(wert, Decimal) else None


def monatsverlauf(periode: Periode, monate: int = 12) -> tuple[list[str], list[Reihe]]:
    """Die `monate` Monate bis einschließlich `periode`, älteste zuerst; ohne Daten: Lücke."""
    perioden = [vorperiode(periode, n) for n in range(monate - 1, 0, -1)] + [periode]
    index = periode.jahr * 12 + periode.monat - 1
    labels = []
    for n in range(monate - 1, -1, -1):
        i = index - n
        labels.append(f"{i // 12}-{i % 12 + 1:02d}")
    werte = [werte_der_periode(p) if p is not None else None for p in perioden]
    reihen = [
        Reihe(
            NAMEN[k],
            [
                (_rund(w[k]) if w is not None and w[k] is not NV else None)
                for w in werte
            ],
        )
        for k in VERLAUF_KENNZAHLEN
    ]
    return labels, reihen


def db_kanaele(periode: Periode) -> tuple[list[str], list[Decimal | None]]:
    zeilen = db_je_kanal(periode)
    return [z.name for z in zeilen], [z.db for z in zeilen]
