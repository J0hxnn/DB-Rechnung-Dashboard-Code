"""T-120: DB2 gesamt, Top/Flop 5 und „Ads, aber negativer DB2“ auf der KPI-Startseite."""

from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.reports.db2 import Db2Ergebnis, Db2Zeile, ads_aber_negativ, top_und_flop
from apps.reports.test_kennzahlen import periode_mit

D = Decimal


def produkt(nr, db1, ads=0, umsatz=1000):
    return Db2Zeile(nr, f"A-{nr:02d}", f"Produkt {nr}", D(umsatz), D(db1), D(ads), D(0))


def ergebnis(zeilen, ads_verfuegbar=True):
    return Db2Ergebnis(
        zeilen,
        Db2Zeile(None, "", "Firmenebene (nicht zugeordnet)", D(0), D(0), D(20), D(0)),
        ads_verfuegbar,
    )


class TopFlopTest(TestCase):
    def test_top_und_flop_nach_db2_ohne_ueberschneidung(self):
        e = ergebnis([produkt(n, db1=n * 100) for n in range(1, 13)])  # DB2 100 .. 1200
        top, flop = top_und_flop(e)
        self.assertEqual([z.artikel_id for z in top], [12, 11, 10, 9, 8])
        self.assertEqual(
            [z.artikel_id for z in flop], [1, 2, 3, 4, 5]
        )  # schlechtestes zuerst

    def test_wenige_produkte_kein_produkt_doppelt(self):
        e = ergebnis([produkt(n, db1=n * 100) for n in range(1, 8)])
        top, flop = top_und_flop(e)
        self.assertEqual([z.artikel_id for z in top], [7, 6, 5, 4, 3])
        self.assertEqual([z.artikel_id for z in flop], [1, 2])
        self.assertEqual(top_und_flop(ergebnis([])), ([], []))

    def test_db2_zaehlt_nicht_db1(self):
        # Produkt 1 hat den besten DB1, aber hohe Ads: nach DB2 nur zweitbestes
        e = ergebnis([produkt(1, db1=900, ads=500), produkt(2, db1=600)])
        top, _ = top_und_flop(e, anzahl=1)
        self.assertEqual(top[0].artikel_id, 2)

    def test_ads_aber_negativer_db2(self):
        e = ergebnis(
            [
                produkt(1, db1=100, ads=300),  # Ads, DB2 −200 -> ja
                produkt(2, db1=-50),  # negativ, aber keine Ads -> nein
                produkt(3, db1=500, ads=100),  # Ads, DB2 +400 -> nein
                produkt(4, db1=0, ads=40, umsatz=0),  # Ads ohne Umsatz, DB2 −40 -> ja
            ]
        )
        liste = ads_aber_negativ(e)
        self.assertEqual(
            [z.artikel_id for z in liste], [1, 4]
        )  # größter Verlust zuerst
        self.assertEqual([z.db2 for z in liste], [D(-200), D(-40)])


class StartseiteDb2Test(TestCase):
    def setUp(self):
        periode_mit(2026, 3, "200.00", "80.00", "50.00")
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def seite(self, erg=None):
        if erg is None:
            return self.client.get("/?periode=2026-03").content.decode()
        with mock.patch("apps.reports.views.db2_je_produkt", return_value=erg):
            return self.client.get("/?periode=2026-03").content.decode()

    def test_abschnitte_mit_werten(self):
        e = ergebnis(
            [
                produkt(1, db1=400, ads=100),
                produkt(2, db1=100, ads=300),
                produkt(3, db1=250),
            ]
        )
        html = self.seite(e)
        self.assertIn('data-db2="gesamt"', html)
        self.assertIn("DB2 gesamt", html)
        # DB1 gesamt 750, Ads gesamt 400 + 20 Firmenebene, DB2 gesamt 330
        self.assertIn("330,00 €", html)
        self.assertIn("420,00 €", html)
        self.assertIn("Top 5 nach DB2", html)
        self.assertIn("Flop 5 nach DB2", html)
        self.assertIn('data-db2="ads-negativ"', html)
        negativ = html[html.index('data-db2="ads-negativ"') :]
        self.assertIn("A-02 · Produkt 2", negativ)  # Ads 300 > DB1 100
        self.assertNotIn("A-03 · Produkt 3", negativ)  # keine Ads
        self.assertNotIn("noch nicht eingelesen", html)

    def test_db2_gesamt_stimmt_mit_der_produktseite_ueberein(self):
        e = ergebnis([produkt(1, db1=400, ads=100)])
        with mock.patch("apps.reports.views.db2_je_produkt", return_value=e):
            start = self.client.get("/?periode=2026-03").content.decode()
            produkte = self.client.get(
                "/auswertung/produkte/?periode=2026-03"
            ).content.decode()
        self.assertIn("280,00 €", start)  # 400 − 100 − 20 Firmenebene
        self.assertIn("280,00 €", produkte)  # Summenzeile

    def test_ohne_ads_daten_hinweis_und_leere_liste(self):
        html = self.seite()  # Übergangsrechnung: Ads = 0
        self.assertIn("noch nicht eingelesen", html)
        self.assertIn("Erst möglich, wenn Werbekosten eingelesen sind.", html)

    def test_kein_verlustbringer_meldung(self):
        html = self.seite(ergebnis([produkt(1, db1=400, ads=100)]))
        self.assertIn("Kein Produkt mit Werbung liegt im Minus.", html)

    def test_startseite_bleibt_ohne_login_geschuetzt(self):
        self.client.logout()
        self.assertEqual(self.client.get("/?periode=2026-03").status_code, 302)
