"""Gültige Stammdaten am Stichtag (T-046, Gerüst)."""

from datetime import date
from decimal import Decimal

from calc.gueltigkeit import GueltigkeitsFehler, gueltiger_eintrag

from .models import Artikel, Gebuehrenregel, Kanal


class KeinGueltigerWert(LookupError):
    """Zum Stichtag ist kein Wert hinterlegt."""


def einstandspreis_am(artikel: Artikel, stichtag: date) -> Decimal:
    try:
        return gueltiger_eintrag(artikel.einstandspreise.all(), stichtag).preis
    except GueltigkeitsFehler as fehler:
        raise KeinGueltigerWert(f"Einstandspreis {artikel}: {fehler}") from fehler


def gebuehrenregel_am(kanal: Kanal, art: str, stichtag: date) -> Gebuehrenregel:
    try:
        return gueltiger_eintrag(kanal.gebuehrenregeln.filter(art=art), stichtag)
    except GueltigkeitsFehler as fehler:
        raise KeinGueltigerWert(f"Gebührenregel {kanal} {art}: {fehler}") from fehler
