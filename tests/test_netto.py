from decimal import Decimal
from unittest import TestCase

from calc.netto import Basis, Umsatz, UmsatzFehler, db_i, nettoerloes

D = Decimal


class NettoerloesTest(TestCase):
    def test_netto_bleibt_unveraendert(self):
        self.assertEqual(nettoerloes(Umsatz(D("100.00"), Basis.NETTO)), D("100.00"))

    def test_brutto_wird_mit_steuersatz_umgerechnet(self):
        u = Umsatz(D("119.00"), Basis.BRUTTO, D("0.19"))
        self.assertEqual(nettoerloes(u), D("100.00"))

    def test_brutto_ermaessigter_satz(self):
        u = Umsatz(D("107.00"), Basis.BRUTTO, D("0.07"))
        self.assertEqual(nettoerloes(u), D("100.00"))

    def test_brutto_wird_kaufmaennisch_auf_cent_gerundet(self):
        # 10,00 / 1,19 = 8,4033... ; 9,99 / 1,19 = 8,3949...
        self.assertEqual(
            nettoerloes(Umsatz(D("10.00"), Basis.BRUTTO, D("0.19"))), D("8.40")
        )
        self.assertEqual(
            nettoerloes(Umsatz(D("9.99"), Basis.BRUTTO, D("0.19"))), D("8.39")
        )

    def test_negativer_umsatz_retoure(self):
        u = Umsatz(D("-119.00"), Basis.BRUTTO, D("0.19"))
        self.assertEqual(nettoerloes(u), D("-100.00"))

    def test_brutto_ohne_steuersatz_wird_abgelehnt(self):
        with self.assertRaises(UmsatzFehler):
            nettoerloes(Umsatz(D("119.00"), Basis.BRUTTO))

    def test_netto_mit_steuersatz_ist_erlaubt_und_ignoriert_ihn(self):
        u = Umsatz(D("100.00"), Basis.NETTO, D("0.19"))
        self.assertEqual(nettoerloes(u), D("100.00"))

    def test_ungueltiger_steuersatz_wird_abgelehnt(self):
        for satz in (D("-0.01"), D("1"), D("19")):
            with self.subTest(satz=satz), self.assertRaises(UmsatzFehler):
                nettoerloes(Umsatz(D("119.00"), Basis.BRUTTO, satz))

    def test_float_betrag_wird_abgelehnt(self):
        with self.assertRaises(UmsatzFehler):
            nettoerloes(Umsatz(119.0, Basis.NETTO))

    def test_float_steuersatz_wird_abgelehnt(self):
        with self.assertRaises(UmsatzFehler):
            nettoerloes(Umsatz(D("119.00"), Basis.BRUTTO, 0.19))

    def test_kennzeichen_ist_pflicht(self):
        with self.assertRaises(UmsatzFehler):
            nettoerloes(Umsatz(D("100.00"), "netto"))
        with self.assertRaises(TypeError):
            Umsatz(D("100.00"))


class DbITest(TestCase):
    def test_db_i_ist_nettoerloes_minus_variable_kosten(self):
        u = Umsatz(D("100.00"), Basis.NETTO)
        self.assertEqual(db_i(u, D("60.00")), D("40.00"))

    def test_db_i_rechnet_nachweislich_auf_netto(self):
        # Derselbe Verkauf als netto und als brutto erfasst: gleicher DB I.
        # Wuerde auf brutto gerechnet, laege der DB I um 19,00 hoeher.
        kosten = D("60.00")
        netto = db_i(Umsatz(D("100.00"), Basis.NETTO), kosten)
        brutto = db_i(Umsatz(D("119.00"), Basis.BRUTTO, D("0.19")), kosten)
        self.assertEqual(netto, brutto)
        self.assertEqual(brutto, D("40.00"))
        self.assertNotEqual(brutto, D("119.00") - kosten)

    def test_db_i_negativ_bei_retoure(self):
        u = Umsatz(D("0.00"), Basis.NETTO)
        self.assertEqual(db_i(u, D("5.00")), D("-5.00"))

    def test_db_i_lehnt_brutto_ohne_steuersatz_ab(self):
        with self.assertRaises(UmsatzFehler):
            db_i(Umsatz(D("119.00"), Basis.BRUTTO), D("60.00"))

    def test_db_i_lehnt_float_kosten_ab(self):
        with self.assertRaises(UmsatzFehler):
            db_i(Umsatz(D("100.00"), Basis.NETTO), 60.0)
