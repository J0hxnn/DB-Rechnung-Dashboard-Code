"""Ads eines Marktplatz-Artikels auf seine Varianten-SKUs (T-127): Klebecode zur Datenbank.

Die Rechnung steht in calc/varianten.py. Hier kommt der Nettoumsatz der SKUs im selben Kanal und
Monat aus den Datenzeilen (nur übernommene Importe, Erlöse ohne Kostenart, netto nach
apps.reports.auswertung). Die Zuordnung Marktplatz-ID → SKU-Liste liefert `sku_liste(plattform,
marktplatz_id)` (T-127, W1); eine leere Liste heißt „nicht gemappt“ und gehört in die Fehlerliste.
"""

from collections.abc import Callable, Collection
from decimal import Decimal

from apps.imports.models import Kanal, Periode
from apps.reports.auswertung import _netto, _zeilen
from calc.varianten import verteile_auf_skus

from .models import AdsKostensatz

SkuListe = Callable[[str, str], list[str]]


def nettoumsatz_je_sku(
    periode: Periode, kanal: Kanal, skus: Collection[str]
) -> dict[str, Decimal]:
    """Nettoumsatz je SKU (= Artikelnummer) im Kanal und in der Periode; SKUs ohne Umsatz fehlen."""
    umsatz: dict[str, Decimal] = {}
    zeilen = _zeilen(periode).filter(
        kanal=kanal, artikel__artikelnummer__in=list(skus), kostenart__isnull=True
    )
    for z in zeilen:
        sku = z.artikel.artikelnummer
        umsatz[sku] = umsatz.get(sku, Decimal(0)) + _netto(z)
    return umsatz


def verteile_ausgabe(
    betrag: Decimal, skus: list[str], periode: Periode, kanal: Kanal
) -> dict[str, Decimal]:
    """Verteilt `betrag` auf die Varianten-SKUs nach Nettoumsatz im Kanal und Monat."""
    return verteile_auf_skus(betrag, skus, nettoumsatz_je_sku(periode, kanal, skus))


def verteile_satz(
    satz: AdsKostensatz, periode: Periode, sku_liste: SkuListe
) -> dict[str, Decimal] | None:
    """Verteilt einen Kostensatz mit Marktplatz-ID auf seine SKUs.

    Rückgabe None, wenn die ID nicht gemappt ist (Fehlerliste) oder der Satz keine ID hat.
    """
    if not satz.item_id:
        return None
    skus = sku_liste(satz.plattform, satz.item_id)
    if not skus:
        return None
    return verteile_ausgabe(satz.kosten_netto, skus, periode, satz.import_lauf.kanal)
