from datetime import date
from decimal import Decimal
from unittest import TestCase

from django.test import TestCase as DjangoTestCase
from django.utils import timezone

from calc.stufen import PRUEFFRAGE, StufenFehler, Zuordnung, pruefe_zuordnungen

GRUND = "Fällt weg, wenn der Artikel wegfällt."


class PruefeZuordnungenTest(TestCase):
    def test_vollstaendige_zuordnung_ist_ok(self):
        z = [
            Zuordnung("Wareneinsatz", "DB I", GRUND),
            Zuordnung("Miete", "Firma", GRUND),
        ]
        pruefe_zuordnungen(z)  # wirft nicht

    def test_kostenart_ohne_stufe_blockiert_mit_klarer_meldung(self):
        z = [
            Zuordnung("Wareneinsatz", "DB I", GRUND),
            Zuordnung("Verpackung", None, GRUND),
        ]
        with self.assertRaises(StufenFehler) as ctx:
            pruefe_zuordnungen(z)
        meldung = str(ctx.exception)
        self.assertIn("Verpackung", meldung)
        self.assertIn("ohne DB-Stufe", meldung)
        self.assertNotIn("Wareneinsatz", meldung)
        self.assertEqual(ctx.exception.ohne_stufe, ["Verpackung"])

    def test_leere_stufe_zaehlt_als_fehlend(self):
        with self.assertRaises(StufenFehler) as ctx:
            pruefe_zuordnungen([Zuordnung("Porto", "  ", GRUND)])
        self.assertEqual(ctx.exception.ohne_stufe, ["Porto"])

    def test_mehrere_fehlende_werden_alle_genannt_und_sortiert(self):
        z = [Zuordnung("B", None, GRUND), Zuordnung("A", None, GRUND)]
        with self.assertRaises(StufenFehler) as ctx:
            pruefe_zuordnungen(z)
        self.assertEqual(ctx.exception.ohne_stufe, ["A", "B"])

    def test_zuordnung_ohne_begruendung_blockiert(self):
        with self.assertRaises(StufenFehler) as ctx:
            pruefe_zuordnungen([Zuordnung("Miete", "Firma", " ")])
        self.assertEqual(ctx.exception.ohne_begruendung, ["Miete"])
        self.assertIn(PRUEFFRAGE, str(ctx.exception))

    def test_kostenart_mit_zwei_verschiedenen_stufen_blockiert(self):
        z = [Zuordnung("Miete", "Firma", GRUND), Zuordnung("Miete", "DB I", GRUND)]
        with self.assertRaises(StufenFehler) as ctx:
            pruefe_zuordnungen(z)
        self.assertEqual(ctx.exception.mehrfach, ["Miete"])
        self.assertIn("mehr als einer", str(ctx.exception))

    def test_doppelter_gleicher_eintrag_ist_kein_fehler(self):
        z = [Zuordnung("Miete", "Firma", GRUND), Zuordnung("Miete", "Firma", GRUND)]
        pruefe_zuordnungen(z)

    def test_leere_liste_ist_ok(self):
        pruefe_zuordnungen([])

    def test_pruefffrage_ist_dokumentiert(self):
        self.assertIn("Bezugsobjekt wegfällt", PRUEFFRAGE)


class PeriodeBlockiertTest(DjangoTestCase):
    def setUp(self):
        from apps.imports.models import (
            Artikel,
            Datenzeile,
            Import,
            Kanal,
            Kostenart,
            Periode,
        )

        self.periode = Periode.objects.create(
            jahr=2026, monat=11, beginn=date(2026, 11, 1), ende=date(2026, 11, 30)
        )
        kanal = Kanal.objects.create(name="Avocado Store")
        self.imp = Import.objects.create(
            periode=self.periode,
            kanal=kanal,
            quelle="synthetisch.csv",
            status=Import.Status.UEBERNOMMEN,
        )
        self.kostenart = Kostenart.objects.create(name="Verpackung")
        self.neu = lambda nr, ka, imp=None: Datenzeile.objects.create(
            import_lauf=imp or self.imp,
            zeile_nr=nr,
            kanal=kanal,
            kostenart=ka,
            betrag=Decimal("1.00"),
            basis="netto",
            belegzeit=timezone.now(),
        )
        self.Artikel = Artikel

    def test_periode_mit_kostenart_ohne_stufe_ist_blockiert(self):
        from apps.imports.stufen import pruefe_periode

        self.neu(1, self.kostenart)
        with self.assertRaises(StufenFehler) as ctx:
            pruefe_periode(self.periode)
        self.assertIn("Verpackung", str(ctx.exception))
        self.assertIn("2026-11", str(ctx.exception))

    def test_periode_ok_wenn_zugeordnet_und_begruendet(self):
        from apps.imports.models import Stufe
        from apps.imports.stufen import pruefe_periode

        self.kostenart.stufe = Stufe.objects.create(
            name="DB I", reihenfolge=1, bezugsobjekt="artikel"
        )
        self.kostenart.begruendung = GRUND
        self.kostenart.save()
        self.neu(1, self.kostenart)
        pruefe_periode(self.periode)

    def test_zeilen_ohne_kostenart_sind_egal(self):
        from apps.imports.stufen import pruefe_periode

        self.neu(1, None)
        pruefe_periode(self.periode)

    def test_zurueckgenommener_import_zaehlt_nicht(self):
        from apps.imports.models import Import
        from apps.imports.stufen import pruefe_periode

        self.imp.status = Import.Status.ZURUECKGENOMMEN
        self.imp.save()
        self.neu(1, self.kostenart)
        pruefe_periode(self.periode)

    def test_andere_periode_stoert_nicht(self):
        from apps.imports.models import Periode
        from apps.imports.stufen import pruefe_periode

        andere = Periode.objects.create(
            jahr=2026, monat=12, beginn=date(2026, 12, 1), ende=date(2026, 12, 31)
        )
        self.neu(1, self.kostenart)
        pruefe_periode(andere)

    def test_kostenart_hat_genau_eine_stufe_als_einzelfeld(self):
        from apps.imports.models import Kostenart

        self.assertTrue(Kostenart._meta.get_field("stufe").many_to_one)
        self.assertIsNone(self.kostenart.stufe)
