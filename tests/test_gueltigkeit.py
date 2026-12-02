from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from unittest import TestCase

from calc.gueltigkeit import GueltigkeitsFehler, gueltiger_eintrag


@dataclass(frozen=True)
class Eintrag:
    gueltig_ab: date
    wert: Decimal


E1 = Eintrag(date(2026, 1, 1), Decimal("1.00"))
E2 = Eintrag(date(2026, 11, 1), Decimal("1.50"))


class GueltigerEintragTest(TestCase):
    def test_alte_periode_rechnet_mit_altem_wert(self):
        self.assertEqual(gueltiger_eintrag([E1, E2], date(2026, 10, 31)), E1)

    def test_ab_dem_stichtag_gilt_der_neue_wert(self):
        self.assertEqual(gueltiger_eintrag([E1, E2], date(2026, 11, 1)), E2)
        self.assertEqual(gueltiger_eintrag([E1, E2], date(2026, 12, 31)), E2)

    def test_reihenfolge_der_eingabe_ist_egal(self):
        self.assertEqual(gueltiger_eintrag([E2, E1], date(2026, 10, 31)), E1)

    def test_vor_dem_ersten_eintrag_gibt_es_keinen_wert(self):
        with self.assertRaises(GueltigkeitsFehler):
            gueltiger_eintrag([E1, E2], date(2025, 12, 31))

    def test_leere_liste(self):
        with self.assertRaises(GueltigkeitsFehler):
            gueltiger_eintrag([], date(2026, 1, 1))

    def test_zwei_eintraege_mit_gleichem_gueltig_ab_sind_mehrdeutig(self):
        doppelt = Eintrag(date(2026, 11, 1), Decimal("9.99"))
        with self.assertRaises(GueltigkeitsFehler):
            gueltiger_eintrag([E1, E2, doppelt], date(2026, 11, 1))

    def test_mehrdeutigkeit_nur_beim_gueltigen_datum_relevant(self):
        doppelt = Eintrag(date(2026, 11, 1), Decimal("9.99"))
        self.assertEqual(gueltiger_eintrag([E1, E2, doppelt], date(2026, 10, 1)), E1)
