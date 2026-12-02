"""sku_liste (T-127): Marktplatz-ID → SKUs, Vorrang ItemSkus, Fehlerliste für nicht Gemapptes."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from unittest import mock

from django.test import TestCase

from apps.imports.models import Artikel, Import, Kanal, Periode

from . import models
from .itemzuordnung import nicht_zugeordnet, setze_zuordnung, sku_liste
from .models import AdsKostensatz


@dataclass
class _Eintrag:
    plattform: str
    marktplatz_id: str
    skus: Any  # Text (kommagetrennt) oder Liste


class _Manager:
    def __init__(self, eintraege: list[_Eintrag]) -> None:
        self._e = eintraege

    def all(self) -> list[_Eintrag]:
        return list(self._e)

    def filter(self, **kw: str) -> _Manager:
        return _Manager(
            [e for e in self._e if all(getattr(e, k) == v for k, v in kw.items())]
        )

    def first(self) -> _Eintrag | None:
        return self._e[0] if self._e else None


def _itemskus(*eintraege: _Eintrag) -> Any:
    """Stellvertreter für das Modell ItemSkus des Otto-Imports (W4)."""
    return type("ItemSkus", (), {"objects": _Manager(list(eintraege))})


class SkuListeTest(TestCase):
    def setUp(self) -> None:
        self.a = Artikel.objects.create(artikelnummer="AY-100", bezeichnung="Shirt")
        for nr in ("OTTO-1-S", "OTTO-1-M", "OTTO-1-L"):
            Artikel.objects.create(artikelnummer=nr, bezeichnung=nr)

    def test_about_you_eine_sku_je_product_id(self) -> None:
        setze_zuordnung("About You", "4711", "AY-100")
        self.assertEqual(sku_liste("About You", "4711"), ["AY-100"])

    def test_nicht_gemappt_ist_leere_liste(self) -> None:
        self.assertEqual(sku_liste("About You", "9999"), [])
        self.assertEqual(sku_liste("Otto", "X"), [])

    def test_leerzeichen_um_die_ids_stoeren_nicht(self) -> None:
        setze_zuordnung("About You", "4711", "AY-100")
        self.assertEqual(sku_liste(" About You ", " 4711 "), ["AY-100"])

    def test_otto_mehrere_skus_kommagetrennt_sortiert_ohne_duplikate(self) -> None:
        fake = _itemskus(
            _Eintrag("Otto", "123", " OTTO-1-M, OTTO-1-S,OTTO-1-L,OTTO-1-S ,")
        )
        with mock.patch.object(models, "ItemSkus", fake, create=True):
            self.assertEqual(
                sku_liste("Otto", "123"), ["OTTO-1-L", "OTTO-1-M", "OTTO-1-S"]
            )

    def test_otto_skus_als_liste(self) -> None:
        fake = _itemskus(_Eintrag("Otto", "123", ["OTTO-1-S", "OTTO-1-S", "OTTO-1-M"]))
        with mock.patch.object(models, "ItemSkus", fake, create=True):
            self.assertEqual(sku_liste("Otto", "123"), ["OTTO-1-M", "OTTO-1-S"])

    def test_itemskus_hat_vorrang_vor_itemzuordnung(self) -> None:
        setze_zuordnung("Otto", "123", "AY-100")
        fake = _itemskus(_Eintrag("Otto", "123", "OTTO-1-S,OTTO-1-M"))
        with mock.patch.object(models, "ItemSkus", fake, create=True):
            self.assertEqual(sku_liste("Otto", "123"), ["OTTO-1-M", "OTTO-1-S"])

    def test_ohne_eintrag_oder_leerer_skuliste_faellt_auf_itemzuordnung_zurueck(
        self,
    ) -> None:
        setze_zuordnung("Otto", "123", "AY-100")
        for fake in (_itemskus(), _itemskus(_Eintrag("Otto", "123", " , "))):
            with mock.patch.object(models, "ItemSkus", fake, create=True):
                self.assertEqual(sku_liste("Otto", "123"), ["AY-100"])

    def test_gleiche_id_auf_anderer_plattform_ist_ein_anderer_eintrag(self) -> None:
        fake = _itemskus(_Eintrag("Otto", "123", "OTTO-1-S"))
        with mock.patch.object(models, "ItemSkus", fake, create=True):
            self.assertEqual(sku_liste("About You", "123"), [])


class FehlerlisteTest(TestCase):
    def setUp(self) -> None:
        Artikel.objects.create(artikelnummer="OTTO-1-S", bezeichnung="x")
        periode = Periode.objects.create(
            jahr=2026, monat=11, beginn=date(2026, 11, 1), ende=date(2026, 11, 30)
        )
        kanal = Kanal.objects.create(name="Otto")
        lauf = Import.objects.create(periode=periode, kanal=kanal, quelle="t")
        for nr, item in enumerate(("123", "456", "789"), start=1):
            AdsKostensatz.objects.create(
                datum=date(2026, 11, 3),
                plattform="Otto",
                konto="k",
                kampagne="c",
                item_id=item,
                klicks=1,
                impressionen=1,
                kosten_netto=Decimal("10.00"),
                import_lauf=lauf,
                zeile_nr=nr,
            )

    def test_nicht_gemappte_ids_stehen_in_der_fehlerliste(self) -> None:
        self.assertEqual({o.item_id for o in nicht_zugeordnet()}, {"123", "456", "789"})
        setze_zuordnung("Otto", "123", "OTTO-1-S")
        fake = _itemskus(_Eintrag("Otto", "456", "OTTO-1-S"))
        with mock.patch.object(models, "ItemSkus", fake, create=True):
            self.assertEqual([o.item_id for o in nicht_zugeordnet()], ["789"])


class MitEchtemItemSkusTest(TestCase):
    """Das echte Modell ItemSkus (Otto-Import, T-125): skus ist eine JSON-Liste."""

    def setUp(self) -> None:
        for nr in ("O-S", "O-M", "AY-1"):
            Artikel.objects.create(artikelnummer=nr, bezeichnung=nr)

    def test_liest_die_json_liste(self) -> None:
        models.ItemSkus.objects.create(
            plattform="Otto", marktplatz_id="55", skus=["O-S", "O-M", "O-S"]
        )
        self.assertEqual(sku_liste("Otto", "55"), ["O-M", "O-S"])

    def test_vorrang_und_rueckfall_mit_dem_echten_modell(self) -> None:
        setze_zuordnung("Otto", "55", "AY-1")
        self.assertEqual(
            sku_liste("Otto", "55"), ["AY-1"]
        )  # kein Eintrag: ItemZuordnung
        models.ItemSkus.objects.create(
            plattform="Otto", marktplatz_id="55", skus=["O-S"]
        )
        self.assertEqual(sku_liste("Otto", "55"), ["O-S"])  # ItemSkus hat Vorrang
        models.ItemSkus.objects.filter(marktplatz_id="55").update(skus=[])
        self.assertEqual(sku_liste("Otto", "55"), ["AY-1"])  # leere Liste: Rückfall

    def test_fehlerliste_kennt_itemskus(self) -> None:
        periode = Periode.objects.create(
            jahr=2026, monat=11, beginn=date(2026, 11, 1), ende=date(2026, 11, 30)
        )
        lauf = Import.objects.create(
            periode=periode, kanal=Kanal.objects.create(name="Otto"), quelle="t"
        )
        for nr, item in enumerate(("55", "56"), start=1):
            AdsKostensatz.objects.create(
                datum=date(2026, 11, 3),
                plattform="Otto",
                konto="k",
                kampagne="c",
                item_id=item,
                klicks=1,
                impressionen=1,
                kosten_netto=Decimal("1.00"),
                import_lauf=lauf,
                zeile_nr=nr,
            )
        models.ItemSkus.objects.create(
            plattform="Otto", marktplatz_id="55", skus=["O-S"]
        )
        self.assertEqual([o.item_id for o in nicht_zugeordnet()], ["56"])
