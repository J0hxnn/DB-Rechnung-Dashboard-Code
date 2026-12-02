"""Item-/Produkt-ID → SKU (T-111): Zuordnung lesen, setzen und offene IDs finden."""

from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Count, Max, Min, Sum

from apps.imports.models import Artikel

from .models import AdsKostensatz, ItemZuordnung


class ZuordnungFehler(ValueError):
    """Zuordnung nicht möglich (Meldung auf Deutsch)."""


@dataclass(frozen=True)
class OffenesItem:
    plattform: str
    item_id: str
    saetze: int
    kosten: Decimal


def zuordnungen_dict() -> dict[tuple[str, str], str]:
    """{(Plattform, Item-ID): SKU} aller Zuordnungen."""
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
    bekannt = set(zuordnungen_dict())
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
