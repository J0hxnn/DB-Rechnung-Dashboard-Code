from decimal import Decimal
from unittest import TestCase

from calc.netto import Basis, Umsatz, nettoerloes
from calc.rundungsregeln import (
    REGELN,
    Zeitpunkt,
    abweichung_je_zeile_gegen_summe,
    regel,
    summe_gerundet,
    unbestaetigte,
)

D = Decimal


class SummeGerundetTest(TestCase):
    def test_je_zeile_rundet_vor_dem_summieren(self):
        # 3 x 0,005 -> je Zeile 3 x 0,01 = 0,03
        self.assertEqual(
            summe_gerundet([D("0.005")] * 3, Zeitpunkt.JE_ZEILE, 2), D("0.03")
        )

    def test_auf_summe_rundet_nach_dem_summieren(self):
        # 3 x 0,005 = 0,015 -> 0,02
        self.assertEqual(
            summe_gerundet([D("0.005")] * 3, Zeitpunkt.AUF_SUMME, 2), D("0.02")
        )

    def test_beide_wege_koennen_um_cent_abweichen(self):
        d = abweichung_je_zeile_gegen_summe([D("0.005")] * 3, 2)
        self.assertEqual(d, D("0.01"))

    def test_keine_abweichung_bei_glatten_betraegen(self):
        self.assertEqual(
            abweichung_je_zeile_gegen_summe([D("1.10"), D("2.20")], 2), D("0.00")
        )

    def test_negative_werte_haelfte_weg_von_null(self):
        self.assertEqual(
            summe_gerundet([D("-0.005")] * 3, Zeitpunkt.JE_ZEILE, 2), D("-0.03")
        )

    def test_leere_liste(self):
        self.assertEqual(summe_gerundet([], Zeitpunkt.JE_ZEILE, 2), D("0.00"))
        self.assertEqual(summe_gerundet([], Zeitpunkt.AUF_SUMME, 2), D("0.00"))

    def test_float_wird_abgelehnt(self):
        with self.assertRaises(TypeError):
            summe_gerundet([0.1], Zeitpunkt.JE_ZEILE, 2)


class RegelverzeichnisTest(TestCase):
    def test_jede_regel_ist_dokumentiert(self):
        for name, r in REGELN.items():
            with self.subTest(groesse=name):
                self.assertEqual(r.groesse, name)
                self.assertIsInstance(r.zeitpunkt, Zeitpunkt)
                self.assertTrue(r.hinweis.strip())
                self.assertGreaterEqual(r.stellen, 0)

    def test_unbekannte_groesse_gibt_klare_meldung(self):
        with self.assertRaises(KeyError) as ctx:
            regel("gibt_es_nicht")
        self.assertIn("gibt_es_nicht", str(ctx.exception))

    def test_noch_nicht_gegen_excel_bestaetigte_regeln_sind_sichtbar(self):
        offen = unbestaetigte()
        self.assertEqual(offen, sorted(offen))
        self.assertIn("netto_aus_brutto", offen)

    def test_netto_aus_brutto_nutzt_die_regel(self):
        r = regel("netto_aus_brutto")
        self.assertEqual(r.zeitpunkt, Zeitpunkt.JE_ZEILE)
        # 9,99 brutto bei 19 % -> je Zeile auf r.stellen gerundet
        self.assertEqual(
            nettoerloes(Umsatz(D("9.99"), Basis.BRUTTO, D("0.19"))), D("8.39")
        )
