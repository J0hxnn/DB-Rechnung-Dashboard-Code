import io
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from openpyxl import load_workbook

from apps.imports.models import Kanal, Kostenart
from apps.reports.db2 import Db2Ergebnis, Db2Zeile, db2_je_produkt
from apps.reports.tests import baue_daten
from calc.formeln import NV

D = Decimal
SEITE = "/auswertung/produkte/?periode=2026-03"


def tabelle(antwort):
    mappe = load_workbook(io.BytesIO(antwort.content))
    return [[c.value for c in z] for z in mappe.active.iter_rows()]


def daten(t):
    """Datenzeilen zwischen Kopf und Summenzeile (darunter folgen Hinweise und Abstimmung)."""
    ende = next(i for i, z in enumerate(t) if z[0] == "Summe")
    return t[1:ende]


class Db2ZeileTest(TestCase):
    def test_kennzahlen_aus_dem_rechenbeispiel(self):
        z = Db2Zeile(
            1,
            "A-1",
            "Seife",
            D(1000),
            D(400),
            D(60),
            D(40),
            "Nettoumsatz im Kanal",
            D(1500),
        )
        self.assertEqual((z.ads, z.db2), (D(100), D(300)))
        self.assertEqual((z.db1_marge, z.db2_marge), (D("0.4"), D("0.3")))
        self.assertEqual(
            (z.tacos, z.poas, z.break_even_roas, z.roas),
            (D("0.1"), D(4), D("2.5"), D(15)),
        )
        self.assertEqual(z.name, "A-1 · Seife")
        self.assertFalse(z.negativ)

    def test_ads_ohne_umsatz_negativer_db2_und_nv_marge(self):
        z = Db2Zeile(2, "A-2", "Kerze", D(0), D(0), D(50), D(0))
        self.assertEqual(z.db2, D(-50))
        self.assertTrue(z.negativ)
        self.assertIs(z.db2_marge, NV)
        self.assertIs(z.roas, NV)  # kein Conversion-Wert im Import

    def test_summe_nimmt_die_firmenebene_mit(self):
        e = Db2Ergebnis(
            [Db2Zeile(1, "A", "x", D(100), D(40), D(10), D(0))],
            Db2Zeile(None, "", "Firma", D(0), D(0), D(5), D(0)),
            True,
        )
        s = e.summe()
        self.assertEqual(
            (s.nettoumsatz, s.db1, s.ads, s.db2), (D(100), D(40), D(15), D(25))
        )
        self.assertEqual(s.db2_marge, D("0.25"))  # Marge aus Summen


class UebergangsrechnungTest(TestCase):
    def setUp(self):
        self.periode = baue_daten()

    def test_db1_je_artikel_wie_rangliste_und_ads_null(self):
        e = db2_je_produkt(self.periode)
        self.assertFalse(e.ads_verfuegbar)
        werte = {
            z.artikelnummer: (z.nettoumsatz, z.db1, z.ads, z.db2) for z in e.zeilen
        }
        self.assertEqual(werte["A-1"], (D("150.00"), D("110.00"), D(0), D("110.00")))
        self.assertEqual(werte["A-2"], (D("100.00"), D("-30.00"), D(0), D("-30.00")))
        self.assertEqual(e.firmenebene.ads, D(0))

    def test_kanalfilter(self):
        markt = Kanal.objects.get(name="Markt B")
        e = db2_je_produkt(self.periode, markt)
        self.assertEqual(
            [(z.artikelnummer, z.nettoumsatz, z.db1) for z in e.zeilen],
            [("A-1", D("50.00"), D("40.00"))],
        )


class ProduktseiteTest(TestCase):
    def setUp(self):
        self.periode = baue_daten()
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def test_spalten_werte_und_standardsortierung(self):
        html = self.client.get(SEITE).content.decode()
        for titel in (
            "Nettoumsatz",
            "DB1-Marge",
            "Ads direkt",
            "Ads geschlüsselt",
            "DB2 (nach Ads)",
            "DB2-Marge",
            "Verteilschlüssel",
        ):
            self.assertIn(titel, html)
        self.assertIn("110,00 €", html)
        self.assertIn("73,33 %", html)  # 110 / 150
        self.assertIn("−30,00 %", html)
        self.assertIn("DB2 negativ", html)
        self.assertLess(
            html.index("A-1 · Seife"), html.index("A-2 · Kerze")
        )  # DB2 absteigend
        self.assertIn("noch nicht eingelesen", html)  # Hinweis, solange Ads fehlen
        self.assertIn("Summe (inkl. Firmenebene)", html)
        self.assertIn("80,00 €", html)  # Summe DB1 = 110 − 30

    def test_sortierung_und_richtung(self):
        auf = self.client.get(SEITE + "&sort=db2&richtung=auf").content.decode()
        self.assertLess(auf.index("A-2 · Kerze"), auf.index("A-1 · Seife"))
        nach_produkt = self.client.get(
            SEITE + "&sort=produkt&richtung=auf"
        ).content.decode()
        self.assertLess(
            nach_produkt.index("A-1 · Seife"), nach_produkt.index("A-2 · Kerze")
        )
        unsinn = self.client.get(SEITE + "&sort=%27%3B--&richtung=quatsch")
        self.assertEqual(
            unsinn.status_code, 200
        )  # unbekannte Sortierung fällt auf den Standard zurück

    def test_kanalfilter(self):
        markt = Kanal.objects.get(name="Markt B")
        html = self.client.get(f"{SEITE}&kanal={markt.pk}").content.decode()
        self.assertIn("50,00 €", html)
        self.assertNotIn("A-2 · Kerze", html)
        self.assertIn("Markt B", html)

    def test_ads_werte_werden_angezeigt_nicht_verteilt_und_ohne_umsatz(self):
        ergebnis = Db2Ergebnis(
            [
                Db2Zeile(
                    1,
                    "A-1",
                    "Seife",
                    D(1000),
                    D(400),
                    D(60),
                    D(40),
                    "Nettoumsatz im Kanal",
                ),
                Db2Zeile(2, "A-2", "Kerze", D(0), D(0), D(50), D(0)),
            ],
            Db2Zeile(
                None, "", "Firmenebene (nicht zugeordnet)", D(0), D(0), D(0), D(0)
            ),
            True,
        )
        with mock.patch("apps.reports.views.db2_je_produkt", return_value=ergebnis):
            html = self.client.get(SEITE).content.decode()
        self.assertNotIn("noch nicht eingelesen", html)
        self.assertIn("300,00 €", html)  # DB2 Seife
        self.assertIn("30,00 %", html)  # DB2-Marge Seife
        self.assertIn("Nettoumsatz im Kanal", html)
        self.assertIn("−50,00 €", html)  # Ads ohne Umsatz: negativer DB2
        self.assertIn("n. v.", html)  # DB2-Marge ohne Umsatz

    def test_stufenfehler_blockiert(self):
        Kostenart.objects.filter(name="Wareneinsatz").update(stufe=None)
        html = self.client.get(SEITE).content.decode()
        self.assertIn("blockiert", html)
        self.assertNotIn("110,00 €", html)

    def test_ohne_anmeldung_login(self):
        self.client.logout()
        for pfad in (SEITE, "/auswertung/produkte.xlsx?periode=2026-03"):
            r = self.client.get(pfad)
            self.assertEqual(r.status_code, 302, pfad)
            self.assertTrue(r["Location"].startswith("/login/"))


class ProdukteExcelTest(TestCase):
    def setUp(self):
        self.periode = baue_daten()
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def test_export_wie_die_seite_mit_summe_und_schluessel(self):
        r = self.client.get("/auswertung/produkte.xlsx?periode=2026-03")
        self.assertEqual(r.status_code, 200)
        self.assertIn("produkte-2026-03.xlsx", r["Content-Disposition"])
        t = tabelle(r)
        self.assertEqual(
            t[0],
            [
                "Produkt",
                "Nettoumsatz",
                "DB1",
                "DB1-Marge in %",
                "Ads direkt",
                "Ads geschlüsselt",
                "DB2 (nach Ads)",
                "DB2-Marge in %",
                "TACoS in %",
                "POAS",
                "Break-even-ROAS",
                "ROAS",
                "Plattform-Umsatz (Info)",
                "Plattform-ROAS (Info)",
                "Verteilschlüssel",
            ],
        )
        self.assertEqual(
            [z[0] for z in daten(t)], ["A-1 · Seife", "A-2 · Kerze"]
        )  # DB2 absteigend wie die Seite
        self.assertEqual([D(str(z[6])) for z in daten(t)], [D("110"), D("-30")])
        self.assertEqual(D(str(t[1][3])), D("73.33"))
        self.assertEqual(t[1][14], "direkt")
        summe = next(z for z in t if z[0] == "Summe")
        self.assertEqual(summe[0], "Summe")
        self.assertEqual(
            (D(str(summe[1])), D(str(summe[2])), D(str(summe[6]))),
            (D("250"), D("80"), D("80")),
        )
        self.assertEqual(
            D(str(summe[3])), D("32")
        )  # Marge aus den Summen (80 / 250), nicht Summe der Margen

    def test_sortierung_und_kanal_gelten_im_export(self):
        r = self.client.get(
            "/auswertung/produkte.xlsx?periode=2026-03&sort=db2&richtung=auf"
        )
        self.assertEqual(
            [z[0] for z in daten(tabelle(r))], ["A-2 · Kerze", "A-1 · Seife"]
        )
        markt = Kanal.objects.get(name="Markt B")
        r = self.client.get(
            f"/auswertung/produkte.xlsx?periode=2026-03&kanal={markt.pk}"
        )
        self.assertEqual([z[0] for z in daten(tabelle(r))], ["A-1 · Seife"])

    def test_fehlerfaelle(self):
        self.assertEqual(
            self.client.get("/auswertung/produkte.xlsx?periode=1999-01").status_code,
            404,
        )
        Kostenart.objects.filter(name="Wareneinsatz").update(stufe=None)
        self.assertEqual(
            self.client.get("/auswertung/produkte.xlsx?periode=2026-03").status_code,
            409,
        )
