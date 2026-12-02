from decimal import Decimal
from unittest import TestCase

from calc.rundung import runde


class RundungTest(TestCase):
    def test_kaufmaennisch_haelfte_weg_von_null(self):
        faelle = [
            ("2.5", 0, "3"),
            ("-2.5", 0, "-3"),
            ("2.15", 1, "2.2"),
            ("-1.475", 2, "-1.48"),
            ("0.5", 0, "1"),
            ("1.5", 0, "2"),
            ("-0.5", 0, "-1"),
        ]
        for wert, stellen, erwartet in faelle:
            with self.subTest(wert=wert, stellen=stellen):
                self.assertEqual(runde(Decimal(wert), stellen), Decimal(erwartet))

    def test_abweichung_zu_bankers_rounding(self):
        # round(2.5) == 2 in Python; Excel liefert 3.
        self.assertEqual(runde(Decimal("2.5"), 0), Decimal(3))
        self.assertEqual(runde(Decimal("3.5"), 0), Decimal(4))

    def test_standard_zwei_stellen(self):
        self.assertEqual(runde(Decimal("1.005")), Decimal("1.01"))
        self.assertEqual(runde(Decimal("-1.005")), Decimal("-1.01"))
        self.assertEqual(runde(Decimal("1.004")), Decimal("1.00"))

    def test_ergebnis_hat_feste_nachkommastellen(self):
        self.assertEqual(str(runde(Decimal(7), 2)), "7.00")
        self.assertEqual(str(runde(Decimal("7.126"), 1)), "7.1")

    def test_negative_stellen_wie_excel(self):
        self.assertEqual(runde(Decimal(1250), -2), Decimal("1.3E+3"))

    def test_float_wird_abgelehnt(self):
        with self.assertRaises(TypeError):
            runde(2.5, 0)

    def test_int_ist_erlaubt(self):
        self.assertEqual(runde(5, 2), Decimal("5.00"))

    def test_unabhaengig_von_decimal_kontext(self):
        import decimal

        with decimal.localcontext() as ctx:
            ctx.rounding = decimal.ROUND_HALF_EVEN
            ctx.prec = 3
            self.assertEqual(runde(Decimal("1234567.895"), 2), Decimal("1234567.90"))
