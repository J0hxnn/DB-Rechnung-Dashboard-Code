from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.imports.models import (
    Artikel,
    Datenzeile,
    Importzeile,
    Kanal,
    Kostenart,
)
from apps.reports.auswertung import db_je_artikel, db_je_kanal
from apps.reports.drilldown import positionen, summen
from apps.reports.tests import baue_daten

D = Decimal


class DrilldownTest(TestCase):
    def setUp(self):
        self.periode = baue_daten()
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def test_positionen_summe_gleich_ranglistenwert_je_kanal_und_spalte(self):
        for z in db_je_kanal(self.periode):
            pos = summen(positionen(self.periode, kanal_id=z.ref))
            self.assertEqual(pos, (z.erloese, z.variable_kosten, z.db), z.name)
            nur_e = summen(positionen(self.periode, kanal_id=z.ref, spalte="erloese"))
            self.assertEqual(nur_e[0], z.erloese)
            nur_k = summen(positionen(self.periode, kanal_id=z.ref, spalte="kosten"))
            self.assertEqual(nur_k[1], z.variable_kosten)

    def test_positionen_summe_gleich_ranglistenwert_je_artikel(self):
        for z in db_je_artikel(self.periode):
            self.assertEqual(
                summen(positionen(self.periode, artikel_id=z.ref)),
                (z.erloese, z.variable_kosten, z.db),
                z.name,
            )

    def test_fixkosten_und_zurueckgenommene_importe_fehlen(self):
        pos = positionen(self.periode, kanal_id=Kanal.objects.get(name="Markt B").pk)
        betraege = {p.zeile.betrag for p in pos}
        self.assertNotIn(D("999.00"), betraege)  # Fixkosten
        alle = positionen(self.periode, kanal_id=Kanal.objects.get(name="Shop A").pk)
        self.assertNotIn(D("7777.00"), {p.zeile.betrag for p in alle})  # zurückgenommen

    def test_unbekannte_spalte(self):
        with self.assertRaises(ValueError):
            positionen(self.periode, kanal_id=1, spalte="x")

    def test_rangliste_verlinkt_jede_summe(self):
        html = self.client.get(
            "/auswertung/ranglisten/?periode=2026-03"
        ).content.decode()
        shop = Kanal.objects.get(name="Shop A").pk
        for spalte in ("db", "erloese", "kosten"):
            self.assertIn(
                f"/auswertung/positionen/?periode=2026-03&amp;kanal={shop}&amp;spalte={spalte}",
                html,
            )
        a1 = Artikel.objects.get(artikelnummer="A-1").pk
        self.assertIn(f"artikel={a1}&amp;spalte=db", html)

    def test_positionsseite_zeigt_summe_und_quelle(self):
        shop = Kanal.objects.get(name="Shop A").pk
        r = self.client.get(
            f"/auswertung/positionen/?periode=2026-03&kanal={shop}&spalte=db"
        )
        html = r.content.decode()
        self.assertEqual(r.status_code, 200)
        self.assertIn("40,00 €", html)  # Shop A: Erlös 200, Kosten 160
        z = Datenzeile.objects.filter(import_lauf__quelle="test").first()
        self.assertIn(f"/auswertung/quelle/{z.pk}/", html)
        self.assertIn(f"Import {z.import_lauf_id}, Zeile {z.zeile_nr}", html)

    def test_quellseite_zeigt_import_datei_und_zeilennummer(self):
        z = Datenzeile.objects.filter(import_lauf__quelle="test").first()
        lauf = z.import_lauf
        lauf.datei_name = "verkauf_2026-03.csv"
        lauf.save()
        Importzeile.objects.create(
            import_lauf=lauf, zeile_nr=z.zeile_nr, rohwerte={"betrag": "100.00"}
        )
        html = self.client.get(f"/auswertung/quelle/{z.pk}/").content.decode()
        self.assertIn(f"Import {lauf.pk}, Zeile {z.zeile_nr}", html)
        self.assertIn("verkauf_2026-03.csv", html)
        self.assertIn("Zeile in der Datei", html)
        self.assertIn("&quot;betrag&quot;: &quot;100.00&quot;", html)

    def test_dateiname_mit_html_wird_als_text_gezeigt(self):
        z = Datenzeile.objects.filter(import_lauf__quelle="test").first()
        lauf = z.import_lauf
        lauf.datei_name = '<script>alert(1)</script>"><img src=x onerror=alert(1)>'
        lauf.save()
        html = self.client.get(f"/auswertung/quelle/{z.pk}/").content.decode()
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;script&gt;", html)

    def test_zugriff_nur_angemeldet_und_nur_get(self):
        z = Datenzeile.objects.first()
        self.assertEqual(
            self.client.post(f"/auswertung/quelle/{z.pk}/").status_code, 405
        )
        self.assertEqual(self.client.post("/auswertung/positionen/").status_code, 405)
        self.client.logout()
        self.assertEqual(
            self.client.get(f"/auswertung/quelle/{z.pk}/").status_code, 302
        )
        self.assertEqual(
            self.client.get("/auswertung/positionen/?kanal=1").status_code, 302
        )

    def test_ungueltige_parameter_404(self):
        for q in ("", "?kanal=abc", "?kanal=1&spalte=x", "?kanal=99999"):
            self.assertEqual(
                self.client.get("/auswertung/positionen/" + q).status_code, 404, q
            )
        self.assertEqual(self.client.get("/auswertung/quelle/999999/").status_code, 404)

    def test_fehlende_stufe_blockiert(self):
        Kostenart.objects.filter(name="Wareneinsatz").update(stufe="")
        shop = Kanal.objects.get(name="Shop A").pk
        html = self.client.get(
            f"/auswertung/positionen/?periode=2026-03&kanal={shop}"
        ).content.decode()
        self.assertIn("blockiert", html)

    def test_keine_inline_skripte_oder_styles(self):
        z = Datenzeile.objects.first()
        html = self.client.get(f"/auswertung/quelle/{z.pk}/").content.decode()
        self.assertNotIn("<script>", html)
        self.assertNotIn("style=", html)
