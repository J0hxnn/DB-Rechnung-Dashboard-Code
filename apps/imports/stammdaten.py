"""Gültige Stammdaten am Stichtag (T-046, Gerüst)."""

from datetime import date
from decimal import Decimal

from calc.gueltigkeit import GueltigkeitsFehler, gueltiger_eintrag

from .models import Artikel, Gebuehrenregel, Kanal, StilEinstandspreis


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


STIL_NUMMER_LAENGE = (
    11  # „000027_0296“ aus „000027_0296_C5043“ (wie LEFT(Artikelnummer, 11) der Excel)
)
ARTIKEL_VERSAND = "1000"


def ek_stueck_am(artikelnummer: str, stichtag: date) -> Decimal | None:
    """EK je Stück zum Stichtag (T-132), wie die Excel: Artikel 1000 (Versand) hat 0.

    Zuerst der Preis des Artikels selbst (`Einstandspreis`), sonst der Preis seiner Stil-Nummer
    (erste 11 Zeichen, `StilEinstandspreis`). Ohne Eintrag None (die Excel rechnet dann mit 0).
    """
    if artikelnummer == ARTIKEL_VERSAND:
        return Decimal(0)
    artikel = Artikel.objects.filter(artikelnummer=artikelnummer).first()
    if artikel is not None and artikel.einstandspreise.exists():
        try:
            return einstandspreis_am(artikel, stichtag)
        except KeinGueltigerWert:
            pass
    nummer = artikelnummer[:STIL_NUMMER_LAENGE]
    try:
        return gueltiger_eintrag(
            StilEinstandspreis.objects.filter(nummer=nummer), stichtag
        ).preis
    except GueltigkeitsFehler:
        return None
