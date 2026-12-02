"""T-117: db2_je_produkt rechnet Ads über calc/ads_verteilung.py (Brücke Datenbank -> Rechenkern)."""

from datetime import date
from decimal import Decimal

from django.test import TestCase

from apps.ads.models import (
    AdsKostensatz,
    ItemZuordnung,
    Kampagnenzuordnung,
    Verteilschluessel,
)
from apps.imports.models import (
    Artikel,
    Artikelgruppe,
    Datenzeile,
    Import,
    Kanal,
    Periode,
)
from apps.reports.db2 import db2_je_produkt
from apps.reports.tests import baue_daten

D = Decimal
PLATTFORM, KONTO, KAMPAGNE = "Google", "k-1", "Herbst"


class BrueckeTest(TestCase):
    def setUp(self) -> None:
        self.periode: Periode = baue_daten()
        self.shop = Kanal.objects.get(name="Shop A")
        self.markt = Kanal.objects.get(name="Markt B")
        self.a1 = Artikel.objects.get(artikelnummer="A-1")
        self.a2 = Artikel.objects.get(artikelnummer="A-2")
        self.lauf = Import.objects.create(
            periode=self.periode,
            kanal=self.shop,
            quelle="ads",
            status=Import.Status.UEBERNOMMEN,
        )
        self.nr = 0

    def ads(
        self,
        kosten,
        *,
        item_id="",
        kampagne=KAMPAGNE,
        datum=date(2026, 3, 10),
        klicks=0,
        conv=None,
        lauf=None,
    ):
        self.nr += 1
        return AdsKostensatz.objects.create(
            datum=datum,
            plattform=PLATTFORM,
            konto=KONTO,
            kampagne=kampagne,
            item_id=item_id,
            klicks=klicks,
            impressionen=1000,
            conversion_wert=conv,
            kosten_netto=D(kosten),
            import_lauf=lauf or self.lauf,
            zeile_nr=self.nr,
        )

    def topf(self, **topf):
        return Kampagnenzuordnung.objects.create(
            plattform=PLATTFORM,
            konto=KONTO,
            kampagne=KAMPAGNE,
            gueltig_ab=date(2026, 1, 1),
            **topf,
        )

    def zeilen(self, e):
        return {z.artikelnummer: z for z in e.zeilen}

    # --- ohne Ads -----------------------------------------------------------------
    def test_ohne_ads_unveraendert(self):
        e = db2_je_produkt(self.periode)
        self.assertFalse(e.ads_verfuegbar)
        z = self.zeilen(e)
        self.assertEqual(
            (z["A-1"].nettoumsatz, z["A-1"].db1, z["A-1"].ads),
            (D("150.00"), D("110.00"), D(0)),
        )
        self.assertEqual(e.firmenebene.ads, D(0))

    # --- direkt -------------------------------------------------------------------
    def test_item_id_ordnet_ads_direkt_dem_artikel_zu(self):
        ItemZuordnung.objects.create(plattform=PLATTFORM, item_id="X1", artikel=self.a1)
        self.ads("30.00", item_id="X1", klicks=100, conv="400.00")
        e = db2_je_produkt(self.periode)
        a1 = self.zeilen(e)["A-1"]
        self.assertTrue(e.ads_verfuegbar)
        self.assertEqual((a1.ads_direkt, a1.ads_geschluesselt), (D("30.00"), D(0)))
        self.assertEqual(a1.db2, D("80.00"))  # 110 - 30
        self.assertEqual(a1.conversion_wert, D("400.00"))
        self.assertIsNone(self.zeilen(e)["A-2"].conversion_wert)
        self.assertEqual(a1.schluessel, "")

    def test_kampagne_auf_ein_produkt_ist_direkt(self):
        self.topf(artikel=self.a2)
        self.ads("20.00")
        e = db2_je_produkt(self.periode)
        a2 = self.zeilen(e)["A-2"]
        self.assertEqual((a2.ads_direkt, a2.ads_geschluesselt), (D("20.00"), D(0)))
        self.assertEqual(a2.db2, D("-50.00"))  # -30 - 20

    # --- geschlüsselt ---------------------------------------------------------------
    def test_kanal_topf_verteilt_auf_die_produkte_des_kanals(self):
        self.topf(kanal=self.markt)  # nur A-1 verkauft im Markt
        self.ads("50.00")
        e = db2_je_produkt(self.periode)
        z = self.zeilen(e)
        self.assertEqual(z["A-1"].ads_geschluesselt, D("50.00"))
        self.assertEqual(z["A-2"].ads_geschluesselt, D(0))
        self.assertEqual(z["A-1"].schluessel, "Nettoumsatz")

    def test_gruppe_nach_nettoumsatz_standard(self):
        gruppe = Artikelgruppe.objects.create(name="Pflege")
        Artikel.objects.filter(pk__in=[self.a1.pk, self.a2.pk]).update(gruppe=gruppe)
        self.topf(artikelgruppe=gruppe)
        self.ads("100.00")
        z = self.zeilen(db2_je_produkt(self.periode))
        self.assertEqual(z["A-1"].ads_geschluesselt, D("60.00"))  # 150 : 100
        self.assertEqual(z["A-2"].ads_geschluesselt, D("40.00"))

    def test_gruppe_nach_stueckzahl_aus_den_erloeszeilen(self):
        gruppe = Artikelgruppe.objects.create(name="Pflege")
        Artikel.objects.filter(pk__in=[self.a1.pk, self.a2.pk]).update(gruppe=gruppe)
        Datenzeile.objects.filter(artikel=self.a1, kostenart__isnull=True).update(
            menge=D(1)
        )  # 2 Zeilen = 2 Stück
        Datenzeile.objects.filter(artikel=self.a2, kostenart__isnull=True).update(
            menge=D(4)
        )
        Verteilschluessel.objects.create(
            artikelgruppe=gruppe, gueltig_ab=date(2026, 3, 1), schluessel="stueckzahl"
        )
        self.topf(artikelgruppe=gruppe)
        self.ads("90.00")
        z = self.zeilen(db2_je_produkt(self.periode))
        self.assertEqual(z["A-1"].ads_geschluesselt, D("30.00"))  # 2 : 4
        self.assertEqual(z["A-2"].ads_geschluesselt, D("60.00"))
        self.assertEqual(z["A-2"].schluessel, "Stückzahl")

    def test_schluessel_gilt_nach_dem_periodenende_noch_nicht(self):
        gruppe = Artikelgruppe.objects.create(name="Pflege")
        Artikel.objects.filter(pk__in=[self.a1.pk, self.a2.pk]).update(gruppe=gruppe)
        Verteilschluessel.objects.create(
            artikelgruppe=gruppe, gueltig_ab=date(2026, 4, 1), schluessel="klicks"
        )
        self.topf(artikelgruppe=gruppe)
        self.ads("100.00")
        z = self.zeilen(db2_je_produkt(self.periode))
        self.assertEqual(z["A-1"].schluessel, "Nettoumsatz")

    def test_db1_schluessel_warnt(self):
        gruppe = Artikelgruppe.objects.create(name="Pflege")
        Artikel.objects.filter(pk=self.a1.pk).update(gruppe=gruppe)
        Verteilschluessel.objects.create(
            artikelgruppe=gruppe, gueltig_ab=date(2026, 3, 1), schluessel="db1"
        )
        self.topf(artikelgruppe=gruppe)
        self.ads("10.00")
        e = db2_je_produkt(self.periode)
        self.assertTrue(any("verschleiert Verluste" in w for w in e.warnungen))

    # --- Firmenebene und Randfälle ---------------------------------------------------
    def test_ohne_zuordnung_landet_auf_der_firmenebene(self):
        self.ads("20.00")
        e = db2_je_produkt(self.periode)
        self.assertEqual(e.firmenebene.ads, D("20.00"))
        self.assertTrue(all(z.ads == 0 for z in e.zeilen))
        self.assertEqual(e.summe().db2, D("60.00"))  # 80 - 20

    def test_produkt_mit_ads_aber_ohne_umsatz_hat_negativen_db2(self):
        a3 = Artikel.objects.create(artikelnummer="A-3", bezeichnung="Docht")
        ItemZuordnung.objects.create(plattform=PLATTFORM, item_id="X3", artikel=a3)
        self.ads("12.50", item_id="X3")
        z = self.zeilen(db2_je_produkt(self.periode))["A-3"]
        self.assertEqual((z.nettoumsatz, z.db1, z.db2), (D(0), D(0), D("-12.50")))
        self.assertTrue(z.negativ)
        self.assertEqual(z.bezeichnung, "Docht")

    def test_nur_ads_der_periode_und_uebernommener_importe(self):
        ItemZuordnung.objects.create(plattform=PLATTFORM, item_id="X1", artikel=self.a1)
        self.ads("10.00", item_id="X1")
        self.ads("99.00", item_id="X1", datum=date(2026, 4, 1))  # nächster Monat
        self.ads("98.00", item_id="X1", datum=date(2026, 2, 28))  # voriger Monat
        alt = Import.objects.create(
            periode=self.periode,
            kanal=self.shop,
            quelle="alt",
            status=Import.Status.ZURUECKGENOMMEN,
        )
        self.ads("97.00", item_id="X1", lauf=alt)
        a1 = self.zeilen(db2_je_produkt(self.periode))["A-1"]
        self.assertEqual(a1.ads_direkt, D("10.00"))

    def test_zuordnung_gilt_ab_datum(self):
        Kampagnenzuordnung.objects.create(
            plattform=PLATTFORM,
            konto=KONTO,
            kampagne=KAMPAGNE,
            gueltig_ab=date(2026, 3, 15),
            artikel=self.a2,
        )
        self.topf(artikel=self.a1)  # gilt ab 1.1.
        self.ads("10.00", datum=date(2026, 3, 10))  # alte Zuordnung: A-1
        self.ads("20.00", datum=date(2026, 3, 20))  # neue Zuordnung: A-2
        z = self.zeilen(db2_je_produkt(self.periode))
        self.assertEqual(z["A-1"].ads_direkt, D("10.00"))
        self.assertEqual(z["A-2"].ads_direkt, D("20.00"))

    # --- Kanalfilter -----------------------------------------------------------------
    def test_kanalfilter_zeigt_nur_ads_des_kanal_topfs(self):
        ItemZuordnung.objects.create(plattform=PLATTFORM, item_id="X1", artikel=self.a1)
        self.ads("30.00", item_id="X1")
        self.topf(kanal=self.markt)
        self.ads("50.00")
        e = db2_je_produkt(self.periode, self.markt)
        z = self.zeilen(e)
        self.assertEqual([k for k in z], ["A-1"])
        self.assertEqual(
            (z["A-1"].ads_direkt, z["A-1"].ads_geschluesselt), (D(0), D("50.00"))
        )
        self.assertEqual(z["A-1"].db1, D("40.00"))

    # --- Abstimmung ----------------------------------------------------------------------
    def test_abstimmung_summe_db2_plus_firmenebene_gleich_gesamt(self):
        ItemZuordnung.objects.create(plattform=PLATTFORM, item_id="X1", artikel=self.a1)
        gruppe = Artikelgruppe.objects.create(name="Pflege")
        Artikel.objects.filter(pk__in=[self.a1.pk, self.a2.pk]).update(gruppe=gruppe)
        self.ads("30.00", item_id="X1")
        self.ads("100.00", kampagne="Gruppe")
        Kampagnenzuordnung.objects.create(
            plattform=PLATTFORM,
            konto=KONTO,
            kampagne="Gruppe",
            gueltig_ab=date(2026, 1, 1),
            artikelgruppe=gruppe,
        )
        self.ads("7.00", kampagne="Ohne")
        e = db2_je_produkt(self.periode)
        s = e.summe()
        self.assertEqual(s.ads, D("137.00"))
        self.assertEqual(s.db2, s.db1 - D("137.00"))
        self.assertEqual(s.db2, D("80.00") - D("137.00"))  # 110 - 30 = 80 DB1 gesamt
        self.assertTrue(e.abstimmung.ok, e.abstimmung.meldung)
