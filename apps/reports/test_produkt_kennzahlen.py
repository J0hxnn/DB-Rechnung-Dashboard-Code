"""T-119: TACoS, POAS, Break-even-ROAS und ROAS je Produkt in Ansicht und Export."""

import io
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from openpyxl import load_workbook

from apps.reports.db2 import Db2Ergebnis, Db2Zeile
from apps.reports.tests import baue_daten

D = Decimal
SEITE = "/auswertung/produkte/?periode=2026-03"


def ergebnis(ads_verfuegbar=True):
    return Db2Ergebnis(
        [
            # Rechenbeispiel: TACoS 10 %, POAS 4, Break-even-ROAS 2,5, ROAS 15
            Db2Zeile(1, "A-1", "Seife", D(1000), D(400), D(60), D(40), "", D(1500)),
            # Ads ohne Umsatz und ohne Conversion-Wert: Division durch 0 = n. v.
            Db2Zeile(2, "A-2", "Kerze", D(0), D(0), D(50), D(0)),
        ],
        Db2Zeile(None, "", "Firmenebene (nicht zugeordnet)", D(0), D(0), D(0), D(0)),
        ads_verfuegbar,
    )


class Produktkennzahlen(TestCase):
    def setUp(self):
        baue_daten()
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def seite(self, erg):
        with mock.patch("apps.reports.views.db2_je_produkt", return_value=erg):
            return self.client.get(SEITE).content.decode()

    def zeile(self, html, name):
        anfang = html.index(name)
        return html[anfang : html.index("</tr>", anfang)]

    def test_rechenbeispiel_in_der_ansicht(self):
        z = self.zeile(self.seite(ergebnis()), "A-1 · Seife")
        for erwartet in ("10,00 %", "4,00", "2,50", "15,00"):
            self.assertIn(erwartet, z)

    def test_division_durch_null_ergibt_nv_und_fehlender_conversion_wert_einen_strich(
        self,
    ):
        z = self.zeile(self.seite(ergebnis()), "A-2 · Kerze")
        self.assertIn(
            "n. v.", z
        )  # TACoS (Umsatz 0) und Break-even-ROAS (Marge nicht definiert)
        self.assertIn("0,00", z)  # POAS = DB1 0 / Ads 50
        self.assertTrue(z.rstrip().endswith("</td>"))
        # ROAS: keine Conversion-Werte im Import -> Strich, nicht n. v.
        self.assertIn("<td>–</td>", z)

    def test_ohne_ads_daten_nur_striche(self):
        html = self.seite(ergebnis(ads_verfuegbar=False))
        z = self.zeile(html, "A-1 · Seife")
        self.assertEqual(z.count("<td>–</td>"), 4)
        self.assertNotIn("15,00", z)

    def test_spaltenueberschriften_und_sortierung(self):
        html = self.seite(ergebnis())
        for titel in ("TACoS", "POAS", "Break-even-ROAS", "ROAS"):
            self.assertIn(titel, html)
        with mock.patch("apps.reports.views.db2_je_produkt", return_value=ergebnis()):
            auf = self.client.get(SEITE + "&sort=poas&richtung=auf").content.decode()
            ab = self.client.get(SEITE + "&sort=poas&richtung=ab").content.decode()
        self.assertLess(
            auf.index("A-2 · Kerze"), auf.index("A-1 · Seife")
        )  # POAS 0 < 4
        self.assertLess(ab.index("A-1 · Seife"), ab.index("A-2 · Kerze"))

    def test_export_mit_kennzahlen_und_leeren_zellen(self):
        with mock.patch("apps.reports.views.db2_je_produkt", return_value=ergebnis()):
            r = self.client.get(
                "/auswertung/produkte.xlsx?periode=2026-03&sort=produkt&richtung=auf"
            )
        t = [
            [c.value for c in z]
            for z in load_workbook(io.BytesIO(r.content)).active.iter_rows()
        ]
        kopf = t[0]
        spalte = {
            name: kopf.index(name)
            for name in ("TACoS in %", "POAS", "Break-even-ROAS", "ROAS")
        }
        seife, kerze = t[1], t[2]
        self.assertEqual(
            [
                D(str(seife[spalte[n]]))
                for n in ("TACoS in %", "POAS", "Break-even-ROAS", "ROAS")
            ],
            [D("10"), D("4"), D("2.5"), D("15")],
        )
        self.assertIsNone(kerze[spalte["TACoS in %"]])  # n. v. = leere Zelle
        self.assertEqual(D(str(kerze[spalte["POAS"]])), D("0"))
        self.assertIsNone(kerze[spalte["Break-even-ROAS"]])
        self.assertIsNone(kerze[spalte["ROAS"]])
        self.assertEqual(t[-1][0], "Summe")

    def test_export_ohne_ads_daten_laesst_kennzahlen_leer(self):
        with mock.patch(
            "apps.reports.views.db2_je_produkt", return_value=ergebnis(False)
        ):
            r = self.client.get("/auswertung/produkte.xlsx?periode=2026-03")
        t = [
            [c.value for c in z]
            for z in load_workbook(io.BytesIO(r.content)).active.iter_rows()
        ]
        i = t[0].index("POAS")
        self.assertTrue(all(z[i] is None for z in t[1:]))
