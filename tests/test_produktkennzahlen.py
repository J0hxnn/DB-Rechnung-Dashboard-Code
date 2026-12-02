from decimal import Decimal
from unittest import TestCase

from calc import produktkennzahlen as pk
from calc.formeln import NV

D = Decimal


class Rechenbeispiel(TestCase):
    """Produkt: Umsatz 1.000, DB1 400, Ads direkt 60 + geschlüsselt 40, Conversion-Wert 1.500."""

    def test_db2_und_margen(self):
        self.assertEqual(pk.ads(D(60), D(40)), D(100))
        self.assertEqual(pk.db2(D(400), D(60), D(40)), D(300))
        self.assertEqual(pk.marge(D(400), D(1000)), D("0.4"))
        self.assertEqual(pk.marge(D(300), D(1000)), D("0.3"))

    def test_werbekennzahlen(self):
        self.assertEqual(pk.tacos(D(100), D(1000)), D("0.1"))
        self.assertEqual(pk.poas(D(400), D(100)), D(4))
        self.assertEqual(pk.break_even_roas(D("0.4")), D("2.5"))
        self.assertEqual(pk.roas(D(1500), D(100)), D(15))

    def test_poas_gewinnschwelle_ist_eins(self):
        self.assertEqual(pk.poas(D(100), D(100)), D(1))  # DB1 = Ads: DB2 = 0

    def test_break_even_roas_passt_zur_poas_schwelle(self):
        # Bei ROAS = Break-even-ROAS ist DB2 = 0: Umsatz × Marge = Ads
        umsatz, marge = D(1000), D("0.4")
        ads_bei_schwelle = umsatz / pk.break_even_roas(marge)
        self.assertEqual(umsatz * marge - ads_bei_schwelle, 0)


class Sonderfaelle(TestCase):
    def test_ads_ohne_umsatz_ergibt_negativen_db2(self):
        self.assertEqual(pk.db2(D(0), D(50), D(0)), D(-50))
        self.assertIs(pk.marge(D(-50), D(0)), NV)
        self.assertIs(pk.tacos(D(50), D(0)), NV)

    def test_ohne_ads_poas_und_roas_nv_tacos_null(self):
        self.assertIs(pk.poas(D(400), D(0)), NV)
        self.assertIs(pk.roas(D(100), D(0)), NV)
        self.assertEqual(pk.tacos(D(0), D(1000)), D(0))

    def test_break_even_roas_nur_bei_positiver_marge(self):
        self.assertIs(pk.break_even_roas(D(0)), NV)
        self.assertIs(pk.break_even_roas(D("-0.1")), NV)
        self.assertIs(pk.break_even_roas(NV), NV)

    def test_roas_ohne_conversion_wert_ist_nv(self):
        self.assertIs(pk.roas(None, D(100)), NV)

    def test_nv_wird_durchgereicht(self):
        self.assertIs(pk.tacos(NV, D(1)), NV)
        self.assertIs(pk.poas(D(1), NV), NV)
        self.assertIs(pk.roas(D(1), NV), NV)

    def test_float_und_bool_werden_abgelehnt(self):
        for aufruf in (
            lambda: pk.ads(1.5, D(1)),
            lambda: pk.db2(D(1), True, D(1)),
            lambda: pk.tacos(D(1), "1"),
        ):
            with self.assertRaises(TypeError):
                aufruf()

    def test_int_ist_erlaubt_und_ungerundet(self):
        self.assertEqual(pk.tacos(1, 3), D(1) / D(3))
