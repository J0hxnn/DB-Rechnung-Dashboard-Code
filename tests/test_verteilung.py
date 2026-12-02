import random
from decimal import Decimal
from fractions import Fraction
from unittest import TestCase

from calc.verteilung import (
    betrag_in_cent,
    cent_in_betrag,
    largest_remainder,
    verteile,
    verteile_nach_gewicht,
)

D = Decimal


class BeispieleTest(TestCase):
    def test_gleichstand_nach_sku_aufsteigend(self):
        r = verteile_nach_gewicht(D("100.00"), {"C": 1, "A": 1, "B": 1})
        self.assertEqual(r, {"A": D("33.34"), "B": D("33.33"), "C": D("33.33")})

    def test_groesster_rest_gewinnt(self):
        # exakt 3,333... und 6,666...: der Cent geht an B (Rest .67 > .33), nicht an A
        r = verteile_nach_gewicht(D("10.00"), {"A": 1, "B": 2})
        self.assertEqual(r, {"A": D("3.33"), "B": D("6.67")})

    def test_reihenfolge_im_eingabe_dict_egal(self):
        a = verteile_nach_gewicht(D("0.05"), {"X": 1, "Y": 1, "Z": 1})
        b = verteile_nach_gewicht(D("0.05"), {"Z": 1, "Y": 1, "X": 1})
        self.assertEqual(a, b)
        self.assertEqual(a, {"X": D("0.02"), "Y": D("0.02"), "Z": D("0.01")})

    def test_gewichte_als_decimal(self):
        r = verteile_nach_gewicht(D("1000.00"), {"A": D("1234.56"), "B": D("765.44")})
        self.assertEqual(sum(r.values(), D(0)), D("1000.00"))
        self.assertEqual(r, {"A": D("617.28"), "B": D("382.72")})

    def test_gewicht_null_bekommt_nichts(self):
        r = verteile_nach_gewicht(D("0.01"), {"A": 0, "B": 1, "C": 0})
        self.assertEqual(r, {"A": D("0.00"), "B": D("0.01"), "C": D("0.00")})

    def test_negativer_betrag_spiegelbildlich(self):
        pos = verteile_nach_gewicht(D("100.00"), {"A": 1, "B": 1, "C": 1})
        neg = verteile_nach_gewicht(D("-100.00"), {"A": 1, "B": 1, "C": 1})
        self.assertEqual(neg, {k: -v for k, v in pos.items()})

    def test_betrag_null_und_nullgewichte(self):
        self.assertEqual(
            verteile_nach_gewicht(D("0.00"), {"A": 0, "B": 0}),
            {"A": D("0"), "B": D("0")},
        )
        self.assertEqual(verteile_nach_gewicht(D("0.00"), {"A": 1}), {"A": D("0.00")})

    def test_ein_empfaenger_bekommt_alles(self):
        self.assertEqual(
            verteile_nach_gewicht(D("123.45"), {"X": 7}), {"X": D("123.45")}
        )


class KurznameTest(TestCase):
    def test_verteile_ist_verteile_nach_gewicht(self):
        self.assertEqual(
            verteile(D("10.00"), {"A": 1, "B": 2}),
            verteile_nach_gewicht(D("10.00"), {"A": 1, "B": 2}),
        )


class FehlerTest(TestCase):
    def test_betrag_pruefung(self):
        with self.assertRaises(TypeError):
            verteile_nach_gewicht(10.0, {"A": 1})
        with self.assertRaises(TypeError):
            betrag_in_cent(True)
        with self.assertRaises(ValueError):
            betrag_in_cent(D("NaN"))
        with self.assertRaises(ValueError):
            betrag_in_cent(D("1.005"))  # keine stille Rundung

    def test_gewichte_pruefung(self):
        for falsch in (1.5, True, "2", None):
            with self.subTest(gewicht=falsch), self.assertRaises(TypeError):
                verteile_nach_gewicht(D("1.00"), {"A": falsch})
        with self.assertRaises(ValueError):
            verteile_nach_gewicht(D("1.00"), {"A": D("NaN")})
        with self.assertRaises(ValueError):
            verteile_nach_gewicht(D("1.00"), {"A": -1, "B": 2})

    def test_leer_und_summe_null(self):
        with self.assertRaises(ValueError):
            verteile_nach_gewicht(D("1.00"), {})
        with self.assertRaises(ValueError):
            verteile_nach_gewicht(D("1.00"), {"A": 0, "B": 0})  # nichts zum Verteilen

    def test_laengen_muessen_passen(self):
        with self.assertRaises(ValueError):
            largest_remainder(100, [1, 2], ["a"])

    def test_cent_umrechnung(self):
        self.assertEqual(cent_in_betrag(-5), D("-0.05"))
        self.assertEqual(betrag_in_cent(D("-0.05")), -5)


class EigenschaftenTest(TestCase):
    """Property-Test über zufällige Datensätze (fester Seed, reproduzierbar)."""

    def _daten(self, rnd: random.Random):
        n = rnd.randint(1, 40)
        skus = [f"SKU-{rnd.randint(0, 10**6):07d}" for _ in range(n)]
        skus = sorted(set(skus))
        art = rnd.choice(("int", "dezimal", "gleich", "mit_null", "wenige"))
        gewichte: dict[str, Decimal | int] = {}
        for s in skus:
            if art == "int":
                gewichte[s] = rnd.randint(0, 1000)
            elif art == "dezimal":
                gewichte[s] = D(rnd.randint(0, 10**6)).scaleb(-2)
            elif art == "gleich":
                gewichte[s] = 1
            elif art == "mit_null":
                gewichte[s] = rnd.choice((0, 0, 1, 5))
            else:
                gewichte[s] = rnd.randint(1, 3)
        if sum(Fraction(g) for g in gewichte.values()) == 0:
            gewichte[skus[0]] = 1
        betrag = D(rnd.randint(-(10**8), 10**8)).scaleb(-2)
        return betrag, gewichte

    def test_summe_immer_exakt_und_anteile_nah_am_exakten(self):
        rnd = random.Random(20261202)
        for _ in range(600):
            betrag, gewichte = self._daten(rnd)
            r = verteile_nach_gewicht(betrag, gewichte)
            self.assertEqual(sum(r.values(), D(0)), betrag, (betrag, gewichte))
            summe_g = sum(Fraction(g) for g in gewichte.values())
            for k, anteil in r.items():
                exakt = Fraction(betrag) * Fraction(gewichte[k]) / summe_g
                self.assertLess(
                    abs(Fraction(anteil) - exakt), Fraction(1, 100), (k, anteil, exakt)
                )
                self.assertEqual(anteil, anteil.quantize(D("0.01")))
                if gewichte[k] == 0:
                    self.assertEqual(anteil, 0)
                if betrag >= 0:
                    self.assertGreaterEqual(anteil, 0)
                else:
                    self.assertLessEqual(anteil, 0)

    def test_deterministisch_unabhaengig_von_der_eingabereihenfolge(self):
        rnd = random.Random(7)
        for _ in range(150):
            betrag, gewichte = self._daten(rnd)
            schluessel = list(gewichte)
            rnd.shuffle(schluessel)
            gemischt = {k: gewichte[k] for k in schluessel}
            self.assertEqual(
                verteile_nach_gewicht(betrag, gewichte),
                verteile_nach_gewicht(betrag, gemischt),
            )

    def test_gleichstand_bevorzugt_kleinere_sku(self):
        rnd = random.Random(11)
        for _ in range(150):
            n = rnd.randint(2, 30)
            skus = sorted({f"S{rnd.randint(0, 999):03d}" for _ in range(n)})
            if len(skus) < 2:
                continue
            betrag = D(rnd.randint(1, 10**6)).scaleb(-2)
            r = verteile_nach_gewicht(betrag, dict.fromkeys(skus, 1))
            werte = [r[s] for s in skus]
            # bei gleichen Gewichten: nie bekommt eine spätere SKU mehr als eine frühere
            self.assertEqual(werte, sorted(werte, reverse=True))
