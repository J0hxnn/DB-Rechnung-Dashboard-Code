"""Drill-down von der Produktzeile auf die Ads-Kostensätze (T-113, T-118).

Zeigt, woraus die Ads eines Produkts bestehen: die direkt zugeordneten Kostensätze (Item-ID oder
Kampagne auf das Produkt) einzeln, die geschlüsselten Ads als Kostentöpfe mit ihrem Schlüssel.
Die Zuordnungsreihenfolge ist dieselbe wie in apps/ads/rechnung.py: erst die Item-Zuordnung, sonst
die am Kostendatum gültige Kampagnenzuordnung.
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.ads.models import AdsKostensatz
from apps.ads.rechnung import ausgaben_der_periode, einordne_saetze
from apps.ads.schluessel import STANDARD, schluessel_je_topf
from apps.imports.models import Artikel, Periode
from calc.ads_verteilung import Topf

from .auswertung import NULL, _zeilen


@dataclass(frozen=True)
class DirekterSatz:
    satz: AdsKostensatz
    quelle: str  # „Item-ID“, „Item-ID (Variante)“ oder „Kampagne“
    betrag: Decimal  # Anteil dieses Produkts (bei Varianten ein Teil des Kostensatzes)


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
    direkt: list[DirekterSatz] = []
    for e in einordne_saetze(
        periode
    ):  # dieselbe Einordnung wie die Rechnung (eine Stelle)
        if e.art != "direkt":
            continue
        if e.verteilung:
            anteil = sum((b for a, _, b in e.verteilung if a == artikel.pk), NULL)
            if anteil:
                direkt.append(DirekterSatz(e.satz, e.quelle, anteil))
        elif e.artikel_id == artikel.pk:
            direkt.append(DirekterSatz(e.satz, e.quelle, e.satz.kosten_netto))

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
    return Drilldown(direkt, sum((d.betrag for d in direkt), NULL), toepfe)
