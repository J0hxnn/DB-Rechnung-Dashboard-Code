from datetime import UTC, date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.imports.models import (
    Artikel,
    Datenzeile,
    Import,
    Kanal,
    Kostenart,
    Periode,
    Stufe,
)
from apps.reports.auswertung import db_je_artikel, db_je_kanal
from calc.formeln import db as db_formel

D = Decimal


def baue_daten():
    """Synthetische Daten (keine echten)."""
    periode = Periode.objects.create(
        jahr=2026, monat=3, beginn=date(2026, 3, 1), ende=date(2026, 3, 31)
    )
    shop = Kanal.objects.create(name="Shop A")
    markt = Kanal.objects.create(name="Markt B")
    a1 = Artikel.objects.create(
        artikelnummer="A-1", bezeichnung="Seife", einstandspreis=D("1.0000")
    )
    a2 = Artikel.objects.create(
        artikelnummer="A-2", bezeichnung="Kerze", einstandspreis=D("2.0000")
    )
    stufe_var = Stufe.objects.create(
        name="DB I", reihenfolge=1, bezugsobjekt=Stufe.Bezug.ARTIKEL
    )
    stufe_fix = Stufe.objects.create(
        name="DB II", reihenfolge=2, bezugsobjekt=Stufe.Bezug.FIRMA
    )
    var = Kostenart.objects.create(
        name="Wareneinsatz", stufe=stufe_var, begruendung="fällt mit dem Artikel weg"
    )
    fix = Kostenart.objects.create(
        name="Miete", stufe=stufe_fix, begruendung="fällt mit der Firma weg"
    )
    lauf = Import.objects.create(
        periode=periode, kanal=shop, quelle="test", status=Import.Status.UEBERNOMMEN
    )
    nr = iter(range(1, 100))

    def zeile(kanal, artikel, kostenart, betrag, basis="netto", satz=None, lauf=lauf):
        Datenzeile.objects.create(
            import_lauf=lauf,
            zeile_nr=next(nr),
            belegzeit=datetime(2026, 3, 5, tzinfo=UTC),
            kanal=kanal,
            artikel=artikel,
            kostenart=kostenart,
            betrag=D(betrag),
            basis=basis,
            steuersatz=satz,
        )

    zeile(shop, a1, None, "100.00")
    zeile(shop, a1, var, "30.00")
    zeile(shop, a2, None, "119.00", basis="brutto", satz=D("0.19"))  # netto 100,00
    zeile(shop, a2, var, "130.00")  # DB -30,00
    zeile(markt, a1, None, "50.00")
    zeile(markt, a1, var, "10.00")
    zeile(markt, a1, fix, "999.00")  # Fixkosten zählen nicht zum DB
    # zurückgenommener Import zählt nicht
    alt = Import.objects.create(
        periode=periode, kanal=shop, quelle="alt", status=Import.Status.ZURUECKGENOMMEN
    )
    zeile(shop, a1, None, "7777.00", lauf=alt)
    return periode


class AuswertungTest(TestCase):
    def setUp(self):
        self.periode = baue_daten()

    def test_kanaele_nach_db_sortiert_und_wie_rechenkern(self):
        zeilen = db_je_kanal(self.periode)
        self.assertEqual([z.name for z in zeilen], ["Markt B", "Shop A"])
        markt, shop = zeilen
        self.assertEqual(
            (markt.erloese, markt.variable_kosten, markt.db),
            (D("50.00"), D("10.00"), D("40.00")),
        )
        self.assertEqual(
            (shop.erloese, shop.variable_kosten), (D("200.00"), D("160.00"))
        )
        for z in zeilen:  # keine Differenz zum Rechenkern
            self.assertEqual(z.db, db_formel(z.erloese, z.variable_kosten))

    def test_artikel_nach_db_negative_markiert(self):
        zeilen = db_je_artikel(self.periode)
        self.assertEqual([z.name for z in zeilen], ["A-1 · Seife", "A-2 · Kerze"])
        self.assertEqual([z.db for z in zeilen], [D("110.00"), D("-30.00")])
        self.assertEqual([z.negativ for z in zeilen], [False, True])

    def test_summe_je_kanal_gleich_summe_je_artikel(self):
        self.assertEqual(
            sum(z.db for z in db_je_kanal(self.periode)),
            sum(z.db for z in db_je_artikel(self.periode)),
        )


class RanglistenSeiteTest(TestCase):
    def setUp(self):
        self.periode = baue_daten()
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))

    def test_seite_zeigt_werte_im_deutschen_format_und_negative_hervorgehoben(self):
        html = self.client.get(
            "/auswertung/ranglisten/?periode=2026-03"
        ).content.decode()
        self.assertIn("110,00 €", html)
        self.assertIn("−30,00 €", html)
        self.assertEqual(html.count('class="chip">negativ'), 1)
        self.assertLess(html.index("Markt B"), html.index("Shop A"))

    def test_ohne_anmeldung_login(self):
        self.client.logout()
        r = self.client.get("/auswertung/ranglisten/")
        self.assertEqual(r.status_code, 302)

    def test_fehlende_stufe_blockiert_mit_meldung(self):
        Kostenart.objects.filter(name="Wareneinsatz").update(stufe=None)
        html = self.client.get(
            "/auswertung/ranglisten/?periode=2026-03"
        ).content.decode()
        self.assertIn("blockiert", html)
        self.assertNotIn("110,00", html)

    def test_zahlen_mit_tausenderpunkt(self):
        from apps.reports.templatetags.zahlen import euro

        self.assertEqual(euro(D("1234567.5")), "1.234.567,50 €")
        self.assertEqual(euro(D("-0.01")), "−0,01 €")

    def test_jofl_pflichtteile_und_keine_inline_skripte(self):
        html = self.client.get("/auswertung/ranglisten/").content.decode()
        self.assertIn('id="modusknopf"', html)
        self.assertIn('data-modus="dunkel"', html)
        self.assertIn('data-zweck="arbeit"', html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("style=", html)
