from decimal import Decimal
from unittest import TestCase

from calc.bestellung import Bestellung, Gebuehr, berechne, gebuehr_betrag

D = Decimal


def basis(**kw):
    werte = {
        "warenerloes": D("100.00"),
        "wareneinsatz": D("40.00"),
        "versand_erloes": D("5.00"),
        "versandkosten": D("6.00"),
        "provision": Gebuehr(satz=D("0.1000")),
        "zahlungsgebuehr": Gebuehr(satz=D("0.0150"), pauschale=D("0.35")),
    }
    werte.update(kw)
    return Bestellung(**werte)


class NormaleBestellungTest(TestCase):
    def test_erloes_und_db(self):
        e = berechne(basis())
        self.assertEqual(e.erloes, D("105.00"))
        self.assertEqual(e.provision, D("10.50"))
        self.assertEqual(e.zahlungsgebuehr, D("1.93"))  # 1,575 + 0,35 = 1,925 -> 1,93
        self.assertEqual(
            e.db, D("105.00") - D("40.00") - D("6.00") - D("10.50") - D("1.93")
        )
        self.assertEqual(e.db, D("46.57"))

    def test_versand_wird_getrennt_ausgewiesen(self):
        e = berechne(basis())
        self.assertEqual(e.versand_erloes, D("5.00"))
        self.assertEqual(e.versandkosten, D("6.00"))
        self.assertEqual(e.versand_saldo, D("-1.00"))

    def test_rabatt_mindert_den_erloes_vor_db_und_bleibt_sichtbar(self):
        e = berechne(basis(rabatt=D("10.00")))
        self.assertEqual(e.rabatt, D("10.00"))
        self.assertEqual(e.erloes_nach_rabatt, D("90.00"))
        self.assertEqual(e.erloes, D("95.00"))
        # Provision auf den Erlös nach Rabatt inkl. Versand
        self.assertEqual(e.provision, D("9.50"))

    def test_ohne_retoure_und_rabatt_sind_die_posten_null(self):
        e = berechne(basis())
        self.assertEqual((e.rabatt, e.retoure), (D("0.00"), D("0.00")))


class RetoureTest(TestCase):
    def test_vollstaendig_erstattete_bestellung_hat_null_erloes_und_negativen_db(self):
        e = berechne(
            basis(
                wareneinsatz=D("40.00"),
                wareneinsatz_retour=D("40.00"),
                erstattung_ware=D("100.00"),
                erstattung_versand=D("5.00"),
            )
        )
        self.assertEqual(e.erloes, D("0.00"))
        self.assertEqual(e.retoure, D("105.00"))
        # Versand, Zahlungs- und Provisionskosten der Ursprungsbestellung bleiben
        self.assertEqual(e.versandkosten, D("6.00"))
        self.assertEqual(e.provision, D("10.50"))
        self.assertEqual(e.zahlungsgebuehr, D("1.93"))
        self.assertEqual(e.db, D("-18.43"))
        self.assertLess(e.db, 0)

    def test_teilretoure_mindert_den_erloes(self):
        e = berechne(basis(erstattung_ware=D("30.00")))
        self.assertEqual(e.erloes, D("75.00"))

    def test_gebuehren_bleiben_nach_retoure_unveraendert(self):
        vorher = berechne(basis())
        nachher = berechne(basis(erstattung_ware=D("100.00")))
        self.assertEqual(vorher.provision, nachher.provision)
        self.assertEqual(vorher.zahlungsgebuehr, nachher.zahlungsgebuehr)

    def test_wareneinsatz_nur_bei_rueckbuchung_gemindert(self):
        ohne = berechne(basis(erstattung_ware=D("100.00")))
        mit = berechne(
            basis(erstattung_ware=D("100.00"), wareneinsatz_retour=D("40.00"))
        )
        self.assertEqual(mit.db - ohne.db, D("40.00"))

    def test_erstattung_ueber_den_erloes_hinaus_wird_abgelehnt(self):
        with self.assertRaises(ValueError):
            berechne(basis(erstattung_ware=D("100.01")))
        with self.assertRaises(ValueError):
            berechne(basis(erstattung_versand=D("5.01")))

    def test_rueckbuchung_ueber_den_wareneinsatz_hinaus_wird_abgelehnt(self):
        with self.assertRaises(ValueError):
            berechne(basis(wareneinsatz_retour=D("40.01")))


class GebuehrTest(TestCase):
    def test_ist_wert_hat_vorrang_vor_der_regel(self):
        g = Gebuehr(satz=D("0.10"), ist=D("12.34"))
        self.assertEqual(gebuehr_betrag(g, D("105.00")), D("12.34"))

    def test_ist_wert_null_zaehlt_als_ist_wert(self):
        g = Gebuehr(satz=D("0.10"), ist=D("0.00"))
        self.assertEqual(gebuehr_betrag(g, D("105.00")), D("0.00"))

    def test_regel_satz_mal_bemessung_plus_pauschale(self):
        g = Gebuehr(satz=D("0.0149"), pauschale=D("0.35"))
        self.assertEqual(gebuehr_betrag(g, D("100.00")), D("1.84"))  # 1,49 + 0,35

    def test_regel_rundet_halbe_cent_weg_von_null(self):
        self.assertEqual(gebuehr_betrag(Gebuehr(satz=D("0.005")), D("1.00")), D("0.01"))

    def test_ohne_ist_und_regel_gibt_null(self):
        self.assertEqual(gebuehr_betrag(Gebuehr(), D("100.00")), D("0.00"))

    def test_ist_wert_in_der_bestellung(self):
        e = berechne(basis(provision=Gebuehr(satz=D("0.10"), ist=D("9.99"))))
        self.assertEqual(e.provision, D("9.99"))


class EingabeTest(TestCase):
    def test_float_wird_abgelehnt(self):
        with self.assertRaises(TypeError):
            berechne(basis(warenerloes=100.0))
        with self.assertRaises(TypeError):
            berechne(basis(provision=Gebuehr(satz=0.1)))

    def test_negative_betraege_werden_abgelehnt(self):
        for feld in (
            "warenerloes",
            "wareneinsatz",
            "versand_erloes",
            "versandkosten",
            "rabatt",
        ):
            with self.subTest(feld=feld), self.assertRaises(ValueError):
                berechne(basis(**{feld: D("-1.00")}))

    def test_rabatt_ueber_warenerloes_wird_abgelehnt(self):
        with self.assertRaises(ValueError):
            berechne(basis(rabatt=D("100.01")))

    def test_bearbeitungskosten_bleiben_in_den_kosten(self):
        e = berechne(basis(bearbeitungskosten=D("2.00")))
        self.assertEqual(e.bearbeitungskosten, D("2.00"))
        self.assertEqual(e.db, D("44.57"))
