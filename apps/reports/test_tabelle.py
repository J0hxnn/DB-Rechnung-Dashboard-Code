import io
from datetime import UTC, date, datetime
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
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
from apps.reports import tabelle as modul
from apps.reports.tabelle import baue_tabelle
from apps.reports.tests import baue_daten
from calc.stufen import StufenFehler, db_je_stufe

D = Decimal


def zeile_von(t, name_beginnt):
    return next(z for z in t.zeilen if str(z["zeile"]).startswith(name_beginnt))


class TabellenWerte(TestCase):
    def setUp(self):
        self.periode = baue_daten()

    def test_werte_je_artikel_und_stufe(self):
        t = baue_tabelle([self.periode])
        a1, a2 = zeile_von(t, "A-1"), zeile_von(t, "A-2")
        self.assertEqual(a1["erloese"], D("150.00"))
        self.assertEqual(a1["kosten:DB I"], D("40.00"))
        self.assertEqual(a1["db:DB I"], D("110.00"))
        self.assertEqual(a1["kosten:DB II"], D("999.00"))
        self.assertEqual(a1["db:DB II"], D("-889.00"))
        self.assertEqual(a2["erloese"], D("100.00"))  # brutto 119 / 1,19
        self.assertEqual(a2["db:DB I"], D("-30.00"))

    def test_werte_stimmen_mit_dem_rechenkern(self):
        t = baue_tabelle([self.periode])
        kern = db_je_stufe(
            D("250.00"),
            {"Wareneinsatz": D("170.00"), "Miete": D("999.00")},
            {"Wareneinsatz": "DB I", "Miete": "DB II"},
            ["DB I", "DB II"],
        )
        for stufe in kern:
            self.assertEqual(t.summe[f"kosten:{stufe.stufe}"], stufe.kosten)
            self.assertEqual(t.summe[f"db:{stufe.stufe}"], stufe.db)

    def test_summenzeile_ist_die_summe_der_zeilen(self):
        t = baue_tabelle([self.periode])
        for s in t.spalten:
            if s.art == "text":
                continue
            self.assertEqual(
                t.summe[s.key], sum((z[s.key] for z in t.zeilen), D(0)), s.key
            )
        self.assertEqual(t.summe["erloese"], D("250.00"))

    def test_zurueckgenommener_import_zaehlt_nicht(self):
        t = baue_tabelle([self.periode])
        self.assertNotIn(D("7777.00"), [z["erloese"] for z in t.zeilen])

    def test_zeile_ohne_artikel_bleibt_in_der_summe(self):
        kanal = Kanal.objects.get(name="Shop A")
        lauf = Import.objects.filter(status=Import.Status.UEBERNOMMEN).first()
        kosten = Kostenart.objects.get(name="Miete")
        Datenzeile.objects.create(
            import_lauf=lauf,
            zeile_nr=500,
            belegzeit=datetime(2026, 3, 9, tzinfo=UTC),
            kanal=kanal,
            artikel=None,
            kostenart=kosten,
            betrag=D("10.00"),
            basis="netto",
        )
        t = baue_tabelle([self.periode])
        self.assertEqual(zeile_von(t, "(ohne Artikel)")["kosten:DB II"], D("10.00"))
        self.assertEqual(t.summe["kosten:DB II"], D("1009.00"))

    def test_nach_kanal_statt_artikel(self):
        t = baue_tabelle([self.periode], zeilen_nach="kanal")
        self.assertEqual(sorted(z["zeile"] for z in t.zeilen), ["Markt B", "Shop A"])
        self.assertEqual(t.spalten[0].titel, "Kanal")

    def test_fehlende_stufenzuordnung_blockiert(self):
        Kostenart.objects.filter(name="Miete").update(stufe=None)
        with self.assertRaises(StufenFehler):
            baue_tabelle([self.periode])


class Filter(TestCase):
    def setUp(self):
        self.periode = baue_daten()

    def test_filter_kanal(self):
        markt = Kanal.objects.get(name="Markt B")
        t = baue_tabelle([self.periode], kanal_id=markt.pk)
        self.assertEqual([z["zeile"] for z in t.zeilen], ["A-1 · Seife"])
        self.assertEqual(t.summe["erloese"], D("50.00"))

    def test_filter_artikel_nach_nummer_und_bezeichnung(self):
        self.assertEqual(
            [z["zeile"] for z in baue_tabelle([self.periode], artikel="a-2").zeilen],
            ["A-2 · Kerze"],
        )
        self.assertEqual(
            [z["zeile"] for z in baue_tabelle([self.periode], artikel="seife").zeilen],
            ["A-1 · Seife"],
        )

    def test_zeitraum_ueber_mehrere_perioden(self):
        april = Periode.objects.create(
            jahr=2026, monat=4, beginn=date(2026, 4, 1), ende=date(2026, 4, 30)
        )
        lauf = Import.objects.create(
            periode=april,
            kanal=Kanal.objects.first(),
            quelle="apr",
            status=Import.Status.UEBERNOMMEN,
        )
        Datenzeile.objects.create(
            import_lauf=lauf,
            zeile_nr=1,
            belegzeit=datetime(2026, 4, 2, tzinfo=UTC),
            kanal=Kanal.objects.first(),
            artikel=Artikel.objects.get(artikelnummer="A-1"),
            betrag=D("11.00"),
            basis="netto",
        )
        nur_maerz = baue_tabelle([self.periode])
        beide = baue_tabelle([self.periode, april])
        self.assertEqual(
            beide.summe["erloese"], nur_maerz.summe["erloese"] + D("11.00")
        )

    def test_sortierung(self):
        auf = baue_tabelle([self.periode], sortierung="erloese")
        ab = baue_tabelle([self.periode], sortierung="erloese", absteigend=True)
        self.assertEqual(
            [z["zeile"] for z in auf.zeilen], [z["zeile"] for z in reversed(ab.zeilen)]
        )
        self.assertEqual(ab.zeilen[0]["zeile"], "A-1 · Seife")

    def test_unbekannte_sortierspalte_faellt_auf_zeile_zurueck(self):
        t = baue_tabelle([self.periode], sortierung="gibt-es-nicht")
        self.assertEqual([z["zeile"] for z in t.zeilen], ["A-1 · Seife", "A-2 · Kerze"])


class Einstellungen(TestCase):
    """Spaltenreihenfolge und Beschriftung lassen sich an einer Stelle ändern."""

    def setUp(self):
        self.periode = baue_daten()

    def test_spaltenreihenfolge(self):
        with mock.patch.object(
            modul, "SPALTEN", ("zeile", "erloese", "stufen", "menge")
        ):
            t = baue_tabelle([self.periode])
        self.assertEqual([s.key for s in t.spalten][:2], ["zeile", "erloese"])
        self.assertEqual(t.spalten[-1].key, "menge")
        self.assertEqual(len(t.als_listen()[0]), len(t.spalten))

    def test_beschriftung(self):
        neu = {
            **modul.BESCHRIFTUNG,
            "erloese": "Umsatz",
            "db": "DB {stufe} (Cent genau)",
        }
        with mock.patch.object(modul, "BESCHRIFTUNG", neu):
            t = baue_tabelle([self.periode])
        titel = [s.titel for s in t.spalten]
        self.assertIn("Umsatz", titel)
        self.assertIn("DB DB I (Cent genau)", titel)

    def test_stufenspalten_reihenfolge(self):
        with mock.patch.object(modul, "STUFEN_SPALTEN", ("db", "kosten")):
            t = baue_tabelle([self.periode])
        keys = [s.key for s in t.spalten]
        self.assertLess(keys.index("db:DB I"), keys.index("kosten:DB I"))

    def test_unbekannte_spaltengruppe(self):
        with self.assertRaises(ValueError):
            baue_tabelle([self.periode], spalten=("zeile", "quatsch"))


class Oberflaeche(TestCase):
    def setUp(self):
        self.periode = baue_daten()
        self.nutzer = get_user_model().objects.create_user("u", password="x")
        self.client.force_login(self.nutzer)

    def test_login_pflicht(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("tabelle")).status_code, 302)
        self.assertEqual(self.client.get(reverse("tabelle_export")).status_code, 302)

    def test_nur_lesen(self):
        self.assertEqual(self.client.post(reverse("tabelle")).status_code, 405)
        self.assertEqual(self.client.post(reverse("tabelle_export")).status_code, 405)

    def test_anzeige_mit_euroformat_summenzeile_und_kopf(self):
        r = self.client.get(reverse("tabelle"))
        self.assertContains(r, "A-1 · Seife")
        self.assertContains(r, "150,00 €")
        self.assertContains(r, "−889,00 €")
        self.assertContains(r, "<tfoot>")
        self.assertContains(r, "Summe")
        self.assertContains(r, "Erlöse netto")
        self.assertContains(r, "DB nach DB I")
        self.assertContains(r, "tabelle.css")

    def test_filter_ueber_die_oberflaeche(self):
        markt = Kanal.objects.get(name="Markt B")
        r = self.client.get(reverse("tabelle"), {"kanal": markt.pk})
        self.assertContains(r, "A-1 · Seife")
        self.assertNotContains(r, "A-2 · Kerze")

    def test_ungueltige_parameter_brechen_nicht(self):
        r = self.client.get(
            reverse("tabelle"),
            {"von": "x", "bis": "y", "kanal": "abc", "sort": "'; --"},
        )
        self.assertEqual(r.status_code, 200)

    def test_stufenfehler_wird_angezeigt(self):
        Kostenart.objects.filter(name="Miete").update(stufe=None)
        r = self.client.get(reverse("tabelle"))
        self.assertContains(r, "blockiert")
        self.assertNotContains(r, "<tfoot>")

    def test_artikelname_wird_escaped(self):
        Artikel.objects.filter(artikelnummer="A-1").update(
            bezeichnung="<script>alert(1)</script>"
        )
        r = self.client.get(reverse("tabelle"))
        self.assertNotContains(r, "<script>alert(1)</script>")
        self.assertContains(r, "&lt;script&gt;")

    def test_excel_export(self):
        r = self.client.get(reverse("tabelle_export"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])
        wb = load_workbook(io.BytesIO(r.content))
        ws = wb.active
        kopf = [c.value for c in ws[1]]
        self.assertEqual(kopf[:3], ["Artikel", "Menge", "Erlöse netto"])
        zeilen = list(ws.iter_rows(min_row=2, values_only=True))
        self.assertEqual(zeilen[0][0], "A-1 · Seife")
        self.assertEqual(zeilen[0][2], 150.0)
        self.assertEqual(zeilen[-1][0], "Summe")
        self.assertEqual(zeilen[-1][2], 250.0)
        self.assertIn("€", ws["C2"].number_format)

    def test_export_nutzt_dieselben_filter(self):
        markt = Kanal.objects.get(name="Markt B")
        r = self.client.get(reverse("tabelle_export"), {"kanal": markt.pk})
        ws = load_workbook(io.BytesIO(r.content)).active
        namen = [z[0] for z in ws.iter_rows(min_row=2, values_only=True)]
        self.assertEqual(namen, ["A-1 · Seife", "Summe"])

    def test_leer_ohne_perioden(self):
        Datenzeile.objects.all().delete()
        Import.objects.all().delete()
        Periode.objects.all().delete()
        r = self.client.get(reverse("tabelle"))
        self.assertContains(r, "Noch keine Periode")
        self.assertEqual(self.client.get(reverse("tabelle_export")).status_code, 400)


class Menge(TestCase):
    def test_menge_filter(self):
        from apps.reports.templatetags.tabellen import menge

        self.assertEqual(menge(D("1234.500")), "1.234,5")
        self.assertEqual(menge(D("0")), "0")
        self.assertEqual(menge(D("3")), "3")
        self.assertEqual(menge(D("0.250")), "0,25")


class Menge5000(TestCase):
    def test_5000_artikelzeilen_mit_konstanter_abfragezahl(self):
        periode = Periode.objects.create(
            jahr=2026, monat=5, beginn=date(2026, 5, 1), ende=date(2026, 5, 31)
        )
        kanal = Kanal.objects.create(name="K")
        stufe = Stufe.objects.create(
            name="S1", reihenfolge=1, bezugsobjekt=Stufe.Bezug.ARTIKEL
        )
        kost = Kostenart.objects.create(name="W", stufe=stufe, begruendung="b")
        lauf = Import.objects.create(
            periode=periode, kanal=kanal, quelle="x", status=Import.Status.UEBERNOMMEN
        )
        Artikel.objects.bulk_create(
            [Artikel(artikelnummer=f"N{i:05d}", bezeichnung="x") for i in range(5000)]
        )
        artikel = list(Artikel.objects.all())
        Datenzeile.objects.bulk_create(
            [
                Datenzeile(
                    import_lauf=lauf,
                    zeile_nr=i * 2 + k,
                    belegzeit=datetime(2026, 5, 2, tzinfo=UTC),
                    kanal=kanal,
                    artikel=a,
                    kostenart=None if k == 0 else kost,
                    betrag=D("10.00") if k == 0 else D("4.00"),
                    basis="netto",
                )
                for i, a in enumerate(artikel)
                for k in (0, 1)
            ],
            batch_size=2000,
        )
        with self.assertNumQueries(3):
            t = baue_tabelle([periode])
        self.assertEqual(len(t.zeilen), 5000)
        self.assertEqual(t.summe["erloese"], D("50000.00"))
        self.assertEqual(t.summe["db:S1"], D("30000.00"))
