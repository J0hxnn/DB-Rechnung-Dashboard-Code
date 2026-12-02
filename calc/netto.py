"""Nettoerlös als Basis erzwingen (T-053).

Jeder Umsatz trägt ein Pflicht-Kennzeichen netto/brutto. Brutto wird mit dem
hinterlegten Steuersatz auf netto umgerechnet, ohne Steuersatz abgelehnt.
Der DB I rechnet ausschließlich auf dem Nettoerlös.

Rundung: Ein Bruttobetrag wird je Umsatzzeile auf Cent gerundet (`runde`).
Ob der Zeitpunkt der Excel entspricht, klärt T-051.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from calc.rundung import runde
from calc.rundungsregeln import regel


class UmsatzFehler(ValueError):
    """Umsatz ist unvollständig oder ungültig und wird abgelehnt."""


class Basis(Enum):
    NETTO = "netto"
    BRUTTO = "brutto"


@dataclass(frozen=True)
class Umsatz:
    """Ein Umsatzbetrag. `steuersatz` als Anteil, z. B. Decimal("0.19")."""

    betrag: Decimal
    basis: Basis
    steuersatz: Decimal | None = None


def _decimal(wert, name: str) -> Decimal:
    if isinstance(wert, bool) or not isinstance(wert, Decimal):
        raise UmsatzFehler(f"{name} muss Decimal sein, nicht {type(wert).__name__}")
    return wert


def nettoerloes(umsatz: Umsatz) -> Decimal:
    """Liefert den Umsatz als Nettobetrag oder wirft UmsatzFehler."""
    betrag = _decimal(umsatz.betrag, "Betrag")
    if not isinstance(umsatz.basis, Basis):
        raise UmsatzFehler("Kennzeichen netto/brutto fehlt oder ist ungültig")
    if umsatz.basis is Basis.NETTO:
        return betrag
    if umsatz.steuersatz is None:
        raise UmsatzFehler("Bruttoumsatz ohne hinterlegten Steuersatz")
    satz = _decimal(umsatz.steuersatz, "Steuersatz")
    if not Decimal(0) <= satz < Decimal(1):
        raise UmsatzFehler(f"Steuersatz {satz} außerhalb von 0 bis unter 1")
    return runde(betrag / (1 + satz), regel("netto_aus_brutto").stellen)


def db_i(umsatz: Umsatz, variable_kosten: Decimal) -> Decimal:
    """DB I = Nettoerlös − variable Kosten."""
    kosten = _decimal(variable_kosten, "Variable Kosten")
    return nettoerloes(umsatz) - kosten
