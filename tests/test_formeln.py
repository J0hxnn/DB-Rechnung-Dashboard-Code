from decimal import Decimal
from unittest import TestCase

from calc import formeln as f
from calc.formeln import NV

D = Decimal

# Lehrbuchbeispiel: Preis 50, variable Stückkosten 30, Fixkosten 10.000,
# Absatz 800 Stück -> Umsatz 40.000, variable Kosten 24.000.
PREIS = D("50")
VAR_STUECK = D("30")
FIX = D("10000")
MENGE = D("800")
UMSATZ = PREIS * MENGE
VAR_KOSTEN = VAR_STUECK * MENGE


class FormelkatalogTest(TestCase):
    def test_stueck_db(self):
        self.assertEqual(f.stueck_db(PREIS, VAR_STUECK), D("20"))

    def test_stueck_db_negativ_moeglich(self):
        self.assertEqual(f.stueck_db(D("25"), VAR_STUECK), D("-5"))

    def test_db(self):
        self.assertEqual(f.db(UMSATZ, VAR_KOSTEN), D("16000"))

    def test_db_zieht_variable_kosten_nur_einmal_ab(self):
        # Abgrenzung zur fehlerhaften Quellformel (doppelter Abzug).
        self.assertNotEqual(f.db(UMSATZ, VAR_KOSTEN), UMSATZ - 2 * VAR_KOSTEN)

    def test_db_ist_stueck_db_mal_menge(self):
        self.assertEqual(
            f.db(UMSATZ, VAR_KOSTEN), f.stueck_db(PREIS, VAR_STUECK) * MENGE
        )

    def test_betriebsergebnis(self):
        self.assertEqual(f.betriebsergebnis(D("16000"), FIX), D("6000"))

    def test_betriebsergebnis_verlust(self):
        self.assertEqual(f.betriebsergebnis(D("9000"), FIX), D("-1000"))

    def test_db_quote(self):
        self.assertEqual(f.db_quote(D("16000"), UMSATZ), D("0.4"))

    def test_breakeven_menge(self):
        self.assertEqual(f.breakeven_menge(FIX, D("20")), D("500"))

    def test_breakeven_umsatz(self):
        self.assertEqual(f.breakeven_umsatz(FIX, D("0.4")), D("25000"))

    def test_breakeven_menge_und_umsatz_passen_zusammen(self):
        menge = f.breakeven_menge(FIX, f.stueck_db(PREIS, VAR_STUECK))
        umsatz = f.breakeven_umsatz(FIX, f.db_quote(D("16000"), UMSATZ))
        self.assertEqual(menge * PREIS, umsatz)

    def test_sicherheitsspanne(self):
        self.assertEqual(f.sicherheitsspanne(UMSATZ, D("25000")), D("0.375"))

    def test_sicherheitsspanne_unter_breakeven_negativ(self):
        self.assertEqual(f.sicherheitsspanne(D("20000"), D("25000")), D("-0.25"))


class DivisionDurchNullTest(TestCase):
    def test_nv_ist_definierter_zustand(self):
        self.assertEqual(str(NV), "n. v.")
        self.assertEqual(repr(NV), "NV")
        self.assertIs(NV, type(NV)())
        self.assertFalse(NV)

    def test_db_quote_ohne_umsatz(self):
        self.assertIs(f.db_quote(D("100"), D("0")), NV)

    def test_breakeven_menge_ohne_stueck_db(self):
        self.assertIs(f.breakeven_menge(FIX, D("0")), NV)

    def test_breakeven_menge_bei_negativem_stueck_db(self):
        self.assertIs(f.breakeven_menge(FIX, D("-5")), NV)

    def test_breakeven_umsatz_ohne_db_quote(self):
        self.assertIs(f.breakeven_umsatz(FIX, D("0")), NV)

    def test_breakeven_umsatz_bei_negativer_db_quote(self):
        self.assertIs(f.breakeven_umsatz(FIX, D("-0.1")), NV)

    def test_breakeven_umsatz_nimmt_nv_der_quote_auf(self):
        self.assertIs(f.breakeven_umsatz(FIX, NV), NV)

    def test_sicherheitsspanne_ohne_umsatz(self):
        self.assertIs(f.sicherheitsspanne(D("0"), D("25000")), NV)

    def test_sicherheitsspanne_mit_nv_breakeven(self):
        self.assertIs(f.sicherheitsspanne(UMSATZ, NV), NV)

    def test_kette_ohne_absturz(self):
        quote = f.db_quote(D("0"), D("0"))
        be = f.breakeven_umsatz(FIX, quote)
        self.assertIs(f.sicherheitsspanne(D("0"), be), NV)


class DurchschnittTest(TestCase):
    def test_db_je_beleg_und_je_artikelzeile(self):
        self.assertEqual(f.durchschnitt(D("100"), D("8")), D("12.5"))
        self.assertEqual(f.durchschnitt(D("-30"), 3), D("-10"))

    def test_anzahl_null_ist_nv_und_nv_wird_durchgereicht(self):
        self.assertIs(f.durchschnitt(D("100"), D("0")), NV)
        self.assertIs(f.durchschnitt(NV, D("2")), NV)
        self.assertIs(f.durchschnitt(D("1"), NV), NV)

    def test_float_wird_abgelehnt(self):
        with self.assertRaises(TypeError):
            f.durchschnitt(1.5, D("2"))


class TypTest(TestCase):
    def test_float_wird_abgelehnt(self):
        with self.assertRaises(TypeError):
            f.stueck_db(50.0, D("30"))
        with self.assertRaises(TypeError):
            f.db_quote(D("1"), 2.0)

    def test_int_ist_erlaubt(self):
        self.assertEqual(f.stueck_db(50, 30), D("20"))
