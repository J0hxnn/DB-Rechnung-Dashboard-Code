"""T-073: endgültige Kennzahlenliste nach der Excel (Belege, DB je Beleg, Artikelzeilen …)."""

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
from apps.reports.auswertung import summen
from apps.reports.kennzahlen import KENNZAHLEN, kennzahlen_der_periode
from calc import formeln

D = Decimal


class ExcelKennzahlen(TestCase):
    """Zwei Belege: B-1 mit Artikel A und dem Versandartikel 1000, B-2 mit Artikel B (zwei Zeilen)."""

    def setUp(self):
        self.periode = Periode.objects.create(
            jahr=2026, monat=3, beginn=date(2026, 3, 1), ende=date(2026, 3, 31)
        )
        self.kanal = Kanal.objects.create(name="Shop")
        stufe = Stufe.objects.create(
            name="DB I", reihenfolge=1, bezugsobjekt=Stufe.Bezug.ARTIKEL
        )
        self.var = Kostenart.objects.create(
            name="Wareneinsatz", stufe=stufe, begruendung="x"
        )
        lauf = Import.objects.create(
            periode=self.periode,
            kanal=self.kanal,
            quelle="t",
            status=Import.Status.UEBERNOMMEN,
        )
        self.lauf = lauf
        self.nr = 0
        a = Artikel.objects.create(
            artikelnummer="A", bezeichnung="a", einstandspreis=D("1")
        )
        b = Artikel.objects.create(
            artikelnummer="B", bezeichnung="b", einstandspreis=D("1")
        )
        versand = Artikel.objects.create(
            artikelnummer="1000", bezeichnung="Versand", einstandspreis=D("0")
        )
        self.zeile("B-1", a, None, "100")
        self.zeile("B-1", a, self.var, "40")
        self.zeile("B-1", versand, None, "5")
        self.zeile("B-2", b, None, "60")
        self.zeile("B-2", b, self.var, "20")
        self.zeile("B-2", b, None, "30")  # zweite Artikelzeile desselben Belegs

    def zeile(self, beleg, artikel, kostenart, betrag):
        self.nr += 1
        Datenzeile.objects.create(
            import_lauf=self.lauf,
            zeile_nr=self.nr,
            bestellnummer=beleg,
            belegzeit=datetime(2026, 3, 5, tzinfo=UTC),
            kanal=self.kanal,
            artikel=artikel,
            kostenart=kostenart,
            betrag=D(betrag),
            basis="netto",
        )

    def test_belege_und_artikelzeilen_ohne_versandartikel(self):
        s = summen(self.periode)
        self.assertEqual(s.belege, 2)
        self.assertEqual(
            s.artikelzeilen, 3
        )  # A, B, B; die Zeile mit Artikel 1000 zählt nicht
        self.assertEqual(s.erloese, D("195"))  # der Versand steht im Erlös
        self.assertEqual(s.variable_kosten, D("60"))

    def test_kennzahlen_wie_die_excel_rechnen(self):
        w = {
            a.kennzahl.schluessel: a.aktuell
            for a in kennzahlen_der_periode(self.periode)
        }
        db = formeln.db(D("195"), D("60"))  # 135
        self.assertEqual(w["db"], db)
        self.assertEqual(w["belege"], D(2))
        self.assertEqual(w["db_je_beleg"], db / 2)
        self.assertEqual(w["artikelzeilen"], D(3))
        self.assertEqual(w["db_je_artikelzeile"], db / 3)

    def test_beleg_ohne_nummer_zaehlt_nicht_als_beleg(self):
        self.zeile("", Artikel.objects.get(artikelnummer="A"), None, "10")
        self.assertEqual(summen(self.periode).belege, 2)
        self.assertEqual(summen(self.periode).artikelzeilen, 4)

    def test_seite_zeigt_zaehlwerte_ohne_euro_und_den_db_je_beleg(self):
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))
        html = self.client.get("/?periode=2026-03").content.decode()
        self.assertEqual(html.count('data-kennzahl="'), len(KENNZAHLEN))
        beleg = html[html.index('data-kennzahl="belege"') :]
        beleg = beleg[: beleg.index("</div>")]
        self.assertIn('<p class="zahl">2</p>', beleg)
        self.assertNotIn("€", beleg)
        self.assertIn("67,50 €", html)  # DB je Beleg: 135 / 2
        self.assertIn("45,00 €", html)  # DB je Artikelzeile: 135 / 3

    def test_excel_export_hat_einheit_anzahl(self):
        import io

        from openpyxl import load_workbook

        self.client.force_login(get_user_model().objects.create_user("t", password="x"))
        r = self.client.get("/auswertung/kennzahlen.xlsx?periode=2026-03")
        zeilen = {
            z[0].value: [c.value for c in z]
            for z in load_workbook(io.BytesIO(r.content)).active.iter_rows(min_row=2)
        }
        self.assertEqual(zeilen["Belege"][1], "Anzahl")
        self.assertEqual(D(str(zeilen["Belege"][2])), D(2))
        self.assertEqual(D(str(zeilen["DB je Beleg"][2])), D("67.5"))
