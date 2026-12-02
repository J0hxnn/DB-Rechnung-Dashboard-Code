"""Item-/Produkt-ID → SKU (T-111, T-127): Zuordnung lesen, setzen und offene IDs finden.

`sku_liste(plattform, marktplatz_id)` ist die EINE Stelle, die zu einer Marktplatz-ID ihre SKUs
liefert: Otto liefert je Artikelnummer mehrere SKUs (Modell ItemSkus aus dem Otto-Import), About
You je Product-ID eine SKU (ItemZuordnung, T-111). Ein Eintrag in ItemSkus hat Vorrang. Eine leere
Liste heißt „nicht gemappt“ und steht in der Fehlerliste (`nicht_zugeordnet`).
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db.models import Count, Max, Min, Sum

from apps.imports.models import Artikel

from . import models
from .models import AdsKostensatz, ItemZuordnung


class ZuordnungFehler(ValueError):
    """Zuordnung nicht möglich (Meldung auf Deutsch)."""


@dataclass(frozen=True)
class OffenesItem:
    plattform: str
    item_id: str
    saetze: int
    kosten: Decimal


def _skus_aus_wert(wert: Any) -> list[str]:
    """SKUs aus einem Text (kommagetrennt, wie Otto sie liefert) oder einer Liste."""
    teile = wert.split(",") if isinstance(wert, str) else list(wert or [])
    return sorted({str(t).strip() for t in teile if str(t).strip()})


def _itemskus() -> dict[tuple[str, str], list[str]]:
    """{(Plattform, Marktplatz-ID): SKUs} aus ItemSkus, falls das Modell (Otto-Import) existiert."""
    modell = getattr(models, "ItemSkus", None)
    if modell is None:
        return {}
    ergebnis: dict[tuple[str, str], list[str]] = {}
    for eintrag in modell.objects.all():
        skus = _skus_aus_wert(getattr(eintrag, "skus", ""))
        if skus:
            ergebnis[(eintrag.plattform, eintrag.marktplatz_id)] = skus
    return ergebnis


def sku_liste(plattform: str, marktplatz_id: str) -> list[str]:
    """SKUs zu einer Marktplatz-ID (sortiert, ohne Duplikate); [] = nicht gemappt."""
    plattform, marktplatz_id = plattform.strip(), marktplatz_id.strip()
    modell = getattr(models, "ItemSkus", None)
    if modell is not None:
        eintrag = modell.objects.filter(
            plattform=plattform, marktplatz_id=marktplatz_id
        ).first()
        skus = _skus_aus_wert(getattr(eintrag, "skus", "")) if eintrag else []
        if skus:
            return skus
    artikel = artikel_fuer(plattform, marktplatz_id)
    return [artikel.artikelnummer] if artikel else []


def sku_zuordnung() -> dict[tuple[str, str], list[str]]:
    """{(Plattform, Marktplatz-ID): SKUs} für alle IDs auf einmal (wie `sku_liste`, ohne Abfrage je ID).

    ItemSkus hat Vorrang vor ItemZuordnung (je ID genau eine SKU)."""
    ergebnis = {schluessel: [sku] for schluessel, sku in zuordnungen_dict().items()}
    ergebnis.update(_itemskus())
    return ergebnis


def zuordnungen_dict() -> dict[tuple[str, str], str]:
    """{(Plattform, Item-ID): SKU} aller Zuordnungen (ItemZuordnung, je ID genau eine SKU)."""
    return {
        (z.plattform, z.item_id): z.artikel.artikelnummer
        for z in ItemZuordnung.objects.select_related("artikel")
    }


def artikel_fuer(plattform: str, item_id: str) -> Artikel | None:
    z = (
        ItemZuordnung.objects.select_related("artikel")
        .filter(plattform=plattform, item_id=item_id)
        .first()
    )
    return z.artikel if z else None


def setze_zuordnung(plattform: str, item_id: str, sku: str) -> ItemZuordnung:
    """Ordnet die Item-ID der SKU zu (legt an oder ändert). SKU muss in der Warenwirtschaft existieren."""
    plattform, item_id, sku = plattform.strip(), item_id.strip(), sku.strip()
    if not plattform or not item_id:
        raise ZuordnungFehler("Plattform und Item-ID dürfen nicht leer sein.")
    if not sku:
        raise ZuordnungFehler(f"Für {plattform} {item_id} fehlt die SKU.")
    artikel = Artikel.objects.filter(artikelnummer=sku).first()
    if artikel is None:
        raise ZuordnungFehler(
            f"Die SKU „{sku}“ gibt es nicht (Artikel {plattform} {item_id})."
        )
    zuordnung, _ = ItemZuordnung.objects.update_or_create(
        plattform=plattform, item_id=item_id, defaults={"artikel": artikel}
    )
    return zuordnung


def nicht_zugeordnet() -> list[OffenesItem]:
    """Item-IDs übernommener Kostensätze ohne Zuordnung (Fehlerliste), nach Kosten absteigend."""
    bekannt = set(zuordnungen_dict()) | set(_itemskus())
    gruppen = (
        AdsKostensatz.objects.exclude(item_id="")
        .values("plattform", "item_id")
        .annotate(
            n=Count("id"),
            kosten=Sum("kosten_netto"),
            erster=Min("datum"),
            letzter=Max("datum"),
        )
    )
    offen = [
        OffenesItem(g["plattform"], g["item_id"], g["n"], g["kosten"])
        for g in gruppen
        if (g["plattform"], g["item_id"]) not in bekannt
    ]
    return sorted(offen, key=lambda o: (-o.kosten, o.plattform, o.item_id))
