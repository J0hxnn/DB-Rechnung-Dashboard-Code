from decimal import Decimal
from unittest import TestCase, mock

from calc import fixkosten
from calc.fixkosten import jahresbetrag_zwoelftel, ueber_laufzeit, verteile

D = Decimal


class VerteileTest(TestCase):
    def test_summe_ist_immer_der_betrag(self):
        for betrag in (
            "100.00",
            "0.01",
            "0.00",
            "1234.56",
            "-100.00",
            "-0.05",
            "99999.99",
            "7.00",
        ):
            for monate in (1, 2, 3, 7, 12, 13, 36):
                with self.subTest(betrag=betrag, monate=monate):
                    teile = verteile(D(betrag), monate)
                    self.assertEqual(len(teile), monate)
                    self.assertEqual(sum(teile, D(0)), D(betrag))
                    self.assertTrue(all(t == t.quantize(D("0.01")) for t in teile))

    def test_restcents_auf_die_ersten_monate(self):
        teile = verteile(D("100.00"), 12)
        self.assertEqual(teile[:4], [D("8.34")] * 4)
        self.assertEqual(teile[4:], [D("8.33")] * 8)

    def test_glatte_verteilung(self):
        self.assertEqual(verteile(D("1200.00"), 12), [D("100.00")] * 12)

    def test_kein_monat_weicht_um_mehr_als_einen_cent_ab(self):
        teile = verteile(D("1000.01"), 7)
        self.assertLessEqual(max(teile) - min(teile), D("0.01"))

    def test_negativ_spiegelbildlich(self):
        self.assertEqual(
            verteile(D("-100.00"), 12), [-t for t in verteile(D("100.00"), 12)]
        )

    def test_weniger_cent_als_monate(self):
        self.assertEqual(
            verteile(D("0.02"), 5), [D("0.01"), D("0.01"), D("0"), D("0"), D("0")]
        )

    def test_ein_monat(self):
        self.assertEqual(verteile(D("12.34"), 1), [D("12.34")])

    def test_ungueltige_eingaben(self):
        with self.assertRaises(TypeError):
            verteile(100.0, 12)
        with self.assertRaises(TypeError):
            verteile(True, 12)
        with self.assertRaises(ValueError):
            verteile(D("NaN"), 12)
        with self.assertRaises(ValueError):
            verteile(D("100.005"), 12)  # keine stille Rundung
        for monate in (0, -1):
            with self.assertRaises(ValueError):
                verteile(D("1.00"), monate)
        with self.assertRaises(ValueError):
            verteile(D("1.00"), True)
        with self.assertRaises(ValueError):
            verteile(D("1.00"), 2.0)


class RestRegelTest(TestCase):
    def test_letzte_monate_bekommen_den_cent(self):
        with mock.patch.object(fixkosten, "REST_AUF", "letzte"):
            teile = verteile(D("100.00"), 12)
        self.assertEqual(teile[:8], [D("8.33")] * 8)
        self.assertEqual(teile[8:], [D("8.34")] * 4)
        self.assertEqual(sum(teile, D(0)), D("100.00"))

    def test_unbekannte_regel(self):
        with (
            mock.patch.object(fixkosten, "REST_AUF", "mitte"),
            self.assertRaises(ValueError),
        ):
            verteile(D("100.00"), 12)


class JahresbetragTest(TestCase):
    def test_zwoelf_monate_summe(self):
        teile = jahresbetrag_zwoelftel(D("5000.00"))
        self.assertEqual(len(teile), 12)
        self.assertEqual(sum(teile, D(0)), D("5000.00"))


class LaufzeitTest(TestCase):
    def test_ueber_jahreswechsel(self):
        r = ueber_laufzeit(D("1000.00"), (2025, 11), (2026, 2))
        self.assertEqual(list(r), [(2025, 11), (2025, 12), (2026, 1), (2026, 2)])
        self.assertEqual(sum(r.values(), D(0)), D("1000.00"))

    def test_ein_monat_beginn_gleich_ende(self):
        self.assertEqual(
            ueber_laufzeit(D("50.00"), (2026, 5), (2026, 5)), {(2026, 5): D("50.00")}
        )

    def test_ganzes_jahr_wie_zwoelftel(self):
        r = ueber_laufzeit(D("100.00"), (2026, 1), (2026, 12))
        self.assertEqual(list(r.values()), jahresbetrag_zwoelftel(D("100.00")))

    def test_dezember_wird_nicht_zu_monat_null(self):
        self.assertIn((2026, 12), ueber_laufzeit(D("12.00"), (2026, 12), (2026, 12)))

    def test_ungueltige_laufzeit(self):
        with self.assertRaises(ValueError):
            ueber_laufzeit(D("1.00"), (2026, 5), (2026, 4))
        with self.assertRaises(ValueError):
            ueber_laufzeit(D("1.00"), (2026, 13), (2027, 1))
        with self.assertRaises(ValueError):
            ueber_laufzeit(D("1.00"), (2026, 0), (2027, 1))
