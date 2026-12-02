"""T-099 Teil 2: Pauschale gegen Ist je Bestellung und je Monat (reiner Vergleich, Decimal)."""

from decimal import Decimal
from unittest import TestCase

from calc.provision_abgleich import vergleiche

D = Decimal


class BestellungTest(TestCase):
    def test_differenz_ist_ist_minus_pauschale(self):
        a = vergleiche({"b1": D("15.00")}, {"b1": D("18.50")})
        (b,) = a.bestellungen
        self.assertEqual(
            (b.pauschale, b.ist, b.differenz), (D("15.00"), D("18.50"), D("3.50"))
        )
        self.assertEqual(b.status, "beide")

    def test_negative_differenz_wenn_die_pauschale_zu_hoch_war(self):
        (b,) = vergleiche({"b1": D("20")}, {"b1": D("18.5")}).bestellungen
        self.assertEqual(b.differenz, D("-1.5"))

    def test_nur_in_der_abrechnung(self):
        (b,) = vergleiche({}, {"b9": D("5")}).bestellungen
        self.assertEqual(
            (b.status, b.pauschale, b.ist, b.differenz), ("nur_ist", None, D("5"), None)
        )

    def test_nur_in_den_daten(self):
        (b,) = vergleiche({"b9": D("5")}, {}).bestellungen
        self.assertEqual(
            (b.status, b.pauschale, b.ist, b.differenz),
            ("nur_pauschale", D("5"), None, None),
        )

    def test_sortiert_nach_bestellnummer(self):
        a = vergleiche({"b2": D(1), "b1": D(1)}, {"b3": D(1)})
        self.assertEqual([b.bestellnummer for b in a.bestellungen], ["b1", "b2", "b3"])

    def test_erstattung_ist_eine_negative_ist_provision(self):
        (b,) = vergleiche({"b1": D("12")}, {"b1": D("-3")}).bestellungen
        self.assertEqual(b.differenz, D("-15"))


class SummenTest(TestCase):
    a = vergleiche(
        {"b1": D("10.004"), "b2": D("20.004"), "b3": D("7")},
        {"b1": D("12.004"), "b2": D("19.004"), "b4": D("5")},
    )

    def test_vergleichbare_bestellungen_nur_die_in_beiden(self):
        self.assertEqual(self.a.anzahl_vergleichbar, 2)
        self.assertEqual(
            self.a.pauschale_vergleichbar, D("30.01")
        )  # erst die Summe runden
        self.assertEqual(self.a.ist_vergleichbar, D("31.01"))
        self.assertEqual(self.a.differenz_vergleichbar, D("1.00"))

    def test_nur_ist_und_nur_pauschale_getrennt(self):
        self.assertEqual((self.a.anzahl_nur_ist, self.a.ist_nur), (1, D("5.00")))
        self.assertEqual(
            (self.a.anzahl_nur_pauschale, self.a.pauschale_nur), (1, D("7.00"))
        )

    def test_summen_gesamt(self):
        self.assertEqual(self.a.ist_gesamt, D("36.01"))
        self.assertEqual(self.a.pauschale_gesamt, D("37.01"))

    def test_erst_die_summe_wird_gerundet(self):
        # 0,004 + 0,004 ist 0,008 und gerundet 0,01; je Zeile gerundet käme 0,00 heraus.
        a = vergleiche({"x": D("0.004"), "y": D("0.004")}, {"x": D("0"), "y": D("0")})
        self.assertEqual(a.pauschale_vergleichbar, D("0.01"))

    def test_leer(self):
        a = vergleiche({}, {})
        self.assertEqual(a.bestellungen, ())
        self.assertEqual(
            (a.ist_gesamt, a.pauschale_gesamt, a.differenz_vergleichbar),
            (D(0), D(0), D(0)),
        )

    def test_prozentuale_abweichung(self):
        self.assertEqual(
            vergleiche({"b": D(100)}, {"b": D(110)}).abweichung_vergleichbar, D("0.1")
        )
        self.assertIsNone(
            vergleiche({"b": D(0)}, {"b": D(5)}).abweichung_vergleichbar
        )  # kein Teilen durch 0
        self.assertIsNone(vergleiche({}, {"b": D(5)}).abweichung_vergleichbar)

    def test_float_wird_abgelehnt(self):
        with self.assertRaises(TypeError):
            vergleiche({"b": 1.5}, {})
        with self.assertRaises(TypeError):
            vergleiche({}, {"b": 1.5})


class GeschaetztTest(TestCase):
    def test_ohne_abrechnung_ist_die_pauschale_geschaetzt(self):
        a = vergleiche({"b": D(5)}, {})
        self.assertTrue(a.geschaetzt)
        self.assertEqual(a.ist_gesamt, D(0))

    def test_mit_abrechnung_nicht(self):
        self.assertFalse(vergleiche({"b": D(5)}, {"b": D(5)}).geschaetzt)
        self.assertFalse(vergleiche({}, {}).geschaetzt)
