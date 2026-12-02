from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.imports.models import (
    Aenderung,
    Artikel,
    Artikelgruppe,
    Einstandspreis,
    Gebuehrenregel,
    Kanal,
)
from apps.imports.protokoll import PROTOKOLLIERTE_MODELLE
from apps.imports.stammdaten import (
    KeinGueltigerWert,
    einstandspreis_am,
    gebuehrenregel_am,
)

D = Decimal


class EinstandspreisTest(TestCase):
    def setUp(self):
        self.artikel = Artikel.objects.create(artikelnummer="A-1", bezeichnung="Seife")
        Einstandspreis.objects.create(
            artikel=self.artikel, gueltig_ab=date(2026, 1, 1), preis=D("1.2000")
        )

    def test_alte_periode_rechnet_nach_preisaenderung_unveraendert_weiter(self):
        Einstandspreis.objects.create(
            artikel=self.artikel, gueltig_ab=date(2026, 11, 1), preis=D("1.5000")
        )
        self.assertEqual(
            einstandspreis_am(self.artikel, date(2026, 10, 31)), D("1.2000")
        )
        self.assertEqual(
            einstandspreis_am(self.artikel, date(2026, 11, 1)), D("1.5000")
        )

    def test_vor_dem_ersten_preis_gibt_es_keinen_wert(self):
        with self.assertRaises(KeinGueltigerWert):
            einstandspreis_am(self.artikel, date(2025, 12, 31))

    def test_gueltig_ab_ist_je_artikel_eindeutig(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Einstandspreis.objects.create(
                artikel=self.artikel, gueltig_ab=date(2026, 1, 1), preis=D("9.0000")
            )

    def test_preis_ist_decimal_mit_vier_stellen(self):
        e = Einstandspreis.objects.get()
        e.refresh_from_db()
        self.assertEqual(e.preis, D("1.2000"))
        self.assertEqual(Einstandspreis._meta.get_field("preis").decimal_places, 4)

    def test_artikelgruppe(self):
        g = Artikelgruppe.objects.create(name="Seifen")
        self.artikel.gruppe = g
        self.artikel.save()
        self.artikel.refresh_from_db()
        self.assertEqual(self.artikel.gruppe, g)


class GebuehrenregelTest(TestCase):
    def setUp(self):
        self.kanal = Kanal.objects.create(name="Avocado Store")

    def test_regel_je_kanal_und_art_mit_gueltig_ab(self):
        Gebuehrenregel.objects.create(
            kanal=self.kanal,
            art=Gebuehrenregel.Art.PROVISION,
            satz=D("0.1200"),
            gueltig_ab=date(2026, 1, 1),
        )
        Gebuehrenregel.objects.create(
            kanal=self.kanal,
            art=Gebuehrenregel.Art.PROVISION,
            satz=D("0.1000"),
            gueltig_ab=date(2026, 11, 1),
        )
        alt = gebuehrenregel_am(
            self.kanal, Gebuehrenregel.Art.PROVISION, date(2026, 10, 31)
        )
        neu = gebuehrenregel_am(
            self.kanal, Gebuehrenregel.Art.PROVISION, date(2026, 11, 1)
        )
        self.assertEqual((alt.satz, neu.satz), (D("0.1200"), D("0.1000")))

    def test_arten(self):
        self.assertEqual(
            [a.value for a in Gebuehrenregel.Art], ["provision", "zahlung"]
        )

    def test_pauschale_default_null_und_decimal(self):
        r = Gebuehrenregel.objects.create(
            kanal=self.kanal,
            art=Gebuehrenregel.Art.ZAHLUNG,
            satz=D("0.0149"),
            gueltig_ab=date(2026, 1, 1),
        )
        r.refresh_from_db()
        self.assertEqual(r.pauschale, D("0.00"))

    def test_andere_art_wird_nicht_vermischt(self):
        Gebuehrenregel.objects.create(
            kanal=self.kanal,
            art=Gebuehrenregel.Art.ZAHLUNG,
            satz=D("0.0149"),
            gueltig_ab=date(2026, 1, 1),
        )
        with self.assertRaises(KeinGueltigerWert):
            gebuehrenregel_am(
                self.kanal, Gebuehrenregel.Art.PROVISION, date(2026, 6, 1)
            )

    def test_eindeutig_je_kanal_art_gueltig_ab(self):
        kwargs = {
            "kanal": self.kanal,
            "art": Gebuehrenregel.Art.PROVISION,
            "satz": D("0.1"),
            "gueltig_ab": date(2026, 1, 1),
        }
        Gebuehrenregel.objects.create(**kwargs)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Gebuehrenregel.objects.create(**kwargs)


class ProtokollAnbindungTest(TestCase):
    def test_neue_stammdaten_sind_protokolliert(self):
        for modell in (Artikelgruppe, Einstandspreis, Gebuehrenregel):
            self.assertIn(modell, PROTOKOLLIERTE_MODELLE)

    def test_gebuehrenregel_aenderung_landet_im_protokoll(self):
        kanal = Kanal.objects.create(name="TB.One")
        r = Gebuehrenregel.objects.create(
            kanal=kanal,
            art=Gebuehrenregel.Art.ZAHLUNG,
            satz=D("0.0149"),
            gueltig_ab=date(2026, 1, 1),
        )
        Aenderung.objects.all().delete()
        r.satz = D("0.0199")
        r.save()
        (a,) = Aenderung.objects.filter(modell="imports.gebuehrenregel")
        self.assertEqual((a.feld, a.alt, a.neu), ("satz", "0.0149", "0.0199"))
