import datetime as dt
from decimal import Decimal

from django.test import SimpleTestCase

from .formate import (
    FormatFehler,
    erkenne_trennzeichen,
    excel_seriendatum,
    lese_csv_text,
    parse_betrag,
    parse_datum,
)


class Betraege(SimpleTestCase):
    def test_deutsche_betraege(self):
        faelle = {
            "1.234,56": "1234.56",
            "-1.234,56": "-1234.56",
            "1234,56": "1234.56",
            "1.234.567,89": "1234567.89",
            "0,5": "0.5",
            "-12": "-12",
            "1234": "1234",
            "12,50 €": "12.50",
            " 1 234,56 ": "1234.56",
        }
        for roh, erwartet in faelle.items():
            with self.subTest(roh=roh):
                g = parse_betrag(roh)
                self.assertEqual(g.wert, Decimal(erwartet))
                self.assertIsInstance(g.wert, Decimal)
                self.assertEqual(g.warnungen, ())

    def test_stellen_bleiben_exakt(self):
        self.assertEqual(str(parse_betrag("0,10").wert), "0.10")
        self.assertEqual(
            parse_betrag("1.234,56").wert + Decimal("0.01"), Decimal("1234.57")
        )

    def test_mehrdeutig_gibt_warnung(self):
        for roh in ("1.234", "1,234"):
            with self.subTest(roh=roh):
                g = parse_betrag(roh)
                self.assertEqual(len(g.warnungen), 1)
                self.assertIn("Mehrdeutig", g.warnungen[0])
        self.assertEqual(parse_betrag("1.234").wert, Decimal(1234))

    def test_englische_schreibweise_warnt(self):
        g = parse_betrag("1,234.56")
        self.assertEqual(g.wert, Decimal("1234.56"))
        self.assertTrue(g.warnungen)

    def test_ungueltig(self):
        for roh in ("abc", "", "1,2,3", "12,34,56", "--5", "1.2.3"):
            with self.subTest(roh=roh), self.assertRaises(FormatFehler):
                parse_betrag(roh)

    def test_float_wird_abgelehnt(self):
        with self.assertRaises(FormatFehler):
            parse_betrag(0.1)

    def test_int_und_decimal_durchgereicht(self):
        self.assertEqual(parse_betrag(5).wert, Decimal(5))
        self.assertEqual(parse_betrag(Decimal("1.10")).wert, Decimal("1.10"))


class Daten(SimpleTestCase):
    def test_deutsche_daten(self):
        self.assertEqual(parse_datum("31.12.2025").wert, dt.date(2025, 12, 31))
        self.assertEqual(parse_datum("1.2.2025").wert, dt.date(2025, 2, 1))
        self.assertEqual(parse_datum("2025-03-04").wert, dt.date(2025, 3, 4))

    def test_zweistelliges_jahr_warnt(self):
        g = parse_datum("31.12.25")
        self.assertEqual(g.wert, dt.date(2025, 12, 31))
        self.assertTrue(g.warnungen)
        self.assertEqual(parse_datum("01.01.99").wert, dt.date(1999, 1, 1))

    def test_excel_datumszahlen(self):
        self.assertEqual(excel_seriendatum(45658), dt.date(2025, 1, 1))
        self.assertEqual(excel_seriendatum(61), dt.date(1900, 3, 1))
        self.assertEqual(excel_seriendatum(59), dt.date(1900, 2, 28))
        self.assertEqual(excel_seriendatum(1), dt.date(1900, 1, 1))
        self.assertEqual(parse_datum(45658).wert, dt.date(2025, 1, 1))
        self.assertEqual(parse_datum(45658.75).wert, dt.date(2025, 1, 1))
        g = parse_datum("45658")
        self.assertEqual(g.wert, dt.date(2025, 1, 1))
        self.assertTrue(g.warnungen)

    def test_excel_serie_60_ist_ungueltig(self):
        with self.assertRaises(FormatFehler):
            excel_seriendatum(60)

    def test_datetime_wird_durchgereicht(self):
        self.assertEqual(
            parse_datum(dt.datetime(2025, 5, 6, 7, 8)).wert, dt.date(2025, 5, 6)
        )

    def test_ungueltige_daten(self):
        for roh in ("31.02.2025", "13.13.2025", "morgen", "", "2025/01/01"):
            with self.subTest(roh=roh), self.assertRaises(FormatFehler):
                parse_datum(roh)


class Csv(SimpleTestCase):
    def test_semikolon(self):
        self.assertEqual(
            lese_csv_text("Artikel;Umsatz\nA;1.234,56\n"),
            [["Artikel", "Umsatz"], ["A", "1.234,56"]],
        )

    def test_komma_mit_angefuehrten_deutschen_zahlen(self):
        text = 'Artikel,Umsatz\nA,"1.234,56"\n'
        self.assertEqual(erkenne_trennzeichen(text), ",")
        self.assertEqual(
            lese_csv_text(text), [["Artikel", "Umsatz"], ["A", "1.234,56"]]
        )

    def test_semikolon_mit_komma_in_kopf_text(self):
        self.assertEqual(erkenne_trennzeichen('"A, B";C\n1;2\n'), ";")

    def test_kommentarzeile_vor_dem_kopf_stoert_nicht(self):
        text = '# Hinweis: höchstens 30.000 Zeilen\n\nA;B;C\n1;"2,5";3\n'
        self.assertEqual(erkenne_trennzeichen(text), ";")
        self.assertEqual(
            lese_csv_text(text),
            [
                ["# Hinweis: höchstens 30.000 Zeilen"],
                [],
                ["A", "B", "C"],
                ["1", "2,5", "3"],
            ],
        )

    def test_komma_datei_mit_kommentarzeile(self):
        text = "# Hinweis\n\nA,B\n1,2\n3,4\n"
        self.assertEqual(erkenne_trennzeichen(text), ",")

    def test_beide_trennzeichen_ergeben_gleiche_daten(self):
        a = lese_csv_text("x;y\n1;2\n")
        b = lese_csv_text("x,y\n1,2\n")
        self.assertEqual(a, b)
