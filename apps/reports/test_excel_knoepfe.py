import io
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from openpyxl import load_workbook

from apps.imports.models import Kanal, Kostenart
from apps.reports.auswertung import db_je_artikel, db_je_kanal
from apps.reports.plan import plan_setzen
from apps.reports.test_kennzahlen import periode_mit
from apps.reports.tests import baue_daten

D = Decimal
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def blatt(antwort):
    return load_workbook(io.BytesIO(antwort.content)).active


def tabelle(antwort):
    return [[c.value for c in zeile] for zeile in blatt(antwort).iter_rows()]


class RanglistenExportTest(TestCase):
    def setUp(self):
        self.periode = baue_daten()
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def test_kanaele_wie_auf_der_seite_mit_summenzeile(self):
        r = self.client.get("/auswertung/ranglisten.xlsx?art=kanal&periode=2026-03")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], XLSX)
        self.assertIn("ranglisten-kanal-2026-03.xlsx", r["Content-Disposition"])
        t = tabelle(r)
        erwartet = db_je_kanal(self.periode)
        self.assertEqual(
            t[0], ["Kanal", "Nettoerlös", "Variable Kosten", "Deckungsbeitrag"]
        )
        self.assertEqual(
            [z[0] for z in t[1:-1]], [z.name for z in erwartet]
        )  # Reihenfolge der Seite
        for zeile, z in zip(t[1:-1], erwartet, strict=True):
            self.assertEqual(
                [D(str(x)) for x in zeile[1:]], [z.erloese, z.variable_kosten, z.db]
            )
        self.assertEqual(t[-1][0], "Summe")
        self.assertEqual(D(str(t[-1][3])), sum(z.db for z in erwartet))

    def test_artikel_mit_negativem_db(self):
        t = tabelle(
            self.client.get("/auswertung/ranglisten.xlsx?art=artikel&periode=2026-03")
        )
        self.assertEqual(t[0][0], "Artikel")
        self.assertEqual(
            [D(str(z[3])) for z in t[1:-1]], [z.db for z in db_je_artikel(self.periode)]
        )
        self.assertLess(t[2][3], 0)

    def test_betraege_sind_zahlenzellen_mit_geldformat(self):
        zelle = blatt(
            self.client.get("/auswertung/ranglisten.xlsx?art=kanal&periode=2026-03")
        )["B2"]
        self.assertIsInstance(zelle.value, int | float)
        self.assertIn("€", zelle.number_format)

    def test_formelzeichen_im_namen_wird_entschaerft(self):
        Kanal.objects.filter(name="Shop A").update(
            name='=HYPERLINK("http://x.invalid")'
        )
        t = tabelle(
            self.client.get("/auswertung/ranglisten.xlsx?art=kanal&periode=2026-03")
        )
        namen = [z[0] for z in t[1:-1]]
        self.assertIn('\'=HYPERLINK("http://x.invalid")', namen)
        self.assertFalse(any(str(n).startswith("=") for n in namen))

    def test_fehlerfaelle(self):
        self.assertEqual(
            self.client.get("/auswertung/ranglisten.xlsx?art=quatsch").status_code, 404
        )
        self.assertEqual(
            self.client.get("/auswertung/ranglisten.xlsx").status_code, 404
        )
        Kostenart.objects.filter(name="Wareneinsatz").update(stufe=None)
        r = self.client.get("/auswertung/ranglisten.xlsx?art=kanal&periode=2026-03")
        self.assertEqual(
            r.status_code, 409
        )  # Stufenzuordnung unvollständig: keine Zahlen
        self.assertIn("blockiert", r.content.decode())

    def test_ohne_anmeldung_login_und_knoepfe_auf_der_seite(self):
        html = self.client.get(
            "/auswertung/ranglisten/?periode=2026-03"
        ).content.decode()
        self.assertIn("/auswertung/ranglisten.xlsx?art=kanal&amp;periode=2026-03", html)
        self.assertIn(
            "/auswertung/ranglisten.xlsx?art=artikel&amp;periode=2026-03", html
        )
        self.client.logout()
        r = self.client.get("/auswertung/ranglisten.xlsx?art=kanal&periode=2026-03")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/login/"))


class KennzahlenExportTest(TestCase):
    def setUp(self):
        self.p = periode_mit(2026, 3, "200.00", "80.00", "50.00")
        periode_mit(2026, 2, "100.00", "40.00", "50.00")
        plan_setzen(self.p, "umsatz", D("250"))
        plan_setzen(self.p, "db_quote", D("0.6"))
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))
        self.r = self.client.get("/auswertung/kennzahlen.xlsx?periode=2026-03")
        self.zeilen = {z[0]: z for z in tabelle(self.r)[1:]}

    def test_kopf_und_dateiname(self):
        self.assertEqual(self.r["Content-Type"], XLSX)
        self.assertIn("kennzahlen-2026-03.xlsx", self.r["Content-Disposition"])
        self.assertEqual(
            tabelle(self.r)[0],
            ["Kennzahl", "Einheit", "Ist", "Vormonat", "Vorjahr", "Plan"],
        )

    def test_werte_gleich_rechenkern_und_quoten_in_prozent(self):
        umsatz = self.zeilen["Nettoumsatz"]
        self.assertEqual(
            (umsatz[1], D(str(umsatz[2])), D(str(umsatz[3]))), ("€", D("200"), D("100"))
        )
        self.assertIsNone(umsatz[4])  # kein Vorjahr: leere Zelle
        self.assertEqual(D(str(umsatz[5])), D("250"))
        quote = self.zeilen["DB-Quote"]
        self.assertEqual(
            (quote[1], D(str(quote[2])), D(str(quote[5]))), ("%", D("60"), D("60"))
        )
        self.assertEqual(D(str(self.zeilen["Betriebsergebnis"][2])), D("70"))

    def test_nicht_verfuegbare_werte_sind_leere_zellen(self):
        p = periode_mit(2026, 4, "0.00", "0.00", "50.00")
        r = self.client.get(f"/auswertung/kennzahlen.xlsx?periode={p}")
        quote = {z[0]: z for z in tabelle(r)[1:]}["DB-Quote"]
        self.assertIsNone(quote[2])

    def test_nicht_exakt_darstellbare_quote_bricht_nicht_ab(self):
        periode_mit(2026, 5, "300.00", "100.00", "10.00")  # DB-Quote 2/3
        r = self.client.get("/auswertung/kennzahlen.xlsx?periode=2026-05")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            D(str({z[0]: z for z in tabelle(r)[1:]}["DB-Quote"][2])), D("66.67")
        )

    def test_knopf_login_und_unbekannte_periode(self):
        html = self.client.get("/?periode=2026-03").content.decode()
        self.assertIn("/auswertung/kennzahlen.xlsx?periode=2026-03", html)
        self.assertEqual(
            self.client.get("/auswertung/kennzahlen.xlsx?periode=1999-01").status_code,
            404,
        )
        self.client.logout()
        r = self.client.get("/auswertung/kennzahlen.xlsx?periode=2026-03")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/login/"))
