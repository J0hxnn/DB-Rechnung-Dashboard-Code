from datetime import date
from decimal import Decimal

from django.db import IntegrityError, models, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.ads.models import AdsKostensatz
from apps.imports.models import Import, Kanal, Periode


class AdsKostensatzTest(TestCase):
    def setUp(self) -> None:
        periode = Periode.objects.create(
            jahr=2026, monat=11, beginn=date(2026, 11, 1), ende=date(2026, 11, 30)
        )
        kanal = Kanal.objects.create(name="Ads-Test")
        self.lauf = Import.objects.create(periode=periode, kanal=kanal, quelle="DEMO")

    def _satz(self, nr: int = 1, **kw: object) -> AdsKostensatz:
        werte: dict[str, object] = {
            "datum": date(2026, 11, 3),
            "plattform": "Google Ads",
            "konto": "123-456",
            "kampagne": "Herbst Shopping",
            "klicks": 120,
            "impressionen": 4500,
            "kosten_netto": Decimal("1234.56"),
            "import_lauf": self.lauf,
            "zeile_nr": nr,
        }
        werte.update(kw)
        return AdsKostensatz.objects.create(**werte)

    def test_kein_floatfeld_und_alle_betragsfelder_decimal(self) -> None:
        felder = AdsKostensatz._meta.get_fields()
        self.assertEqual(
            [f.name for f in felder if isinstance(f, models.FloatField)], []
        )
        for name in ("kosten_netto", "conversion_wert"):
            f = AdsKostensatz._meta.get_field(name)
            with self.subTest(feld=name):
                assert isinstance(f, models.DecimalField)
                self.assertEqual(f.decimal_places, 2)
                self.assertTrue(f.max_digits)

    def test_betraege_bleiben_centgenau(self) -> None:
        satz = self._satz(
            kosten_netto=Decimal("0.10"), conversion_wert=Decimal("99999999999.99")
        )
        satz.refresh_from_db()
        self.assertEqual(satz.kosten_netto, Decimal("0.10"))
        self.assertIsInstance(satz.kosten_netto, Decimal)
        self.assertEqual(satz.conversion_wert, Decimal("99999999999.99"))
        summe = sum(
            (Decimal("0.10") for _ in range(3)),
            Decimal(0),
        )
        self.assertEqual(summe, Decimal("0.30"))

    def test_optionale_felder(self) -> None:
        satz = self._satz()
        satz.refresh_from_db()
        self.assertIsNone(satz.conversion_wert)
        self.assertEqual(satz.item_id, "")
        mit = self._satz(nr=2, item_id="B00ABC", conversion_wert=Decimal("55.00"))
        self.assertEqual(AdsKostensatz.objects.get(pk=mit.pk).item_id, "B00ABC")

    def test_zeile_je_import_eindeutig(self) -> None:
        self._satz(nr=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._satz(nr=1)

    def test_import_mit_ads_zeilen_ist_geschuetzt(self) -> None:
        self._satz()
        with self.assertRaises(ProtectedError):
            self.lauf.delete()
