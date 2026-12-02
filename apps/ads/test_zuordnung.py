from datetime import date
from typing import Any

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.ads.models import Kampagnenzuordnung
from apps.ads.zuordnung import zuordnung_fuer
from apps.imports.models import Aenderung, Artikel, Artikelgruppe, Kanal
from apps.imports.protokoll import PROTOKOLLIERTE_MODELLE

KEY = {"plattform": "Google Ads", "konto": "123-456", "kampagne": "Herbst"}


class KampagnenzuordnungTest(TestCase):
    def setUp(self) -> None:
        self.kanal = Kanal.objects.create(name="TB.One")
        self.gruppe = Artikelgruppe.objects.create(name="Sneaker")
        self.artikel = Artikel.objects.create(artikelnummer="A-1", bezeichnung="Test")

    def test_jede_art_von_topf_ist_moeglich(self) -> None:
        toepfe: list[dict[str, Any]] = [
            {"kanal": self.kanal},
            {"artikelgruppe": self.gruppe},
            {"artikel": self.artikel},
        ]
        for i, topf in enumerate(toepfe):
            z = Kampagnenzuordnung.objects.create(
                **{**KEY, "kampagne": f"K{i}"}, gueltig_ab=date(2026, 1, 1), **topf
            )
            self.assertIn(z.topf, (self.kanal, self.gruppe, self.artikel))

    def test_genau_ein_topf_pflicht(self) -> None:
        for topf in (
            {},
            {"kanal": self.kanal, "artikel": self.artikel},
            {
                "kanal": self.kanal,
                "artikelgruppe": self.gruppe,
                "artikel": self.artikel,
            },
        ):
            with (
                self.subTest(topf=list(topf)),
                self.assertRaises(IntegrityError),
                transaction.atomic(),
            ):
                Kampagnenzuordnung.objects.create(
                    **KEY, gueltig_ab=date(2026, 1, 1), **topf
                )

    def test_kampagne_und_gueltig_ab_eindeutig(self) -> None:
        Kampagnenzuordnung.objects.create(
            **KEY, gueltig_ab=date(2026, 1, 1), kanal=self.kanal
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Kampagnenzuordnung.objects.create(
                **KEY, gueltig_ab=date(2026, 1, 1), artikelgruppe=self.gruppe
            )

    def test_gueltig_ab_waehlt_den_topf_zum_datum(self) -> None:
        alt = Kampagnenzuordnung.objects.create(
            **KEY, gueltig_ab=date(2026, 1, 1), kanal=self.kanal
        )
        neu = Kampagnenzuordnung.objects.create(
            **KEY, gueltig_ab=date(2026, 7, 1), artikelgruppe=self.gruppe
        )
        self.assertIsNone(zuordnung_fuer(**KEY, datum=date(2025, 12, 31)))
        self.assertEqual(zuordnung_fuer(**KEY, datum=date(2026, 1, 1)), alt)
        self.assertEqual(zuordnung_fuer(**KEY, datum=date(2026, 6, 30)), alt)
        self.assertEqual(zuordnung_fuer(**KEY, datum=date(2026, 7, 1)), neu)
        self.assertEqual(zuordnung_fuer(**KEY, datum=date(2026, 12, 31)), neu)

    def test_andere_kampagne_wird_nicht_getroffen(self) -> None:
        Kampagnenzuordnung.objects.create(
            **KEY, gueltig_ab=date(2026, 1, 1), kanal=self.kanal
        )
        andere = {**KEY, "kampagne": "Winter"}
        self.assertIsNone(zuordnung_fuer(**andere, datum=date(2026, 3, 1)))


class ProtokollTest(TestCase):
    def test_modell_ist_protokolliert(self) -> None:
        self.assertIn(Kampagnenzuordnung, PROTOKOLLIERTE_MODELLE)

    def test_aenderung_landet_im_protokoll(self) -> None:
        kanal = Kanal.objects.create(name="Avocado Store")
        gruppe = Artikelgruppe.objects.create(name="Sneaker")
        z = Kampagnenzuordnung.objects.create(
            **KEY, gueltig_ab=date(2026, 1, 1), kanal=kanal
        )
        z.kanal = None
        z.artikelgruppe = gruppe
        z.save()
        zeilen = Aenderung.objects.filter(modell="ads.kampagnenzuordnung")
        self.assertTrue(zeilen.filter(aktion=Aenderung.Aktion.ANGELEGT).exists())
        geaendert = {
            a.feld: (a.alt, a.neu)
            for a in zeilen.filter(aktion=Aenderung.Aktion.GEAENDERT)
        }
        self.assertEqual(geaendert["kanal"], ("Avocado Store", ""))
        self.assertEqual(geaendert["artikelgruppe"], ("", "Sneaker"))
