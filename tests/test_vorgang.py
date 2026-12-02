"""Excel-Kette je Vorgangszeile (T-054/T-055/T-051), von Hand nachgerechnet, synthetisch."""

from decimal import Decimal
from unittest import TestCase

from calc.vorgang import ARTIKEL_VERSAND, Parameter, Vorgang, rechne_vorgaenge

D = Decimal

PARAMETER = Parameter(
    ust_satz=D("0.19"),
    provision={"AY": D("0.15"), "Shop": D("0")},
    bearbeitung_je_stueck=D("2.00"),
    rueckversand={"Deutschland": D("4.00"), "Österreich": D("6.00")},
    standardland="Deutschland",
)
OHNE_SHOP = Parameter(
    ust_satz=D("0.19"),
    provision={"AY": D("0.15"), "Shop": D("0")},
    bearbeitung_je_stueck=D("2.00"),
    rueckversand={"Deutschland": D("4.00")},
    standardland="Deutschland",
    ohne_rueckversand=frozenset({"Shop"}),
)


def zeile(**kw):
    werte = {
        "beleg": "B1",
        "kanal": "AY",
        "artikelnummer": "X-1",
        "summe_brutto": D("119.00"),
        "menge_liefer": D(2),
        "retoure_roh": D(1),
        "ek_stueck": D("10.00"),
        "sls_je_artikel": D("3.00"),
        "land": "Deutschland",
    }
    werte.update(kw)
    return Vorgang(**werte)


class EinzelzeileTest(TestCase):
    def test_teilretoure_die_ganze_kette(self):
        (e,) = rechne_vorgaenge([zeile()], PARAMETER)
        self.assertEqual(e.menge_retouren, D(1))
        self.assertEqual(e.summe_ret, D("59.50"))  # 119 / 2 * 1
        self.assertEqual(e.netto_behalten, D("50"))  # (119 - 59,5) / 1,19
        self.assertEqual(e.provision, D("7.50"))  # 50 * 0,15
        self.assertEqual(e.ek_behalten, D("10.00"))  # 10 * (2 - 1)
        self.assertEqual(
            e.sls_hinversand, D("6.00")
        )  # 3 * 2, nicht um Retoure gemindert
        self.assertEqual(e.retoure_bearbeitung, D("2.00"))  # 1 * 2
        self.assertEqual(
            e.retoure_versand, D("4.00")
        )  # Land DE, einzige Zeile des Belegs
        self.assertEqual(e.retourenkosten, D("6.00"))
        self.assertEqual(e.db, D("20.50"))  # 50 - 7,5 - 10 - 6 - 6

    def test_ohne_retoure(self):
        (e,) = rechne_vorgaenge([zeile(retoure_roh=D(0))], PARAMETER)
        self.assertEqual(e.summe_ret, D(0))
        self.assertEqual(e.netto_behalten, D("100"))
        self.assertEqual(e.provision, D("15.00"))
        self.assertEqual(e.ek_behalten, D("20.00"))
        self.assertEqual(e.retourenkosten, D(0))
        self.assertEqual(e.db, D("100") - D("15") - D("20") - D("6"))

    def test_vollretoure_gibt_negativen_db(self):
        (e,) = rechne_vorgaenge([zeile(retoure_roh=D(2))], PARAMETER)
        self.assertEqual(e.netto_behalten, D(0))
        self.assertEqual(e.provision, D(0))
        self.assertEqual(e.ek_behalten, D(0))  # Ware geht komplett zurück
        self.assertEqual(e.sls_hinversand, D("6.00"))  # Hinversand bleibt
        self.assertEqual(e.retourenkosten, D("8.00"))  # 2 * 2 + 4,00
        self.assertEqual(e.db, D("-14.00"))

    def test_retoure_ist_auf_die_liefermenge_begrenzt(self):
        (e,) = rechne_vorgaenge([zeile(retoure_roh=D(5))], PARAMETER)
        self.assertEqual(e.menge_retouren, D(2))

    def test_liefermenge_null_gibt_keine_retourenanteile(self):
        (e,) = rechne_vorgaenge([zeile(menge_liefer=D(0), retoure_roh=D(3))], PARAMETER)
        self.assertEqual(e.menge_retouren, D(0))
        self.assertEqual(e.summe_ret, D(0))
        self.assertEqual(e.retourenkosten, D(0))

    def test_versandposition_hat_keinen_hinversand(self):
        (e,) = rechne_vorgaenge(
            [zeile(artikelnummer=ARTIKEL_VERSAND, ek_stueck=D(0), retoure_roh=D(0))],
            PARAMETER,
        )
        self.assertEqual(e.sls_hinversand, D(0))

    def test_fehlender_hinversand_zaehlt_null(self):
        (e,) = rechne_vorgaenge(
            [zeile(sls_je_artikel=None, retoure_roh=D(0))], PARAMETER
        )
        self.assertEqual(e.sls_hinversand, D(0))

    def test_eigener_shop_ohne_provision(self):
        (e,) = rechne_vorgaenge([zeile(kanal="Shop")], PARAMETER)
        self.assertEqual(e.provision, D(0))

    def test_unbekanntes_land_rechnet_wie_das_standardland(self):
        a = rechne_vorgaenge([zeile(land="unbekannt")], PARAMETER)[0]
        b = rechne_vorgaenge([zeile(land="Deutschland")], PARAMETER)[0]
        self.assertEqual(a.retoure_versand, b.retoure_versand)

    def test_anderes_land_hat_eigenen_rueckversand(self):
        (e,) = rechne_vorgaenge([zeile(land="Österreich")], PARAMETER)
        self.assertEqual(e.retoure_versand, D("6.00"))

    def test_unbekannter_kanal_wird_abgelehnt(self):
        with self.assertRaises(ValueError) as ctx:
            rechne_vorgaenge([zeile(kanal="Neu")], PARAMETER)
        self.assertIn("Neu", str(ctx.exception))

    def test_ergebnis_bleibt_ungerundet(self):
        (e,) = rechne_vorgaenge(
            [zeile(summe_brutto=D("10.00"), menge_liefer=D(1), retoure_roh=D(0))],
            PARAMETER,
        )
        self.assertEqual(e.netto_behalten, D("10.00") / D("1.19"))
        self.assertGreater(len(str(e.netto_behalten).split(".")[1]), 2)

    def test_float_wird_abgelehnt(self):
        with self.assertRaises(TypeError):
            rechne_vorgaenge([zeile(summe_brutto=119.0)], PARAMETER)


class BelegTest(TestCase):
    def test_rueckversand_wird_nach_retourenmenge_auf_die_belegzeilen_verteilt(self):
        a = zeile(retoure_roh=D(1))
        b = zeile(
            artikelnummer="X-2",
            summe_brutto=D("119.00"),
            menge_liefer=D(3),
            retoure_roh=D(3),
        )
        ea, eb = rechne_vorgaenge([a, b], PARAMETER)
        self.assertEqual(ea.retoure_versand, D("1.00"))  # 4,00 * 1 / 4
        self.assertEqual(eb.retoure_versand, D("3.00"))  # 4,00 * 3 / 4
        self.assertEqual(ea.retoure_versand + eb.retoure_versand, D("4.00"))
        self.assertEqual(
            eb.db, D("-18.00")
        )  # Netto 0, Hinversand 9, Retourenkosten 6 + 3

    def test_andere_belege_verteilen_getrennt(self):
        a = zeile(beleg="B1", retoure_roh=D(1))
        b = zeile(beleg="B2", retoure_roh=D(1))
        ea, eb = rechne_vorgaenge([a, b], PARAMETER)
        self.assertEqual(ea.retoure_versand, D("4.00"))
        self.assertEqual(eb.retoure_versand, D("4.00"))

    def test_reihenfolge_des_ergebnisses_entspricht_der_eingabe(self):
        zeilen = [zeile(beleg=f"B{i}", artikelnummer=f"A{i}") for i in range(5)]
        ergebnis = rechne_vorgaenge(zeilen, PARAMETER)
        self.assertEqual(len(ergebnis), 5)

    def test_leere_eingabe(self):
        self.assertEqual(rechne_vorgaenge([], PARAMETER), [])


class KanalOhneRueckversandTest(TestCase):
    """Die Excel rechnet bis April für Shopify und Avocado Store keinen Rückversand."""

    def test_kanal_ohne_rueckversand_zahlt_nur_die_bearbeitung(self):
        (e,) = rechne_vorgaenge([zeile(kanal="Shop")], OHNE_SHOP)
        self.assertEqual(e.retoure_versand, D(0))
        self.assertEqual(e.retoure_bearbeitung, D("2.00"))
        self.assertEqual(e.retourenkosten, D("2.00"))

    def test_andere_kanaele_zahlen_weiter_rueckversand(self):
        (e,) = rechne_vorgaenge([zeile(kanal="AY")], OHNE_SHOP)
        self.assertEqual(e.retoure_versand, D("4.00"))

    def test_standard_ist_rueckversand_fuer_alle(self):
        self.assertEqual(
            Parameter.__dataclass_fields__["ohne_rueckversand"].default, frozenset()
        )
