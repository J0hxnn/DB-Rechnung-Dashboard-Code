import random
from decimal import Decimal
from unittest import TestCase

from calc.varianten import verteile_auf_skus

D = Decimal


class VerteilenTest(TestCase):
    def test_nach_nettoumsatz_largest_remainder(self):
        r = verteile_auf_skus(
            D("100.00"), ["A", "B"], {"A": D("300.00"), "B": D("100.00")}
        )
        self.assertEqual(r, {"A": D("75.00"), "B": D("25.00")})

    def test_rest_cent_geht_an_den_groessten_rest(self):
        r = verteile_auf_skus(D("10.00"), ["A", "B"], {"A": D("1"), "B": D("2")})
        self.assertEqual(r, {"A": D("3.33"), "B": D("6.67")})
        self.assertEqual(sum(r.values(), D(0)), D("10.00"))

    def test_ohne_umsatz_gleich_verteilt_gleichstand_nach_sku(self):
        r = verteile_auf_skus(D("10.00"), ["C", "A", "B"], {})
        self.assertEqual(r, {"A": D("3.34"), "B": D("3.33"), "C": D("3.33")})

    def test_nur_negativer_oder_null_umsatz_zaehlt_wie_ohne_umsatz(self):
        r = verteile_auf_skus(D("9.00"), ["A", "B"], {"A": D("-50.00"), "B": D("0")})
        self.assertEqual(r, {"A": D("4.50"), "B": D("4.50")})

    def test_negativer_umsatz_zaehlt_null_neben_positivem(self):
        r = verteile_auf_skus(
            D("10.00"), ["A", "B"], {"A": D("-50.00"), "B": D("20.00")}
        )
        self.assertEqual(r, {"A": D("0.00"), "B": D("10.00")})

    def test_fehlende_sku_im_umsatz_zaehlt_null(self):
        r = verteile_auf_skus(D("10.00"), ["A", "B"], {"B": D("5.00")})
        self.assertEqual(r, {"A": D("0.00"), "B": D("10.00")})

    def test_versand_1000_bekommt_nie_ads(self):
        r = verteile_auf_skus(
            D("10.00"),
            ["1000", "A", "B"],
            {"1000": D("999999.00"), "A": D("1"), "B": D("1")},
        )
        self.assertNotIn("1000", r)
        self.assertEqual(r, {"A": D("5.00"), "B": D("5.00")})

    def test_nur_versand_ist_ein_fehler(self):
        with self.assertRaises(ValueError):
            verteile_auf_skus(D("1.00"), ["1000"], {})
        with self.assertRaises(ValueError):
            verteile_auf_skus(D("1.00"), [], {})

    def test_doppelte_skus_zaehlen_einmal(self):
        r = verteile_auf_skus(D("10.00"), ["A", "A", "B"], {"A": D("1"), "B": D("1")})
        self.assertEqual(r, {"A": D("5.00"), "B": D("5.00")})

    def test_eigene_ausschlussliste(self):
        r = verteile_auf_skus(D("4.00"), ["A", "B"], {}, ausgeschlossen={"B"})
        self.assertEqual(r, {"A": D("4.00")})

    def test_eine_sku_bekommt_alles(self):
        self.assertEqual(
            verteile_auf_skus(D("12.34"), ["X"], {"X": D("5")}), {"X": D("12.34")}
        )

    def test_negativer_betrag_gutschrift_spiegelbildlich(self):
        pos = verteile_auf_skus(D("10.00"), ["A", "B"], {"A": D("1"), "B": D("2")})
        neg = verteile_auf_skus(D("-10.00"), ["A", "B"], {"A": D("1"), "B": D("2")})
        self.assertEqual(neg, {k: -v for k, v in pos.items()})

    def test_eingaben_werden_geprueft(self):
        with self.assertRaises(TypeError):
            verteile_auf_skus(D("1.00"), ["A"], {"A": 5.0})
        with self.assertRaises(TypeError):
            verteile_auf_skus(D("1.00"), ["A"], {"A": True})
        with self.assertRaises(TypeError):
            verteile_auf_skus(10.0, ["A"], {})
        with self.assertRaises(ValueError):
            verteile_auf_skus(D("1.005"), ["A"], {})  # kein ganzer Cent


class EigenschaftenTest(TestCase):
    def test_summe_immer_exakt_und_versand_nie(self):
        rnd = random.Random(127)
        for _ in range(400):
            skus = [f"S{rnd.randint(0, 40):02d}" for _ in range(rnd.randint(1, 12))]
            if rnd.random() < 0.5:
                skus.append("1000")
            if set(skus) == {"1000"}:
                skus.append("S99")
            umsatz = {
                s: D(rnd.randint(-5000, 500000)).scaleb(-2)
                for s in skus
                if rnd.random() < 0.8
            }
            betrag = D(rnd.randint(-(10**7), 10**7)).scaleb(-2)
            r = verteile_auf_skus(betrag, skus, umsatz)
            self.assertEqual(sum(r.values(), D(0)), betrag, (skus, umsatz, betrag))
            self.assertNotIn("1000", r)
            self.assertEqual(set(r), set(skus) - {"1000"})
