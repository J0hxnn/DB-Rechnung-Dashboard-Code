from decimal import Decimal
from unittest import TestCase

from calc.abstimmung import (
    Belastung,
    abstimmen,
    pruefe_einstufig_mehrstufig,
    pruefe_fixkostenblock,
    pruefe_keine_doppelbelastung,
)

D = Decimal


class FixkostenblockTest(TestCase):
    def test_summe_gleich_block_ist_ok(self):
        r = pruefe_fixkostenblock([D("1000.00"), D("250.50")], D("1250.50"))
        self.assertTrue(r.ok)
        self.assertEqual(r.differenz, D("0.00"))

    def test_ein_cent_differenz_ist_ein_fehler(self):
        r = pruefe_fixkostenblock([D("1000.00"), D("250.49")], D("1250.50"))
        self.assertFalse(r.ok)
        self.assertEqual(r.differenz, D("0.01"))
        self.assertIn("0.01", r.meldung)

    def test_nicht_zugeordnete_fixkosten_zeigen_sich_als_positive_differenz(self):
        r = pruefe_fixkostenblock([D("100")], D("150"))
        self.assertEqual(r.differenz, D("50"))

    def test_zu_viel_zugeordnet_ist_negative_differenz(self):
        r = pruefe_fixkostenblock([D("100"), D("100")], D("150"))
        self.assertEqual(r.differenz, D("-50"))
        self.assertFalse(r.ok)

    def test_leer_gegen_null_block(self):
        self.assertTrue(pruefe_fixkostenblock([], D("0")).ok)

    def test_cent_betraege_ohne_float_fehler(self):
        # 0,10 + 0,20 ist exakt 0,30 (mit float nicht).
        self.assertTrue(pruefe_fixkostenblock([D("0.10"), D("0.20")], D("0.30")).ok)


POSTEN = {"p1": D("100.00"), "p2": D("50.00")}


class DoppelbelastungTest(TestCase):
    def test_jeder_posten_einmal_voll_belastet_ist_ok(self):
        b = [
            Belastung("p1", "Firma", D("100.00")),
            Belastung("p2", "Kanal A", D("50.00")),
        ]
        self.assertTrue(pruefe_keine_doppelbelastung(POSTEN, b).ok)

    def test_verteilung_auf_mehrere_ziele_mit_gleicher_summe_ist_ok(self):
        b = [
            Belastung("p1", "Kanal A", D("60.00")),
            Belastung("p1", "Kanal B", D("40.00")),
            Belastung("p2", "Firma", D("50.00")),
        ]
        self.assertTrue(pruefe_keine_doppelbelastung(POSTEN, b).ok)

    def test_doppelt_belasteter_posten_wird_gefunden(self):
        b = [
            Belastung("p1", "Firma", D("100.00")),
            Belastung("p1", "Kanal A", D("100.00")),
            Belastung("p2", "Firma", D("50.00")),
        ]
        r = pruefe_keine_doppelbelastung(POSTEN, b)
        self.assertFalse(r.ok)
        self.assertEqual(r.doppelt, ["p1"])
        self.assertIn("p1", r.meldung)

    def test_unvollstaendig_belasteter_posten_wird_gefunden(self):
        b = [Belastung("p1", "Firma", D("100.00"))]
        r = pruefe_keine_doppelbelastung(POSTEN, b)
        self.assertFalse(r.ok)
        self.assertEqual(r.nicht_belastet, ["p2"])

    def test_teilweise_belastung_zaehlt_als_nicht_belastet(self):
        b = [Belastung("p1", "Firma", D("99.99")), Belastung("p2", "Firma", D("50.00"))]
        r = pruefe_keine_doppelbelastung(POSTEN, b)
        self.assertEqual(r.nicht_belastet, ["p1"])

    def test_belastung_unbekannter_posten_wird_gefunden(self):
        b = [
            Belastung("p1", "Firma", D("100.00")),
            Belastung("p2", "Firma", D("50.00")),
            Belastung("p9", "Firma", D("1.00")),
        ]
        r = pruefe_keine_doppelbelastung(POSTEN, b)
        self.assertFalse(r.ok)
        self.assertEqual(r.unbekannt, ["p9"])

    def test_gleicher_eintrag_doppelt_ist_doppelbelastung(self):
        b = [Belastung("p1", "Firma", D("50.00")), Belastung("p1", "Firma", D("50.00"))]
        b += [
            Belastung("p1", "Firma", D("50.00")),
            Belastung("p2", "Firma", D("50.00")),
        ]
        self.assertEqual(pruefe_keine_doppelbelastung(POSTEN, b).doppelt, ["p1"])


class EinstufigMehrstufigTest(TestCase):
    def test_gleiches_betriebsergebnis_bei_vollstaendiger_zuordnung(self):
        # Erlös 1000; Kosten gesamt 700 = Stufen 400 + 200 + 100.
        r = pruefe_einstufig_mehrstufig(
            erloese=D("1000.00"),
            gesamtkosten=D("700.00"),
            kosten_je_stufe=[D("400.00"), D("200.00"), D("100.00")],
        )
        self.assertTrue(r.ok)
        self.assertEqual(r.einstufig, D("300.00"))
        self.assertEqual(r.mehrstufig, D("300.00"))

    def test_nicht_zugeordnete_kosten_machen_den_unterschied_sichtbar(self):
        r = pruefe_einstufig_mehrstufig(
            erloese=D("1000.00"),
            gesamtkosten=D("700.00"),
            kosten_je_stufe=[D("400.00"), D("200.00")],
        )
        self.assertFalse(r.ok)
        self.assertEqual(r.differenz, D("100.00"))

    def test_doppelt_zugeordnete_kosten_machen_den_unterschied_sichtbar(self):
        r = pruefe_einstufig_mehrstufig(
            erloese=D("1000.00"),
            gesamtkosten=D("700.00"),
            kosten_je_stufe=[D("400.00"), D("200.00"), D("150.00")],
        )
        self.assertEqual(r.differenz, D("-50.00"))

    def test_ohne_stufen(self):
        r = pruefe_einstufig_mehrstufig(D("100"), D("0"), [])
        self.assertTrue(r.ok)
        self.assertEqual(r.mehrstufig, D("100"))


class AbstimmenTest(TestCase):
    def test_alles_ok(self):
        ergebnis = abstimmen(
            fixkosten_zugeordnet=[D("600.00"), D("100.00")],
            fixkostenblock=D("700.00"),
            posten={"p1": D("700.00")},
            belastungen=[Belastung("p1", "Firma", D("700.00"))],
            erloese=D("1000.00"),
            gesamtkosten=D("700.00"),
            kosten_je_stufe=[D("700.00")],
        )
        self.assertTrue(ergebnis.ok)
        self.assertEqual(len(ergebnis.pruefungen), 3)
        self.assertEqual(ergebnis.fehler, [])

    def test_ein_fehler_macht_das_gesamtergebnis_falsch_und_nennt_ihn(self):
        ergebnis = abstimmen(
            fixkosten_zugeordnet=[D("600.00")],
            fixkostenblock=D("700.00"),
            posten={"p1": D("700.00")},
            belastungen=[Belastung("p1", "Firma", D("700.00"))],
            erloese=D("1000.00"),
            gesamtkosten=D("700.00"),
            kosten_je_stufe=[D("700.00")],
        )
        self.assertFalse(ergebnis.ok)
        self.assertEqual(len(ergebnis.fehler), 1)
        self.assertIn("Fixkosten", ergebnis.fehler[0])
