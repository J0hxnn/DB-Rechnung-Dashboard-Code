"""Einordnung der Ads-Kosten einer Periode (T-115, T-117), die EINE Stelle dafür.

Jeder Kostensatz mit Datum in der Periode aus einem übernommenen Import wird genau einer Art
zugeordnet, in dieser Reihenfolge:
1. **direkt**: Die Item-ID ist über die Item-Zuordnung (T-111) einem Artikel zugeordnet, oder die
   am Kostendatum gültige Kampagnenzuordnung (T-112) zeigt auf ein Produkt.
2. **geschlüsselt**: Die Kampagnenzuordnung zeigt auf einen Kanal oder eine Produktgruppe; die
   Verteilung auf die Produkte rechnet calc/ads_verteilung.py.
3. **firma**: Die Kampagne ist in dieser Periode bewusst auf Firmenebene gebucht
   (FirmenebenenBuchung).
4. **nicht_zugeordnet**: nichts davon. Das blockiert den Monatsabschluss (apps/ads/abstimmung.py).

`einordne_saetze` liefert diese Einordnung. Daraus bauen beide Verbraucher ihre Sicht, damit die
Regel nirgends doppelt steht: die Abstimmung am Abschluss (`abstimmung.buchungen_der_periode`) und
die Eingabe für den Rechenkern (`ausgaben_der_periode`; dort bleiben „firma“ und „nicht
zugeordnet“ auf der Firmenebene, damit keine Ads aus DB2 verschwinden).

Produkte und Töpfe werden im Rechenkern über Texte angesprochen: Produkt = Primärschlüssel als
Text, Kanal und Produktgruppe = Name.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from apps.imports.models import Artikel, Import, Periode
from calc.ads_verteilung import Ausgabe, Topf

from .models import (
    AdsKostensatz,
    FirmenebenenBuchung,
    ItemZuordnung,
    Kampagnenzuordnung,
)


@dataclass(frozen=True)
class Einordnung:
    satz: AdsKostensatz
    art: str  # direkt | geschluesselt | firma | nicht_zugeordnet
    ziel: str  # Anzeigetext: Artikelnummer, Name des Topfs, "Firmenebene" oder "plattform/kampagne"
    artikel_id: int | None = None  # nur bei direkt
    topf: Topf | None = None  # nur bei geschluesselt


@dataclass(frozen=True)
class PlattformInfo:
    """Von der Plattform gemeldete Werte eines Artikels (nur Information, nie verrechnet)."""

    umsatz: Decimal | None = None  # Summe „Umsatz“/„Ad GMV“ der direkten Kostensätze
    roas: Decimal | None = None  # ROAS laut Plattform, gewichtet nach Kosten


@dataclass(frozen=True)
class AdsDaten:
    ausgaben: list[Ausgabe]
    conversion: dict[
        str, Decimal
    ]  # Conversion-Wert je Artikel (nur direkt, nur wo geliefert)
    vorhanden: bool  # gibt es in der Periode überhaupt Ads-Kosten?
    plattform: dict[str, PlattformInfo] = field(
        default_factory=dict
    )  # je Artikel, nur Info


def _zuordnungen() -> dict[tuple[str, str, str], list[Kampagnenzuordnung]]:
    je_kampagne: dict[tuple[str, str, str], list[Kampagnenzuordnung]] = defaultdict(
        list
    )
    alle = Kampagnenzuordnung.objects.select_related(
        "kanal", "artikelgruppe", "artikel"
    )
    for z in alle.order_by("gueltig_ab"):
        je_kampagne[(z.plattform, z.konto, z.kampagne)].append(z)
    return je_kampagne


def _gueltig(liste: list[Kampagnenzuordnung], datum: date) -> Kampagnenzuordnung | None:
    treffer = None
    for z in liste:  # aufsteigend nach gueltig_ab
        if z.gueltig_ab <= datum:
            treffer = z
    return treffer


def einordne_saetze(periode: Periode) -> list[Einordnung]:
    """Ordnet jeden Kostensatz der Periode einer Art zu (Reihenfolge nach Kostendatum)."""
    saetze = AdsKostensatz.objects.filter(
        datum__gte=periode.beginn,
        datum__lte=periode.ende,
        import_lauf__status=Import.Status.UEBERNOMMEN,
    ).order_by("datum", "id")
    items = {
        (i.plattform, i.item_id): i.artikel
        for i in ItemZuordnung.objects.select_related("artikel")
    }
    firma = {
        (f.plattform, f.konto, f.kampagne)
        for f in FirmenebenenBuchung.objects.filter(periode=periode)
    }
    zuordnungen = _zuordnungen()
    ergebnis: list[Einordnung] = []
    for s in saetze:
        artikel = items.get((s.plattform, s.item_id)) if s.item_id else None
        if artikel is not None:
            ergebnis.append(Einordnung(s, "direkt", artikel.artikelnummer, artikel.pk))
            continue
        z = _gueltig(zuordnungen.get((s.plattform, s.konto, s.kampagne), []), s.datum)
        if z is not None:
            topf = z.topf
            if isinstance(topf, Artikel):
                ergebnis.append(Einordnung(s, "direkt", topf.artikelnummer, topf.pk))
            else:
                art = "kanal" if z.kanal is not None else "gruppe"
                ergebnis.append(
                    Einordnung(s, "geschluesselt", str(topf), topf=Topf(art, topf.name))
                )
        elif (s.plattform, s.konto, s.kampagne) in firma:
            ergebnis.append(Einordnung(s, "firma", "Firmenebene"))
        else:
            ergebnis.append(
                Einordnung(s, "nicht_zugeordnet", f"{s.plattform}/{s.kampagne}")
            )
    return ergebnis


def ausgaben_der_periode(periode: Periode) -> AdsDaten:
    """Eingabe für calc/ads_verteilung.py aus der Einordnung der Periode."""
    einordnungen = einordne_saetze(periode)
    ausgaben: list[Ausgabe] = []
    conversion: dict[str, Decimal] = {}
    umsatz: dict[str, Decimal] = {}
    roas_summe: dict[str, Decimal] = {}  # Σ ROAS × Kosten
    roas_kosten: dict[str, Decimal] = {}  # Σ Kosten der Sätze mit ROAS
    for e in einordnungen:
        k = e.satz
        klicks = Decimal(k.klicks)
        if e.art == "direkt":
            artikel = str(e.artikel_id)
            ausgaben.append(Ausgabe(k.kosten_netto, klicks, artikel=artikel))
            if k.conversion_wert is not None and k.item_id:
                conversion[artikel] = (
                    conversion.get(artikel, Decimal(0)) + k.conversion_wert
                )
            if k.plattform_umsatz is not None:
                umsatz[artikel] = umsatz.get(artikel, Decimal(0)) + k.plattform_umsatz
            if k.plattform_roas is not None and k.kosten_netto > 0:
                roas_summe[artikel] = (
                    roas_summe.get(artikel, Decimal(0))
                    + k.plattform_roas * k.kosten_netto
                )
                roas_kosten[artikel] = (
                    roas_kosten.get(artikel, Decimal(0)) + k.kosten_netto
                )
        elif e.art == "geschluesselt":
            ausgaben.append(Ausgabe(k.kosten_netto, klicks, topf=e.topf))
        else:  # firma und nicht_zugeordnet: auf der Firmenebene, damit nichts verschwindet
            ausgaben.append(Ausgabe(k.kosten_netto, klicks))
    plattform = {
        a: PlattformInfo(
            umsatz.get(a),
            roas_summe[a] / roas_kosten[a] if a in roas_summe else None,
        )
        for a in set(umsatz) | set(roas_summe)
    }
    return AdsDaten(ausgaben, conversion, bool(einordnungen), plattform)
