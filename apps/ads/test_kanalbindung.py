"""T-130: Werbekosten bleiben in ihrem Kanal; Artikel 1000 (Versand) bekommt nie Ads."""

from datetime import UTC, date, datetime
from decimal import Decimal

from django.test import TestCase

from apps.ads.kanaele import finde_kanal
from apps.ads.models import AdsKostensatz, Kampagnenzuordnung
from apps.ads.rechnung import einordne_saetze
from apps.imports.models import Artikel, Datenzeile, Import, Kanal, Periode
from apps.reports.db2 import Db2Ergebnis, Db2Zeile, db2_je_produkt

D = Decimal
KONTO = "k-1"


class Basis(TestCase):
    def setUp(self) -> None:
        self.periode = Periode.objects.create(
            jahr=2026, monat=3, beginn=date(2026, 3, 1), ende=date(2026, 3, 31)
        )
        self.ay = Kanal.objects.create(name="About You")
        self.otto = Kanal.objects.create(name="Otto")
        self.avo = Kanal.objects.create(name="Avocado Store")
        self.laeufe = {
            k.pk: Import.objects.create(
                periode=self.periode,
                kanal=k,
                quelle="test",
                status=Import.Status.UEBERNOMMEN,
            )
            for k in (self.ay, self.otto, self.avo)
        }
        self.nr = 0
        self.ads_nr = 0

    def artikel(self, nummer: str) -> Artikel:
        return Artikel.objects.create(artikelnummer=nummer, bezeichnung=nummer)

    def verkauf(self, kanal: Kanal, artikel: Artikel, netto: str) -> None:
        self.nr += 1
        Datenzeile.objects.create(
            import_lauf=self.laeufe[kanal.pk],
            zeile_nr=self.nr,
            belegzeit=datetime(2026, 3, 5, tzinfo=UTC),
            kanal=kanal,
            artikel=artikel,
            kostenart=None,
            betrag=D(netto),
            basis="netto",
            menge=D(1),
        )

    def ads(
        self, plattform: str, kosten: str, upload: Kanal, kampagne: str = "K"
    ) -> AdsKostensatz:
        self.ads_nr += 1
        return AdsKostensatz.objects.create(
            datum=date(2026, 3, 10),
            plattform=plattform,
            konto=KONTO,
            kampagne=kampagne,
            klicks=10,
            impressionen=100,
            kosten_netto=D(kosten),
            import_lauf=self.laeufe[upload.pk],
            zeile_nr=1000 + self.ads_nr,
        )

    @staticmethod
    def zeilen(e: Db2Ergebnis) -> dict[str, Db2Zeile]:
        return {z.artikelnummer: z for z in e.zeilen}


class KanalbindungTest(Basis):
    def setUp(self) -> None:
        super().setUp()
        self.nur_avo = self.artikel("NUR-AVO")
        self.ay1 = self.artikel("AY-1")
        self.ay2 = self.artikel("AY-2")
        self.ot1 = self.artikel("OT-1")
        self.beide = self.artikel("BEIDE")
        self.versand = self.artikel("1000")
        self.verkauf(self.avo, self.nur_avo, "500.00")
        self.verkauf(self.ay, self.ay1, "200.00")
        self.verkauf(self.ay, self.ay2, "100.00")
        self.verkauf(self.ay, self.beide, "100.00")
        self.verkauf(self.ay, self.versand, "50.00")  # Versandposition im Kanal
        self.verkauf(self.otto, self.ot1, "300.00")
        self.verkauf(self.otto, self.beide, "100.00")
        self.verkauf(self.otto, self.versand, "50.00")

    def test_produkt_nur_ueber_avocado_bekommt_keine_ay_oder_otto_kosten(self) -> None:
        self.ads("About You", "100.00", self.ay)
        self.ads("Otto", "60.00", self.otto)
        e = db2_je_produkt(self.periode)
        z = self.zeilen(e)
        nur = z["NUR-AVO"]
        self.assertEqual(
            (nur.ads_direkt, nur.ads_geschluesselt, nur.ads), (D(0), D(0), D(0))
        )
        self.assertEqual(nur.db2, nur.db1)

    def test_ay_ads_nur_auf_ay_umsaetze_otto_nur_auf_otto(self) -> None:
        self.ads("About You", "100.00", self.ay)
        z = self.zeilen(db2_je_produkt(self.periode))
        # AY-Umsatz ohne Versand: 200 + 100 + 100 = 400; Otto-Umsatz zählt nicht mit
        self.assertEqual(z["AY-1"].ads_geschluesselt, D("50.00"))
        self.assertEqual(z["AY-2"].ads_geschluesselt, D("25.00"))
        self.assertEqual(z["BEIDE"].ads_geschluesselt, D("25.00"))
        self.assertEqual(z["OT-1"].ads, D(0))
        self.assertEqual(z["NUR-AVO"].ads, D(0))

        Otto = D("60.00")
        self.ads("Otto", str(Otto), self.otto)
        z = self.zeilen(db2_je_produkt(self.periode))
        # Otto-Umsatz ohne Versand: 300 + 100 = 400 -> 45 / 15
        self.assertEqual(z["OT-1"].ads_geschluesselt, D("45.00"))
        self.assertEqual(z["BEIDE"].ads_geschluesselt, D("25.00") + D("15.00"))
        self.assertEqual(z["AY-1"].ads_geschluesselt, D("50.00"))  # unverändert

    def test_summe_stimmt_auf_den_cent_und_nichts_geht_verloren(self) -> None:
        self.ads("About You", "100.01", self.ay)
        self.ads("Otto", "60.01", self.otto)
        e = db2_je_produkt(self.periode)
        verteilt = sum((z.ads for z in e.zeilen), D(0)) + e.firmenebene.ads
        self.assertEqual(verteilt, D("160.02"))
        self.assertEqual(e.firmenebene.ads, D(0))

    def test_rueckfall_ist_gekennzeichnet(self) -> None:
        self.ads("About You", "100.00", self.ay)
        e = db2_je_produkt(self.periode)
        self.assertTrue(any("ohne Mapping" in w for w in e.warnungen))
        einordnung = einordne_saetze(self.periode)[0]
        self.assertEqual(
            (einordnung.art, einordnung.ohne_mapping, einordnung.ziel),
            ("geschluesselt", True, "About You (ohne Mapping)"),
        )

    def test_ads_ohne_umsatz_im_kanal_gehen_auf_die_firmenebene(self) -> None:
        # Avocado-Upload mit Plattform „Otto“ wäre Abweichung; hier: AY-Kanal ohne Umsatz
        leer = Kanal.objects.create(name="Limango")
        self.laeufe[leer.pk] = Import.objects.create(
            periode=self.periode,
            kanal=leer,
            quelle="t",
            status=Import.Status.UEBERNOMMEN,
        )
        self.ads("Limango", "40.00", leer)
        e = db2_je_produkt(self.periode)
        self.assertEqual(e.firmenebene.ads, D("40.00"))
        self.assertTrue(any("keine Produkte" in w for w in e.warnungen))

    def test_plattform_und_uploadkanal_passen_nicht_zusammen_hinweis_kosten_bleiben(
        self,
    ) -> None:
        self.ads("AY", "100.00", self.otto)  # AY-Bericht im Otto-Kanal hochgeladen
        e = db2_je_produkt(self.periode)
        self.assertTrue(any("im Kanal Otto hochgeladen" in w for w in e.warnungen))
        z = self.zeilen(e)
        self.assertEqual(z["AY-1"].ads, D(0))  # nicht auf AY-Umsatz
        self.assertEqual(
            z["OT-1"].ads_geschluesselt, D("75.00")
        )  # Otto-Umsatz 300 : 100

    def test_unbekannte_plattform_bleibt_nicht_zugeordnet(self) -> None:
        self.ads("Google", "10.00", self.ay)
        self.assertEqual(einordne_saetze(self.periode)[0].art, "nicht_zugeordnet")

    def test_zuordnung_zum_kanal_hat_vorrang_vor_dem_rueckfall(self) -> None:
        Kampagnenzuordnung.objects.create(
            plattform="About You",
            konto=KONTO,
            kampagne="K",
            gueltig_ab=date(2026, 1, 1),
            kanal=self.otto,
        )
        self.ads("About You", "80.00", self.ay)
        e = einordne_saetze(self.periode)[0]
        self.assertFalse(e.ohne_mapping)
        self.assertEqual(e.ziel, "Otto")

    def test_kanalfilter_der_ansicht_zeigt_nur_ads_dieses_kanals(self) -> None:
        self.ads("About You", "100.00", self.ay)
        self.ads("Otto", "60.00", self.otto)
        z = self.zeilen(db2_je_produkt(self.periode, self.otto))
        self.assertEqual(z["OT-1"].ads_geschluesselt, D("45.00"))
        self.assertNotIn("AY-1", {k for k, v in z.items() if v.ads > 0})


class ArtikelTausendTest(Basis):
    def setUp(self) -> None:
        super().setUp()
        self.p = self.artikel("P-1")
        self.versand = self.artikel("1000")
        self.verkauf(self.ay, self.p, "100.00")
        self.verkauf(
            self.ay, self.versand, "900.00"
        )  # Versand hätte fast alles Gewicht

    def test_versand_bekommt_nie_geschluesselte_ads(self) -> None:
        self.ads("About You", "100.00", self.ay)
        z = self.zeilen(db2_je_produkt(self.periode))
        self.assertEqual(z["1000"].ads, D(0))
        self.assertEqual(z["P-1"].ads_geschluesselt, D("100.00"))

    def test_versandzeile_bleibt_in_der_auswertung(self) -> None:
        z = self.zeilen(db2_je_produkt(self.periode))
        self.assertEqual(z["1000"].nettoumsatz, D("900.00"))
        self.assertTrue(z["1000"].ist_versand)
        self.assertFalse(z["P-1"].ist_versand)

    def test_direkt_auf_1000_gebuchte_ads_gehen_auf_die_firmenebene_mit_hinweis(
        self,
    ) -> None:
        Kampagnenzuordnung.objects.create(
            plattform="About You",
            konto=KONTO,
            kampagne="K",
            gueltig_ab=date(2026, 1, 1),
            artikel=self.versand,
        )
        self.ads("About You", "30.00", self.ay)
        e = db2_je_produkt(self.periode)
        z = self.zeilen(e)
        self.assertEqual(z["1000"].ads, D(0))
        self.assertEqual(e.firmenebene.ads, D("30.00"))
        self.assertTrue(any("bekommt keine Ads (Versand)" in w for w in e.warnungen))
        verteilt = sum((x.ads for x in e.zeilen), D(0)) + e.firmenebene.ads
        self.assertEqual(verteilt, D("30.00"))


class FindeKanalTest(Basis):
    def test_kuerzel_und_plattformnamen_finden_den_kanal(self) -> None:
        self.assertEqual(finde_kanal("AY"), self.ay)
        self.assertEqual(finde_kanal("about-you"), self.ay)
        self.assertEqual(finde_kanal("OTT"), self.otto)
        self.assertEqual(finde_kanal("avo"), self.avo)

    def test_unbekannt_oder_ohne_kanal_in_der_datenbank(self) -> None:
        self.assertIsNone(finde_kanal("Google"))
        self.assertIsNone(finde_kanal("GAL"))  # bekannt, aber kein Kanal in der DB
