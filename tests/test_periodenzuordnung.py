from datetime import UTC, datetime
from unittest import TestCase

from calc.periodenzuordnung import (
    AKTIVE_REGEL,
    REGEL_BESTAETIGT,
    Regel,
    Vorgang,
    periode_zuordnen,
)

BESTELLUNG = datetime(2026, 11, 30, 18, 0)
RETOURE = datetime(2026, 12, 5, 10, 0)


class RetoureUeberDenMonatswechselTest(TestCase):
    def test_bestellung_am_30_11_liegt_im_november(self):
        v = Vorgang(Vorgang.Art.BESTELLUNG, BESTELLUNG)
        for regel in Regel:
            self.assertEqual(periode_zuordnen(v, regel), (2026, 11))

    def test_retoure_am_05_12_nach_buchungsmonat_im_dezember(self):
        v = Vorgang(Vorgang.Art.RETOURE, RETOURE, ursprung=BESTELLUNG)
        self.assertEqual(periode_zuordnen(v, Regel.BUCHUNGSMONAT), (2026, 12))

    def test_retoure_am_05_12_nach_ursprungsmonat_im_november(self):
        v = Vorgang(Vorgang.Art.RETOURE, RETOURE, ursprung=BESTELLUNG)
        self.assertEqual(periode_zuordnen(v, Regel.URSPRUNGSMONAT), (2026, 11))

    def test_retoure_im_selben_monat_ist_bei_beiden_regeln_gleich(self):
        v = Vorgang(Vorgang.Art.RETOURE, datetime(2026, 11, 10), ursprung=BESTELLUNG)
        self.assertEqual(
            periode_zuordnen(v, Regel.BUCHUNGSMONAT),
            periode_zuordnen(v, Regel.URSPRUNGSMONAT),
        )

    def test_retoure_ohne_ursprung_bei_ursprungsregel_wird_abgelehnt(self):
        with self.assertRaises(ValueError):
            periode_zuordnen(
                Vorgang(Vorgang.Art.RETOURE, RETOURE), Regel.URSPRUNGSMONAT
            )

    def test_retoure_ohne_ursprung_bei_buchungsregel_ist_ok(self):
        self.assertEqual(
            periode_zuordnen(
                Vorgang(Vorgang.Art.RETOURE, RETOURE), Regel.BUCHUNGSMONAT
            ),
            (2026, 12),
        )

    def test_ursprung_bei_bestellung_wird_ignoriert(self):
        v = Vorgang(Vorgang.Art.BESTELLUNG, BESTELLUNG, ursprung=datetime(2020, 1, 1))
        self.assertEqual(periode_zuordnen(v, Regel.URSPRUNGSMONAT), (2026, 11))


class ZeitzoneTest(TestCase):
    def test_31_um_2330_utc_gehoert_in_den_naechsten_monat(self):
        v = Vorgang(Vorgang.Art.BESTELLUNG, datetime(2026, 1, 31, 23, 30, tzinfo=UTC))
        self.assertEqual(periode_zuordnen(v, Regel.BUCHUNGSMONAT), (2026, 2))

    def test_31_um_2330_ohne_zeitzone_bleibt_im_monat(self):
        v = Vorgang(Vorgang.Art.BESTELLUNG, datetime(2026, 1, 31, 23, 30))
        self.assertEqual(periode_zuordnen(v, Regel.BUCHUNGSMONAT), (2026, 1))

    def test_ursprung_wird_in_ortszeit_gelesen(self):
        v = Vorgang(
            Vorgang.Art.RETOURE,
            datetime(2026, 3, 5),
            ursprung=datetime(2026, 1, 31, 23, 30, tzinfo=UTC),
        )
        self.assertEqual(periode_zuordnen(v, Regel.URSPRUNGSMONAT), (2026, 2))


class AktiveRegelTest(TestCase):
    def test_aktive_regel_ist_gesetzt_und_noch_nicht_bestaetigt(self):
        self.assertIsInstance(AKTIVE_REGEL, Regel)
        self.assertFalse(REGEL_BESTAETIGT)

    def test_ohne_regel_gilt_die_aktive(self):
        v = Vorgang(Vorgang.Art.RETOURE, RETOURE, ursprung=BESTELLUNG)
        self.assertEqual(periode_zuordnen(v), periode_zuordnen(v, AKTIVE_REGEL))
