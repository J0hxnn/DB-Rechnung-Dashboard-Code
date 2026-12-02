"""T-127: Marktplatz-Artikel mit mehreren Varianten-SKUs in der Einordnung der Ads."""

import io
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from openpyxl import load_workbook

from apps.ads.abstimmung import ads_abstimmung, buchungen_der_periode
from apps.ads.itemzuordnung import setze_zuordnung
from apps.ads.models import ItemSkus
from apps.ads.rechnung import ausgaben_der_periode, einordne_saetze
from apps.reports.db2 import db2_je_produkt

from .test_kanalbindung import Basis

D = Decimal


class VariantenEinordnungTest(Basis):
    def setUp(self) -> None:
        super().setUp()
        self.s = self.artikel("V-S")
        self.m = self.artikel("V-M")
        self.l = self.artikel("V-L")
        self.versand = self.artikel("1000")
        self.verkauf(self.otto, self.s, "100.00")
        self.verkauf(self.otto, self.m, "200.00")
        self.verkauf(self.otto, self.l, "0.00")  # kein Umsatz im Monat
        self.verkauf(self.otto, self.versand, "900.00")  # darf nie Ads bekommen
        self.verkauf(self.ay, self.s, "999.00")  # anderer Kanal zählt nicht mit
        ItemSkus.objects.create(
            plattform="Otto", marktplatz_id="55", skus=["V-S", "V-M", "V-L", "1000"]
        )

    def satz(self, kosten: str = "30.00", item: str = "55"):
        s = self.ads("Otto", kosten, self.otto)
        s.item_id = item
        s.klicks = 10
        s.conversion_wert = D("90.00")
        s.save()
        return s

    def test_verteilung_nach_nettoumsatz_im_selben_kanal_ohne_versand(self) -> None:
        self.satz("30.00")
        e = einordne_saetze(self.periode)[0]
        self.assertEqual((e.art, e.ohne_mapping), ("direkt", False))
        # 100 : 200 -> 10,00 und 20,00; V-L ohne Umsatz bekommt nichts, 1000 nie
        self.assertEqual(
            [(nr, b) for _, nr, b in e.verteilung],
            [("V-M", D("20.00")), ("V-S", D("10.00"))],
        )
        self.assertEqual(sum((b for _, _, b in e.verteilung), D(0)), D("30.00"))

    def test_largest_remainder_summe_bleibt_auf_den_cent(self) -> None:
        self.satz("10.00")  # 100 : 200 = 3,3333 / 6,6667
        e = einordne_saetze(self.periode)[0]
        self.assertEqual(sum((b for _, _, b in e.verteilung), D(0)), D("10.00"))
        self.assertEqual(
            {nr: b for _, nr, b in e.verteilung},
            {"V-S": D("3.33"), "V-M": D("6.67")},
        )

    def test_eine_buchung_je_satz_und_abstimmung_stimmt(self) -> None:
        self.satz("30.00")
        _saetze, buchungen = buchungen_der_periode(self.periode)
        self.assertEqual(len(buchungen), 1)
        self.assertEqual(
            (buchungen[0].art, buchungen[0].betrag), ("direkt", D("30.00"))
        )
        self.assertEqual(buchungen[0].ziel, "V-M, V-S (Varianten)")
        r = ads_abstimmung(self.periode)
        self.assertTrue(r.ok and r.abschlussfaehig, r.meldungen)
        self.assertEqual(r.differenz, D(0))

    def test_klicks_und_conversion_werden_mitverteilt_und_summieren_sich(self) -> None:
        self.satz("30.00")
        daten = ausgaben_der_periode(self.periode)
        self.assertEqual(sum((a.betrag for a in daten.ausgaben), D(0)), D("30.00"))
        self.assertEqual(sum((a.klicks for a in daten.ausgaben), D(0)), D(10))
        self.assertEqual(sum(daten.conversion.values(), D(0)), D("90.00"))
        self.assertTrue(all(a.artikel for a in daten.ausgaben))

    def test_produktansicht_zeigt_direkte_ads_je_variante_und_versand_bleibt_leer(
        self,
    ) -> None:
        self.satz("30.00")
        e = db2_je_produkt(self.periode)
        z = {x.artikelnummer: x for x in e.zeilen}
        self.assertEqual(
            (z["V-S"].ads_direkt, z["V-M"].ads_direkt), (D("10.00"), D("20.00"))
        )
        self.assertEqual(z["V-L"].ads, D(0))
        self.assertEqual(z["1000"].ads, D(0))
        self.assertEqual(e.firmenebene.ads, D(0))
        self.assertEqual(
            z["V-S"].conversion_wert, D("30.00")
        )  # 90,00 im Verhältnis 1:2

    def test_excel_export_bleibt_moeglich(self) -> None:
        # Regression: ein unendlicher Dezimalbruch beim Verteilen ließ den Export abstürzen
        self.satz("10.00")
        nutzer = get_user_model().objects.create_user("u", password="x")
        self.client.force_login(nutzer)
        antwort = self.client.get(
            reverse("produkte_xlsx"), {"periode": str(self.periode)}
        )
        self.assertEqual(antwort.status_code, 200)
        blatt = load_workbook(io.BytesIO(antwort.content)).active
        assert blatt is not None
        self.assertIn(
            "V-S", "\n".join(str(c.value) for r in blatt.iter_rows() for c in r)
        )

    def test_ohne_umsatz_im_kanal_wird_gleich_verteilt(self) -> None:
        ItemSkus.objects.create(
            plattform="Otto", marktplatz_id="77", skus=["V-L", "V-M"]
        )
        self.satz("10.00", item="77")
        # V-M hat Umsatz, V-L keinen: V-M bekommt alles
        e = einordne_saetze(self.periode)[0]
        self.assertEqual([(nr, b) for _, nr, b in e.verteilung], [("V-M", D("10.00"))])

    def test_nur_versand_in_der_liste_ist_nicht_verteilbar(self) -> None:
        ItemSkus.objects.create(
            plattform="Otto", marktplatz_id="88", skus=["1000", "1000"]
        )
        self.satz("5.00", item="88")
        e = einordne_saetze(self.periode)[0]
        # eine SKU: wie bisher direkt auf diesen Artikel gebucht (die Auswertung schiebt Ads auf
        # den Versand auf die Firmenebene, siehe T-130); kein Varianten-Verteilen
        self.assertEqual((e.art, e.verteilung), ("direkt", ()))

    def test_unbekannte_sku_in_der_liste_wird_ignoriert(self) -> None:
        ItemSkus.objects.create(
            plattform="Otto", marktplatz_id="99", skus=["V-S", "GIBT-ES-NICHT"]
        )
        self.satz("7.00", item="99")
        e = einordne_saetze(self.periode)[0]
        self.assertEqual((e.art, e.artikel_id, e.ziel), ("direkt", self.s.pk, "V-S"))

    def test_item_zuordnung_mit_einer_sku_bleibt_direkt_und_itemskus_hat_vorrang(
        self,
    ) -> None:
        setze_zuordnung("Otto", "55", "V-L")  # ItemSkus für 55 hat Vorrang
        self.satz("30.00")
        self.assertTrue(einordne_saetze(self.periode)[0].verteilung)
        setze_zuordnung("Otto", "66", "V-L")
        self.satz("4.00", item="66")
        zweiter = einordne_saetze(self.periode)[1]
        self.assertEqual(
            (zweiter.art, zweiter.artikel_id, zweiter.verteilung),
            ("direkt", self.l.pk, ()),
        )

    def test_drilldown_zeigt_den_anteil_der_variante(self) -> None:
        from apps.reports.ads_drilldown import drilldown

        self.satz("30.00")
        d = drilldown(self.periode, self.s)
        self.assertEqual(
            [(x.quelle, x.betrag) for x in d.direkt],
            [("Item-ID (Variante)", D("10.00"))],
        )
        self.assertEqual(
            d.direkt_summe, D("10.00")
        )  # nicht die 30,00 des ganzen Kostensatzes
        self.assertEqual(
            drilldown(self.periode, self.l).direkt, []
        )  # ohne Umsatz kein Anteil
        nutzer = get_user_model().objects.create_user("u", password="x")
        self.client.force_login(nutzer)
        seite = self.client.get(
            reverse("produkt_ads", args=[self.m.pk]), {"periode": str(self.periode)}
        )
        self.assertContains(seite, "Item-ID (Variante)")


class RandfaelleTest(Basis):
    """Randfälle aus W5s Tests (Branch t-127-einhaengen), auf die gemeinsame Einordnung übertragen."""

    def setUp(self) -> None:
        super().setUp()
        self.s = self.artikel("V-S")
        self.m = self.artikel("V-M")
        self.l = self.artikel("V-L")

    def liste(self, *skus: str, item: str = "7") -> None:
        ItemSkus.objects.create(plattform="Otto", marktplatz_id=item, skus=list(skus))

    def satz(self, kosten: str, item: str = "7"):
        s = self.ads("Otto", kosten, self.otto)
        s.item_id = item
        s.save()
        return s

    def verteilt(self) -> dict[str, Decimal]:
        e = einordne_saetze(self.periode)[0]
        return {nr: b for _, nr, b in e.verteilung}

    def test_ohne_umsatz_gleich_und_der_rest_cent_geht_an_die_sku_aufsteigend(
        self,
    ) -> None:
        self.liste("V-S", "V-M", "V-L")
        self.satz("10.00")
        self.assertEqual(
            self.verteilt(), {"V-L": D("3.34"), "V-M": D("3.33"), "V-S": D("3.33")}
        )

    def test_nur_der_umsatz_im_selben_kanal_zaehlt(self) -> None:
        self.liste("V-S", "V-M")
        self.verkauf(self.otto, self.s, "300.00")
        self.verkauf(self.otto, self.m, "100.00")
        self.verkauf(self.ay, self.s, "9999.00")  # anderer Kanal: ohne Einfluss
        self.satz("100.00")
        self.assertEqual(self.verteilt(), {"V-S": D("75.00"), "V-M": D("25.00")})

    def test_liste_nur_aus_unbekannten_skus_geht_wie_ohne_mapping_weiter(self) -> None:
        self.liste("UNBEKANNT-1", "UNBEKANNT-2")
        self.satz("12.00")
        e = einordne_saetze(self.periode)[0]
        self.assertEqual(
            (e.verteilung, e.ohne_mapping), ((), True)
        )  # Rückfall im Kanal Otto

    def test_satz_ohne_id_und_mit_unbekannter_id_haben_keine_variantenverteilung(
        self,
    ) -> None:
        self.liste("V-S", "V-M")
        self.ads("Otto", "5.00", self.otto)  # ohne item_id
        self.satz("6.00", item="gibt-es-nicht")
        e = einordne_saetze(self.periode)
        self.assertEqual([x.verteilung for x in e], [(), ()])
        self.assertEqual(sum((x.satz.kosten_netto for x in e), D(0)), D("11.00"))

    def test_abstimmung_mit_krummen_betraegen_differenz_null(self) -> None:
        self.liste("V-S", "V-M", "V-L")
        self.verkauf(self.otto, self.s, "100.00")
        self.verkauf(self.otto, self.m, "100.00")
        self.verkauf(self.otto, self.l, "100.00")
        self.satz("0.07")
        self.satz("33.33")
        r = ads_abstimmung(self.periode)
        self.assertEqual(r.differenz, D(0))
        self.assertEqual((r.doppelt, r.nicht_verteilt, r.unbekannt), ([], [], []))
        self.assertTrue(r.abschlussfaehig)
        verteilung = db2_je_produkt(self.periode)
        self.assertEqual(
            sum((z.ads_direkt for z in verteilung.zeilen), D(0))
            + verteilung.firmenebene.ads,
            D("33.40"),
        )

    def test_kosten_null_bricht_nichts(self) -> None:
        self.liste("V-S", "V-M")
        self.verkauf(self.otto, self.s, "100.00")
        self.satz("0.00")
        e = einordne_saetze(self.periode)  # kein Fehler, nichts Falsches verbucht
        self.assertEqual(e[0].verteilung, ())
        self.assertEqual(sum((x.satz.kosten_netto for x in e), D(0)), D(0))
