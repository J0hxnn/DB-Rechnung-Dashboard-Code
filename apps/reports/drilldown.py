"""Drill-down (T-071): von einer Summe der Auswertung zu den beteiligten Positionen.

Gleiche Regeln wie `auswertung.py` (derselbe Code für Auswahl und Netto), damit die Summe der
Positionen exakt der angeklickten Summe entspricht: Erlös = Datenzeile ohne Kostenart,
variable Kosten = Kostenart mit variabler Stufe (auswertung.ist_variabel). Fixkosten zählen nicht zum DB und
tauchen deshalb hier nicht auf.
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.imports.models import Datenzeile, Periode
from apps.imports.stufen import pruefe_periode
from calc.formeln import db
from calc.rundung import runde

from .auswertung import NULL, _netto, _zeilen, ist_variabel

SPALTEN = ("db", "erloese", "kosten")
SPALTENNAMEN = {
    "db": "Deckungsbeitrag",
    "erloese": "Nettoerlös",
    "kosten": "Variable Kosten",
}


@dataclass(frozen=True)
class Position:
    zeile: Datenzeile
    art: str  # "erloese" oder "kosten"
    netto: Decimal


def positionen(
    periode: Periode,
    *,
    kanal_id: int | None = None,
    artikel_id: int | None = None,
    spalte: str = "db",
) -> list[Position]:
    """Beteiligte Positionen der Summe `spalte` (db, erloese, kosten) für Kanal oder Artikel."""
    if spalte not in SPALTEN:
        raise ValueError(f"Unbekannte Spalte: {spalte}")
    pruefe_periode(periode)
    zeilen = _zeilen(periode)
    if kanal_id is not None:
        zeilen = zeilen.filter(kanal_id=kanal_id)
    if artikel_id is not None:
        zeilen = zeilen.filter(artikel_id=artikel_id)
    ergebnis = []
    for z in zeilen:
        if z.kostenart is None:
            art = "erloese"
        elif ist_variabel(z.kostenart):
            art = "kosten"
        else:
            continue
        if spalte != "db" and art != spalte:
            continue
        ergebnis.append(Position(z, art, _netto(z)))
    return ergebnis


def summen(pos: list[Position]) -> tuple[Decimal, Decimal, Decimal]:
    """(Erlöse, variable Kosten, DB), gerundet wie die Ranglisten."""
    erloese = sum((p.netto for p in pos if p.art == "erloese"), NULL)
    kosten = sum((p.netto for p in pos if p.art == "kosten"), NULL)
    return runde(erloese), runde(kosten), runde(db(erloese, kosten))
