"""T-119 (Ergänzung): Plattform-ROAS und -Umsatz nur als Information, nie verrechnet."""

import io
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from openpyxl import load_workbook

from apps.ads.models import AdsKostensatz, ItemZuordnung
from apps.ads.rechnung import ausgaben_der_periode
from apps.imports.models import Artikel, Import
from apps.reports.db2 import db2_je_produkt
from apps.reports.tests import baue_daten

D = Decimal
SEITE = "/auswertung/produkte/?periode=2026-03"


class PlattformRoasTest(TestCase):
    def setUp(self):
        self.periode = baue_daten()
        self.a1 = Artikel.objects.get(artikelnummer="A-1")
        ItemZuordnung.objects.create(plattform="otto", item_id="OT-1", artikel=self.a1)
        self.lauf = Import.objects.create(
            periode=self.periode,
            kanal=self.a1.zeilen.first().kanal,
            quelle="ads",
            status=Import.Status.UEBERNOMMEN,
        )
        self.nr = 0
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def satz(self, kosten, umsatz=None, roas=None, conversion=None, tag=5):
        self.nr += 1
        return AdsKostensatz.objects.create(
            datum=date(2026, 3, tag),
            plattform="otto",
            konto="k",
            kampagne=f"K{self.nr}",
            item_id="OT-1",
            klicks=10,
            impressionen=100,
            conversion_wert=conversion,
            kosten_netto=D(kosten),
            plattform_umsatz=umsatz,
            plattform_roas=roas,
            import_lauf=self.lauf,
            zeile_nr=self.nr,
        )

    def zeile(self):
        return {z.artikelnummer: z for z in db2_je_produkt(self.periode).zeilen}["A-1"]

    def test_felder_sind_optional(self):
        s = self.satz("50.00")
        s.refresh_from_db()
        self.assertIsNone(s.plattform_umsatz)
        self.assertIsNone(s.plattform_roas)
        z = self.zeile()
        self.assertIsNone(z.plattform_umsatz)
        self.assertIsNone(z.plattform_roas)

    def test_umsatz_summiert_roas_gewichtet_nach_kosten(self):
        self.satz("100.00", umsatz=D("400.00"), roas=D("4.0"))
        self.satz("300.00", umsatz=D("600.00"), roas=D("2.0"))
        self.satz("50.00")  # ohne Plattformwerte: zählt weder im Umsatz noch im ROAS
        z = self.zeile()
        self.assertEqual(z.plattform_umsatz, D("1000.00"))
        self.assertEqual(z.plattform_roas, D("2.5"))  # (4×100 + 2×300) / 400

    def test_wird_nicht_verrechnet(self):
        self.satz("100.00", conversion=D("300.00"))
        ohne = self.zeile()
        AdsKostensatz.objects.all().update(
            plattform_umsatz=D("9999.00"), plattform_roas=D("99.0")
        )
        mit = self.zeile()
        for feld in (
            "ads",
            "db1",
            "db2",
            "nettoumsatz",
            "tacos",
            "poas",
            "break_even_roas",
            "roas",
            "db2_marge",
        ):
            self.assertEqual(getattr(mit, feld), getattr(ohne, feld), feld)
        self.assertEqual(mit.roas, D("3"))  # eigener ROAS aus Conversion-Wert / Ads
        self.assertEqual(mit.plattform_roas, D("99.0"))  # Info steht daneben

    def test_ads_daten_enthalten_info_ohne_die_ausgaben_zu_aendern(self):
        self.satz("100.00", umsatz=D("400.00"), roas=D("4.0"))
        daten = ausgaben_der_periode(self.periode)
        self.assertEqual([a.betrag for a in daten.ausgaben], [D("100.00")])
        self.assertEqual(daten.plattform[str(self.a1.pk)].roas, D("4.0"))

    def test_seite_zeigt_plattform_roas_als_info_neben_dem_eigenen_roas(self):
        self.satz("100.00", umsatz=D("400.00"), roas=D("4.5"), conversion=D("300.00"))
        html = self.client.get(SEITE).content.decode()
        self.assertIn("Plattform-ROAS (Info)", html)
        self.assertIn("nicht verrechnet", html)
        zeile = html[html.index("A-1 · Seife") :]
        zeile = zeile[: zeile.index("</tr>")]
        self.assertIn('<td class="info">4,50</td>', zeile)
        self.assertIn("3,00", zeile)  # eigener ROAS: 300 / 100

    def test_seite_ohne_plattformwerte_zeigt_strich(self):
        self.satz("100.00")
        html = self.client.get(SEITE).content.decode()
        zeile = html[html.index("A-1 · Seife") :]
        zeile = zeile[: zeile.index("</tr>")]
        self.assertIn('<td class="info">–</td>', zeile)

    def test_excel_enthaelt_beide_infospalten(self):
        self.satz("100.00", umsatz=D("400.00"), roas=D("4.5"))
        r = self.client.get(
            "/auswertung/produkte.xlsx?periode=2026-03&sort=produkt&richtung=auf"
        )
        t = [
            [c.value for c in z]
            for z in load_workbook(io.BytesIO(r.content)).active.iter_rows()
        ]
        i, j = (
            t[0].index("Plattform-Umsatz (Info)"),
            t[0].index("Plattform-ROAS (Info)"),
        )
        seife = next(z for z in t if z[0] == "A-1 · Seife")
        self.assertEqual((D(str(seife[i])), D(str(seife[j]))), (D("400"), D("4.5")))
        kerze = next(z for z in t if z[0] == "A-2 · Kerze")
        self.assertIsNone(kerze[i])
        self.assertIsNone(kerze[j])
