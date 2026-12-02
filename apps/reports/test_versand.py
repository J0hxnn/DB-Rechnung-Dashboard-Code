"""Artikel 1000 ist Versand, kein Produkt (Produktansicht, Top/Flop, Export)."""

import io
from datetime import UTC, date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from openpyxl import load_workbook

from apps.imports.models import (
    Artikel,
    Datenzeile,
    Import,
    Kanal,
    Kostenart,
    Periode,
    Stufe,
)
from apps.reports.db2 import (
    Db2Ergebnis,
    Db2Zeile,
    ads_aber_negativ,
    db2_je_produkt,
    top_und_flop,
)

D = Decimal


class VersandTest(TestCase):
    def setUp(self):
        self.periode = Periode.objects.create(
            jahr=2026, monat=3, beginn=date(2026, 3, 1), ende=date(2026, 3, 31)
        )
        kanal = Kanal.objects.create(name="Shop")
        stufe = Stufe.objects.create(
            name="DB I", reihenfolge=1, bezugsobjekt=Stufe.Bezug.ARTIKEL
        )
        var = Kostenart.objects.create(
            name="Wareneinsatz", stufe=stufe, begruendung="x"
        )
        lauf = Import.objects.create(
            periode=self.periode,
            kanal=kanal,
            quelle="t",
            status=Import.Status.UEBERNOMMEN,
        )
        nr = 0
        for nummer, bez, umsatz, kosten in (
            ("A-1", "Seife", "100", "40"),
            ("1000", "Versandkosten", "30", "35"),
        ):
            artikel = Artikel.objects.create(
                artikelnummer=nummer, bezeichnung=bez, einstandspreis=D("1.0000")
            )
            for kostenart, betrag in ((None, umsatz), (var, kosten)):
                nr += 1
                Datenzeile.objects.create(
                    import_lauf=lauf,
                    zeile_nr=nr,
                    belegzeit=datetime(2026, 3, 5, tzinfo=UTC),
                    kanal=kanal,
                    artikel=artikel,
                    kostenart=kostenart,
                    betrag=D(betrag),
                    basis="netto",
                )

    def test_name_und_kennzeichen(self):
        z = {z.artikelnummer: z for z in db2_je_produkt(self.periode).zeilen}
        self.assertTrue(z["1000"].ist_versand)
        self.assertEqual(z["1000"].name, "Versand (Artikel 1000)")
        self.assertFalse(z["A-1"].ist_versand)
        self.assertEqual(z["A-1"].name, "A-1 · Seife")

    def test_versand_ist_nicht_in_top_flop_und_nicht_in_ads_aber_negativ(self):
        e = Db2Ergebnis(
            [
                Db2Zeile(1, "A-1", "Seife", D(100), D(60)),
                Db2Zeile(2, "1000", "Versandkosten", D(30), D(-5), D(10), D(0)),
            ],
            Db2Zeile(None, "", "Firma", D(0), D(0)),
            True,
        )
        top, flop = top_und_flop(e)
        self.assertEqual([z.artikelnummer for z in top], ["A-1"])
        self.assertEqual(flop, [])
        self.assertEqual(ads_aber_negativ(e), [])

    def test_versand_bleibt_in_der_summe(self):
        e = db2_je_produkt(self.periode)
        self.assertEqual(
            e.summe().nettoumsatz, D("130.00")
        )  # Erlös des Versands zählt mit
        self.assertEqual(e.summe().db1, D("55.00"))  # 60 + (−5)

    def test_produktseite_und_export_weisen_versand_aus(self):
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))
        html = self.client.get("/auswertung/produkte/?periode=2026-03").content.decode()
        self.assertIn("Versand (Artikel 1000)", html)
        self.assertIn('<span class="chip">Versand</span>', html)
        self.assertNotIn("1000 · Versandkosten", html)
        r = self.client.get("/auswertung/produkte.xlsx?periode=2026-03")
        namen = [
            z[0].value for z in load_workbook(io.BytesIO(r.content)).active.iter_rows()
        ]
        self.assertIn("Versand (Artikel 1000)", namen)

    def test_startseite_zeigt_versand_nicht_als_flop_produkt(self):
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))
        html = self.client.get("/?periode=2026-03").content.decode()
        flop = html[
            html.index('data-db2="flop"') : html.index('data-db2="ads-negativ"')
        ]
        self.assertNotIn("Versand", flop)
