from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.ads.abstimmung import abschlusspruefung, ads_abstimmung
from apps.ads.models import (
    AdsKostensatz,
    FirmenebenenBuchung,
    ItemZuordnung,
    Kampagnenzuordnung,
)
from apps.imports.abschluss import (
    AbschlussFehler,
    abschliessen,
    abschlusshindernisse,
    ist_offen,
)
from apps.imports.models import Artikel, Import, Kanal, Periode

D = Decimal


class AdsAbstimmungTest(TestCase):
    def setUp(self):
        self.periode = Periode.objects.create(
            jahr=2026, monat=3, beginn=date(2026, 3, 1), ende=date(2026, 3, 31)
        )
        self.kanal = Kanal.objects.create(name="Shop")
        self.artikel = Artikel.objects.create(
            artikelnummer="A-1", bezeichnung="Seife", einstandspreis=D("1.0000")
        )
        self.lauf = Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle="ads.csv",
            status=Import.Status.UEBERNOMMEN,
        )
        self.nr = 0
        self.user = get_user_model().objects.create_user("anna", password="x")

    def satz(
        self, kosten, kampagne="K1", item="", tag=5, lauf=None, plattform="google"
    ):
        self.nr += 1
        return AdsKostensatz.objects.create(
            datum=date(2026, 3, tag),
            plattform=plattform,
            konto="konto",
            kampagne=kampagne,
            item_id=item,
            klicks=10,
            impressionen=100,
            kosten_netto=D(kosten),
            import_lauf=lauf or self.lauf,
            zeile_nr=self.nr,
        )

    def test_direkt_ueber_item_id(self):
        ItemZuordnung.objects.create(
            plattform="google", item_id="X1", artikel=self.artikel
        )
        self.satz("12.34", item="X1")
        r = ads_abstimmung(self.periode)
        self.assertEqual((r.summe_direkt, r.summe_ads), (D("12.34"), D("12.34")))
        self.assertTrue(r.abschlussfaehig)

    def test_kampagne_mit_kanal_ist_geschluesselt_mit_produkt_ist_direkt(self):
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="konto",
            kampagne="K1",
            gueltig_ab=date(2026, 1, 1),
            kanal=self.kanal,
        )
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="konto",
            kampagne="K2",
            gueltig_ab=date(2026, 1, 1),
            artikel=self.artikel,
        )
        self.satz("10.00", kampagne="K1")
        self.satz("5.00", kampagne="K2")
        r = ads_abstimmung(self.periode)
        self.assertEqual(
            (r.summe_geschluesselt, r.summe_direkt), (D("10.00"), D("5.00"))
        )
        self.assertTrue(r.abschlussfaehig)

    def test_nicht_zugeordnet_blockiert_den_abschluss(self):
        self.satz("7.50", kampagne="Unbekannt")
        r = ads_abstimmung(self.periode)
        self.assertEqual(r.summe_nicht_zugeordnet, D("7.50"))
        self.assertFalse(r.abschlussfaehig)
        meldungen = abschlusspruefung(self.periode)
        self.assertTrue(meldungen and all(m.startswith("Ads: ") for m in meldungen))
        self.assertEqual(
            abschlusshindernisse(self.periode), meldungen
        )  # Haken ist angemeldet
        with self.assertRaisesMessage(AbschlussFehler, "nicht zugeordnet"):
            abschliessen(self.periode, self.user)
        self.assertTrue(ist_offen(self.periode))

    def test_bewusst_auf_firmenebene_gebucht_erlaubt_den_abschluss(self):
        self.satz("7.50", kampagne="Unbekannt")
        FirmenebenenBuchung.objects.create(
            periode=self.periode,
            plattform="google",
            konto="konto",
            kampagne="Unbekannt",
            begruendung="Markenwerbung, kein Produktbezug",
            nutzer=self.user,
            nutzer_name="anna",
        )
        r = ads_abstimmung(self.periode)
        self.assertEqual((r.summe_firma, r.summe_nicht_zugeordnet), (D("7.50"), D(0)))
        self.assertEqual(abschlusspruefung(self.periode), [])
        abschliessen(self.periode, self.user)
        self.assertFalse(ist_offen(self.periode))

    def test_zuordnung_gilt_nach_gueltig_ab(self):
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="konto",
            kampagne="K1",
            gueltig_ab=date(2026, 3, 10),
            kanal=self.kanal,
        )
        self.satz("1.00", tag=5)  # vor gültig ab: nicht zugeordnet
        self.satz("2.00", tag=12)  # danach: geschlüsselt
        r = ads_abstimmung(self.periode)
        self.assertEqual(
            (r.summe_nicht_zugeordnet, r.summe_geschluesselt), (D("1.00"), D("2.00"))
        )

    def test_nur_diese_periode_und_nur_uebernommene_importe(self):
        zurueck = Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle="alt.csv",
            status=Import.Status.ZURUECKGENOMMEN,
        )
        self.satz(
            "99.00", kampagne="Unbekannt", lauf=zurueck
        )  # zurückgenommen: zählt nicht
        AdsKostensatz.objects.create(
            datum=date(2026, 4, 2),
            plattform="google",
            konto="konto",
            kampagne="Unbekannt",
            klicks=1,
            impressionen=1,
            kosten_netto=D("5.00"),
            import_lauf=self.lauf,
            zeile_nr=999,
        )  # anderer Monat: zählt nicht
        r = ads_abstimmung(self.periode)
        self.assertEqual(r.summe_ads, D(0))
        self.assertTrue(r.abschlussfaehig)

    def test_summe_je_art_ergibt_summe_ads_auf_den_cent(self):
        ItemZuordnung.objects.create(
            plattform="google", item_id="X1", artikel=self.artikel
        )
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="konto",
            kampagne="K1",
            gueltig_ab=date(2026, 1, 1),
            kanal=self.kanal,
        )
        self.satz("0.01", item="X1")
        self.satz("33.33", kampagne="K1")
        self.satz("0.07", kampagne="K1")
        r = ads_abstimmung(self.periode)
        self.assertEqual(r.differenz, D(0))
        self.assertEqual(
            r.summe_direkt
            + r.summe_geschluesselt
            + r.summe_firma
            + r.summe_nicht_zugeordnet,
            r.summe_ads,
        )
