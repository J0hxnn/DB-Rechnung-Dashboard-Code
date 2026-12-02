"""Gültiger Verteilschlüssel je Kostentopf und Datum (T-113)."""

from datetime import date

from apps.imports.models import Artikelgruppe, Kanal
from calc.ads_verteilung import Schluessel, Topf

from .models import Verteilschluessel

STANDARD = Schluessel.NETTOUMSATZ
_ZUORDNUNG = {
    Verteilschluessel.Art.NETTOUMSATZ: Schluessel.NETTOUMSATZ,
    Verteilschluessel.Art.STUECKZAHL: Schluessel.STUECKZAHL,
    Verteilschluessel.Art.KLICKS: Schluessel.KLICKS,
    Verteilschluessel.Art.DB1: Schluessel.DB1,
}


def _calc(eintrag: Verteilschluessel) -> Schluessel:
    return _ZUORDNUNG[Verteilschluessel.Art(eintrag.schluessel)]


def schluessel_fuer(topf: Kanal | Artikelgruppe, datum: date) -> Schluessel:
    """Gültiger Schlüssel des Topfs am Datum, ohne Eintrag der Standard Nettoumsatz."""
    filter = {"kanal": topf} if isinstance(topf, Kanal) else {"artikelgruppe": topf}
    eintrag = (
        Verteilschluessel.objects.filter(gueltig_ab__lte=datum, **filter)
        .order_by("-gueltig_ab")
        .first()
    )
    return _calc(eintrag) if eintrag else STANDARD


def schluessel_je_topf(datum: date) -> dict[Topf, Schluessel]:
    """Alle am Datum gültigen Schlüssel für den Rechenkern (nur Töpfe mit Eintrag)."""
    ergebnis: dict[Topf, Schluessel] = {}
    for e in (
        Verteilschluessel.objects.filter(gueltig_ab__lte=datum)
        .select_related("kanal", "artikelgruppe")
        .order_by("gueltig_ab")
    ):
        art = "kanal" if e.kanal is not None else "gruppe"
        ergebnis[Topf(art, e.topf.name)] = _calc(
            e
        )  # später gültige überschreiben frühere
    return ergebnis
