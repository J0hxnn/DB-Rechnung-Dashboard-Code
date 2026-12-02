"""T-124: DB2 je Produkt unter zwei Verteilschlüsseln nebeneinander."""

from datetime import UTC, date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.ads.models import AdsKostensatz, Kampagnenzuordnung, Verteilschluessel
from apps.imports.models import (
    Artikel,
    Datenzeile,
    Import,
    Kanal,
    Kostenart,
    Periode,
    Stufe,
)
from apps.reports.db2 import db2_je_produkt
from apps.reports.schluesselvergleich import SCHLUESSEL, vergleiche
from calc.ads_verteilung import Schluessel

D = Decimal
SEITE = "/auswertung/produkte/vergleich/?periode=2026-03"


class Basis(TestCase):
    """P1: Umsatz 800, 10 Stück, DB1 500. P2: Umsatz 200, 90 Stück, DB1 150. Ein Kanal-Topf mit Ads."""

    ads = "600.00"

    def setUp(self):
        self.periode = Periode.objects.create(
            jahr=2026, monat=3, beginn=date(2026, 3, 1), ende=date(2026, 3, 31)
        )
        self.kanal = Kanal.objects.create(name="Shop")
        stufe = Stufe.objects.create(
            name="DB I", reihenfolge=1, bezugsobjekt=Stufe.Bezug.ARTIKEL
        )
        var = Kostenart.objects.create(
            name="Wareneinsatz", stufe=stufe, begruendung="x"
        )
        self.p1 = Artikel.objects.create(
            artikelnummer="P1", bezeichnung="Groß", einstandspreis=D("1.0000")
        )
        self.p2 = Artikel.objects.create(
            artikelnummer="P2", bezeichnung="Klein", einstandspreis=D("1.0000")
        )
        lauf = Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle="t",
            status=Import.Status.UEBERNOMMEN,
        )
        nr = 0
        for artikel, umsatz, menge, kosten in (
            (self.p1, "800", "10", "300"),
            (self.p2, "200", "90", "50"),
        ):
            for kostenart, betrag, m in ((None, umsatz, menge), (var, kosten, None)):
                nr += 1
                Datenzeile.objects.create(
                    import_lauf=lauf,
                    zeile_nr=nr,
                    belegzeit=datetime(2026, 3, 5, tzinfo=UTC),
                    kanal=self.kanal,
                    artikel=artikel,
                    kostenart=kostenart,
                    betrag=D(betrag),
                    basis="netto",
                    menge=D(m) if m else None,
                )
        Kampagnenzuordnung.objects.create(
            plattform="g",
            konto="k",
            kampagne="K",
            gueltig_ab=date(2026, 1, 1),
            kanal=self.kanal,
        )
        ads_lauf = Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle="ads",
            status=Import.Status.UEBERNOMMEN,
        )
        AdsKostensatz.objects.create(
            datum=date(2026, 3, 5),
            plattform="g",
            konto="k",
            kampagne="K",
            klicks=1,
            impressionen=1,
            kosten_netto=D(self.ads),
            import_lauf=ads_lauf,
            zeile_nr=1,
        )


class VergleichTest(Basis):
    def test_db2_je_produkt_unter_zwei_schluesseln(self):
        v = vergleiche(self.periode, Schluessel.NETTOUMSATZ, Schluessel.STUECKZAHL)
        z = {r.name.split(" · ")[0]: r for r in v.zeilen}
        # Nettoumsatz 80:20 -> Ads 480/120; Stückzahl 10:90 -> Ads 60/540
        self.assertEqual((z["P1"].ads_a, z["P2"].ads_a), (D("480.00"), D("120.00")))
        self.assertEqual((z["P1"].ads_b, z["P2"].ads_b), (D("60.00"), D("540.00")))
        self.assertEqual((z["P1"].db2_a, z["P2"].db2_a), (D("20.00"), D("30.00")))
        self.assertEqual((z["P1"].db2_b, z["P2"].db2_b), (D("440.00"), D("-390.00")))
        self.assertEqual(z["P2"].differenz, D("-420.00"))

    def test_vorzeichenwechsel_und_sortierung_nach_unterschied(self):
        v = vergleiche(self.periode, Schluessel.NETTOUMSATZ, Schluessel.STUECKZAHL)
        self.assertEqual(
            [r.name.split(" · ")[0] for r in v.zeilen], ["P1", "P2"]
        )  # |+420| = |−420|, dann Name
        self.assertEqual(
            {r.name.split(" · ")[0]: r.kippt for r in v.zeilen},
            {"P1": False, "P2": True},
        )

    def test_summe_der_ads_bleibt_unter_jedem_schluessel_gleich(self):
        for a in Schluessel:
            e = db2_je_produkt(self.periode, vorgabe=a)
            self.assertEqual(
                sum((z.ads for z in e.zeilen), D(0)) + e.firmenebene.ads, D("600.00"), a
            )
            self.assertTrue(e.abstimmung.ok, a)

    def test_vorgabe_ueberschreibt_den_konfigurierten_schluessel(self):
        Verteilschluessel.objects.create(
            kanal=self.kanal, schluessel="stueckzahl", gueltig_ab=date(2026, 1, 1)
        )
        konfiguriert = db2_je_produkt(self.periode)
        vorgegeben = db2_je_produkt(self.periode, vorgabe=Schluessel.NETTOUMSATZ)
        self.assertEqual(
            {z.artikelnummer: z.ads_geschluesselt for z in konfiguriert.zeilen}["P2"],
            D("540.00"),
        )
        self.assertEqual(
            {z.artikelnummer: z.ads_geschluesselt for z in vorgegeben.zeilen}["P2"],
            D("120.00"),
        )

    def test_db1_als_schluessel_warnt(self):
        v = vergleiche(self.periode, Schluessel.NETTOUMSATZ, Schluessel.DB1)
        self.assertIn("Verteilschlüssel DB1: verschleiert Verluste", v.warnungen)
        self.assertEqual(
            vergleiche(
                self.periode, Schluessel.NETTOUMSATZ, Schluessel.STUECKZAHL
            ).warnungen,
            [],
        )


class VergleichSeiteTest(Basis):
    def setUp(self):
        super().setUp()
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def test_seite_zeigt_beide_schluessel_nebeneinander(self):
        html = self.client.get(SEITE + "&a=Nettoumsatz&b=Stückzahl").content.decode()
        for erwartet in (
            "DB2 (Nettoumsatz)",
            "DB2 (Stückzahl)",
            "Vorzeichen wechselt",
            "20,00 €",
            "440,00 €",
            "−390,00 €",
            "−420,00 €",
        ):
            self.assertIn(erwartet, html)

    def test_standard_ist_nettoumsatz_gegen_stueckzahl(self):
        html = self.client.get(SEITE).content.decode()
        self.assertIn("DB2 (Nettoumsatz)", html)
        self.assertIn("DB2 (Stückzahl)", html)

    def test_unbekannte_schluessel_fallen_auf_den_standard_zurueck(self):
        r = self.client.get(SEITE + "&a=%27%3B--&b=quatsch")
        self.assertEqual(r.status_code, 200)
        self.assertIn("DB2 (Stückzahl)", r.content.decode())

    def test_db1_warnung_auf_der_seite_und_alle_vier_schluessel_waehlbar(self):
        html = self.client.get(SEITE + "&a=DB1&b=Nettoumsatz").content.decode()
        self.assertIn("verschleiert Verluste", html)
        for s in SCHLUESSEL:
            self.assertIn(f'<option value="{s}"', html)

    def test_login_pflicht_und_link_aus_der_produktansicht(self):
        produkte = self.client.get(
            "/auswertung/produkte/?periode=2026-03"
        ).content.decode()
        self.assertIn("/auswertung/produkte/vergleich/?periode=2026-03", produkte)
        self.client.logout()
        r = self.client.get(SEITE)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/login/"))


class OhneAdsTest(Basis):
    ads = "0.00"

    def test_ohne_werbekosten_gleicher_db2_und_hinweis(self):
        AdsKostensatz.objects.all().delete()
        v = vergleiche(self.periode, Schluessel.NETTOUMSATZ, Schluessel.STUECKZAHL)
        self.assertTrue(all(z.differenz == 0 for z in v.zeilen))
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))
        self.assertIn(
            "keine Werbekosten eingelesen", self.client.get(SEITE).content.decode()
        )
