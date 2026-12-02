"""Drill-down von der Produktzeile auf die Ads-Kostensätze (T-113, T-118).

Zeigt, woraus die Ads eines Produkts bestehen: die direkt zugeordneten Kostensätze (Item-ID oder
Kampagne auf das Produkt) einzeln, die geschlüsselten Ads als Kostentöpfe mit ihrem Schlüssel.
Die Zuordnungsreihenfolge ist dieselbe wie in apps/ads/rechnung.py: erst die Item-Zuordnung, sonst
die am Kostendatum gültige Kampagnenzuordnung.
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.ads.models import AdsKostensatz, ItemZuordnung
from apps.ads.rechnung import _gueltig, _zuordnungen, ausgaben_der_periode
from apps.ads.schluessel import STANDARD, schluessel_je_topf
from apps.imports.models import Artikel, Import, Periode
from calc.ads_verteilung import Topf

from .auswertung import NULL, _zeilen


@dataclass(frozen=True)
class DirekterSatz:
    satz: AdsKostensatz
    quelle: str  # „Item-ID“ oder „Kampagne“


@dataclass(frozen=True)
class TopfAnteil:
    topf: Topf
    schluessel: str
    betrag: Decimal  # gesamter Topf, nicht der Anteil dieses Produkts


@dataclass(frozen=True)
class Drilldown:
    direkt: list[DirekterSatz]
    direkt_summe: Decimal
    toepfe: list[TopfAnteil]


def drilldown(periode: Periode, artikel: Artikel) -> Drilldown:
    kosten = AdsKostensatz.objects.filter(
        datum__range=(periode.beginn, periode.ende),
        import_lauf__status=Import.Status.UEBERNOMMEN,
    ).order_by("datum", "id")
    items = {
        (i.plattform, i.item_id): i.artikel_id for i in ItemZuordnung.objects.all()
    }
    zuordnungen = _zuordnungen()
    direkt: list[DirekterSatz] = []
    for k in kosten:
        zugeordnet = items.get((k.plattform, k.item_id)) if k.item_id else None
        if zugeordnet is not None:
            if zugeordnet == artikel.pk:
                direkt.append(DirekterSatz(k, "Item-ID"))
            continue
        z = _gueltig(zuordnungen.get((k.plattform, k.konto, k.kampagne), []), k.datum)
        if z is not None and z.artikel_id == artikel.pk:
            direkt.append(DirekterSatz(k, "Kampagne"))

    # Kostentöpfe, aus denen auf dieses Produkt verteilt werden kann: seine Gruppe und die Kanäle,
    # in denen es im Zeitraum verkauft wurde.
    kanaele = {
        z.kanal.name
        for z in _zeilen(periode).filter(artikel=artikel).select_related("kanal")
    }
    relevant = {Topf("kanal", name) for name in kanaele}
    if artikel.gruppe is not None:
        relevant.add(Topf("gruppe", artikel.gruppe.name))
    summen: dict[Topf, Decimal] = {}
    for a in ausgaben_der_periode(periode).ausgaben:
        if a.topf in relevant:
            summen[a.topf] = summen.get(a.topf, NULL) + a.betrag
    schluessel = schluessel_je_topf(periode.ende)
    toepfe = [
        TopfAnteil(t, schluessel.get(t, STANDARD).value, betrag)
        for t, betrag in sorted(summen.items(), key=lambda x: (x[0].art, x[0].name))
    ]
    return Drilldown(direkt, sum((d.satz.kosten_netto for d in direkt), NULL), toepfe)
