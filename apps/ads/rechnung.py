"""Ads-Kosten einer Periode als Eingabe für den Rechenkern (T-117).

Setzt die Datenbankzeilen (AdsKostensatz) in `calc.ads_verteilung.Ausgabe` um:
1. Item-ID über die Item-Zuordnung (T-111) auf einen Artikel: direkt.
2. Sonst die am Kostendatum gültige Kampagnenzuordnung (T-112): Kanal, Produktgruppe (zu
   verteilen) oder Produkt (direkt).
3. Sonst keine Zuordnung: Firmenebene.
Es zählen nur Kosten mit Datum in der Periode aus übernommenen Importen (Periodisierung nach
Kostendatum, T-116). Produkte und Töpfe werden im Rechenkern über Texte angesprochen: Produkt
= Primärschlüssel als Text, Kanal und Produktgruppe = Name.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from apps.imports.models import Import, Periode
from calc.ads_verteilung import Ausgabe, Topf

from .models import AdsKostensatz, ItemZuordnung, Kampagnenzuordnung


@dataclass(frozen=True)
class AdsDaten:
    ausgaben: list[Ausgabe]
    conversion: dict[
        str, Decimal
    ]  # Conversion-Wert je Artikel (nur direkt, nur wo geliefert)
    vorhanden: bool  # gibt es in der Periode überhaupt Ads-Kosten?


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


def _topf(z: Kampagnenzuordnung) -> Topf:
    if z.kanal is not None:
        return Topf("kanal", z.kanal.name)
    if z.artikelgruppe is not None:
        return Topf("gruppe", z.artikelgruppe.name)
    assert z.artikel is not None  # durch die CheckConstraint gesichert
    return Topf("artikel", str(z.artikel.pk))


def ausgaben_der_periode(periode: Periode) -> AdsDaten:
    kosten = list(
        AdsKostensatz.objects.filter(
            datum__range=(periode.beginn, periode.ende),
            import_lauf__status=Import.Status.UEBERNOMMEN,
        ).order_by("datum", "id")
    )
    items = {
        (i.plattform, i.item_id): i.artikel_id for i in ItemZuordnung.objects.all()
    }
    zuordnungen = _zuordnungen()
    ausgaben: list[Ausgabe] = []
    conversion: dict[str, Decimal] = {}
    for k in kosten:
        artikel_id = items.get((k.plattform, k.item_id)) if k.item_id else None
        klicks = Decimal(k.klicks)
        if artikel_id is not None:
            artikel = str(artikel_id)
            ausgaben.append(Ausgabe(k.kosten_netto, klicks, artikel=artikel))
            if k.conversion_wert is not None:
                conversion[artikel] = (
                    conversion.get(artikel, Decimal(0)) + k.conversion_wert
                )
            continue
        z = _gueltig(zuordnungen.get((k.plattform, k.konto, k.kampagne), []), k.datum)
        ausgaben.append(
            Ausgabe(k.kosten_netto, klicks, topf=_topf(z) if z is not None else None)
        )
    return AdsDaten(ausgaben, conversion, bool(kosten))
