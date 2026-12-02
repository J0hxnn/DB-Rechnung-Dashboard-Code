"""T-113/T-117: Ads je Produkt verteilen und DB2 rechnen (Rechenkern, handgerechnet)."""

from decimal import Decimal
from unittest import TestCase, mock

from calc.ads_verteilung import (
    Ausgabe,
    Schluessel,
    Topf,
    Verkauf,
    _standard_verteiler,
    pruefe_db2,
    verteile_ads,
)

D = Decimal


def verteiler(betrag, gewichte):
    """Test-Verteiler: Rest nach größtem Rest, Gleichstand nach Schlüssel (wie T-114)."""
    cent = int(betrag * 100)
    summe = sum(gewichte.values())
    anteile = {k: cent * g / summe for k, g in gewichte.items()}
    unten = {k: int(a) for k, a in anteile.items()}
    rest = cent - sum(unten.values())
    for k in sorted(anteile, key=lambda k: (-(anteile[k] - unten[k]), k))[:rest]:
        unten[k] += 1
    return {k: D(c) / 100 for k, c in unten.items()}


G1, G2 = Topf("gruppe", "G1"), Topf("gruppe", "G2")
K2 = Topf("kanal", "K2")

VERKAEUFE = [
    Verkauf("A", "K1", "G1", D("600"), D(6), D("100")),
    Verkauf("B", "K1", "G1", D("400"), D(2), D("50")),
    Verkauf("B", "K2", "G1", D("200"), D(1), D("20")),
    Verkauf("C", "K2", "G2", D("300"), D(3), D("-10")),
]


def rechne(ausgaben, schluessel=None, verkaeufe=None):
    return verteile_ads(
        VERKAEUFE if verkaeufe is None else verkaeufe, ausgaben, schluessel, verteiler
    )


class StandardverteilungTest(TestCase):
    ausgaben = [  # noqa: RUF012
        Ausgabe(D("30"), D(100), artikel="A"),
        Ausgabe(D("100"), D(0), topf=G1),
        Ausgabe(D("50"), D(0), topf=K2),
        Ausgabe(D("10"), D(0)),
    ]

    def test_ads_direkt_geschluesselt_und_firmenebene(self):
        e = rechne(self.ausgaben)
        a, b, c = e.artikel["A"], e.artikel["B"], e.artikel["C"]
        self.assertEqual((a.ads_direkt, a.ads_geschluesselt), (D("30"), D("50.00")))
        self.assertEqual((b.ads_direkt, b.ads_geschluesselt), (D("0"), D("70.00")))
        self.assertEqual((c.ads_direkt, c.ads_geschluesselt), (D("0"), D("30.00")))
        self.assertEqual(e.firmenebene_ads, D("10"))

    def test_db2_je_produkt(self):
        e = rechne(self.ausgaben)
        self.assertEqual(e.artikel["A"].db2, D("20.00"))  # 100 - 30 - 50
        self.assertEqual(e.artikel["B"].db2, D("0.00"))  # 70 - 70
        self.assertEqual(e.artikel["C"].db2, D("-40.00"))  # -10 - 30

    def test_summen_stimmen_ueber_alles(self):
        e = rechne(self.ausgaben)
        self.assertEqual(sum(a.db1 for a in e.artikel.values()), D("160"))
        self.assertEqual(e.ads_gesamt, D("190.00"))
        self.assertEqual(e.db2_firmenebene, D("-10"))
        self.assertEqual(
            sum(a.db2 for a in e.artikel.values()) + e.db2_firmenebene, D("-30.00")
        )
        self.assertEqual(e.db2_gesamt, D("-30.00"))  # 160 - 190

    def test_nettoumsatz_und_db1_je_artikel_ueber_alle_kanaele(self):
        e = rechne([])
        self.assertEqual(e.artikel["B"].nettoumsatz, D("600"))
        self.assertEqual(e.artikel["B"].db1, D("70"))

    def test_standard_ist_nettoumsatz_und_wird_ausgewiesen(self):
        e = rechne(self.ausgaben)
        self.assertEqual(e.artikel["A"].schluessel, ("Nettoumsatz",))
        self.assertEqual(e.artikel["B"].schluessel, ("Nettoumsatz",))
        self.assertEqual(e.artikel["B"].ads_direkt, D(0))

    def test_ohne_geschluesselte_ads_ist_der_schluessel_leer(self):
        e = rechne([Ausgabe(D("30"), D(100), artikel="A")])
        self.assertEqual(e.artikel["A"].schluessel, ())

    def test_abstimmtest(self):
        e = rechne(self.ausgaben)
        r = pruefe_db2(e, self.ausgaben)
        self.assertTrue(r.ok, r.meldung)

    def test_abstimmtest_findet_verlorene_ads(self):
        e = rechne(self.ausgaben)
        r = pruefe_db2(e, [*self.ausgaben, Ausgabe(D("1"), D(0))])
        self.assertFalse(r.ok)
        self.assertIn("1", r.meldung)


class SchluesselTest(TestCase):
    def test_stueckzahl(self):
        e = rechne([Ausgabe(D("100"), D(0), topf=G1)], {G1: Schluessel.STUECKZAHL})
        # A 6 Stück, B 3 Stück: 66,67 / 33,33 (Rest nach größtem Rest)
        self.assertEqual(e.artikel["A"].ads_geschluesselt, D("66.67"))
        self.assertEqual(e.artikel["B"].ads_geschluesselt, D("33.33"))
        self.assertEqual(e.artikel["A"].schluessel, ("Stückzahl",))

    def test_klicks_aus_den_direkten_zeilen(self):
        ausgaben = [
            Ausgabe(D("5"), D(100), artikel="A"),
            Ausgabe(D("5"), D(300), artikel="B"),
            Ausgabe(D("100"), D(0), topf=G1),
        ]
        e = rechne(ausgaben, {G1: Schluessel.KLICKS})
        self.assertEqual(e.artikel["A"].ads_geschluesselt, D("25.00"))
        self.assertEqual(e.artikel["B"].ads_geschluesselt, D("75.00"))

    def test_klicks_ohne_klicks_gehen_auf_die_firmenebene_mit_warnung(self):
        e = rechne([Ausgabe(D("100"), D(0), topf=G1)], {G1: Schluessel.KLICKS})
        self.assertEqual(e.firmenebene_ads, D("100"))
        self.assertEqual(e.artikel["A"].ads_geschluesselt, D(0))
        self.assertTrue(any("Klicks" in w for w in e.warnungen))

    def test_db1_als_schluessel_warnt_verschleiert_verluste(self):
        e = rechne([Ausgabe(D("170"), D(0), topf=G1)], {G1: Schluessel.DB1})
        self.assertEqual(e.artikel["A"].ads_geschluesselt, D("100.00"))
        self.assertEqual(e.artikel["B"].ads_geschluesselt, D("70.00"))
        self.assertTrue(any("verschleiert Verluste" in w for w in e.warnungen))
        self.assertEqual(e.artikel["A"].schluessel, ("DB1",))

    def test_db1_schluessel_gibt_negativen_db1_kein_gewicht(self):
        e = rechne([Ausgabe(D("50"), D(0), topf=K2)], {K2: Schluessel.DB1})
        self.assertEqual(e.artikel["B"].ads_geschluesselt, D("50.00"))
        self.assertEqual(e.artikel["C"].ads_geschluesselt, D(0))

    def test_standardschluessel_ohne_warnung(self):
        e = rechne([Ausgabe(D("100"), D(0), topf=G1)])
        self.assertEqual(e.warnungen, ())

    def test_schluessel_je_topf_unabhaengig(self):
        ausgaben = [Ausgabe(D("100"), D(0), topf=G1), Ausgabe(D("50"), D(0), topf=K2)]
        e = rechne(ausgaben, {G1: Schluessel.STUECKZAHL})
        self.assertEqual(e.artikel["A"].ads_geschluesselt, D("66.67"))
        # K2 bleibt beim Standard Nettoumsatz: B 200, C 300
        self.assertEqual(e.artikel["C"].ads_geschluesselt, D("30.00"))
        self.assertEqual(e.artikel["B"].schluessel, ("Nettoumsatz", "Stückzahl"))


class RandfaelleTest(TestCase):
    def test_produkt_mit_ads_aber_ohne_umsatz_hat_negativen_db2(self):
        e = rechne([Ausgabe(D("12.50"), D(40), artikel="D")])
        d = e.artikel["D"]
        self.assertEqual((d.nettoumsatz, d.db1), (D(0), D(0)))
        self.assertEqual(d.db2, D("-12.50"))

    def test_topf_ohne_mitglieder_geht_auf_die_firmenebene_mit_warnung(self):
        e = rechne([Ausgabe(D("40"), D(0), topf=Topf("gruppe", "unbekannt"))])
        self.assertEqual(e.firmenebene_ads, D("40"))
        self.assertTrue(any("unbekannt" in w for w in e.warnungen))

    def test_kampagne_auf_ein_produkt_zugeordnet_ist_direkt(self):
        e = rechne([Ausgabe(D("20"), D(0), topf=Topf("artikel", "C"))])
        self.assertEqual(e.artikel["C"].ads_direkt, D("20"))
        self.assertEqual(e.artikel["C"].ads_geschluesselt, D(0))

    def test_direkte_zuordnung_hat_vorrang_vor_dem_topf(self):
        e = rechne([Ausgabe(D("20"), D(0), artikel="A", topf=G1)])
        self.assertEqual(e.artikel["A"].ads_direkt, D("20"))
        self.assertEqual(e.artikel["B"].ads_geschluesselt, D(0))

    def test_negative_ads_gutschrift_wird_mitverteilt(self):
        e = rechne([Ausgabe(D("-10"), D(0), topf=G1)])
        self.assertEqual(sum(a.ads_geschluesselt for a in e.artikel.values()), D("-10"))

    def test_leere_eingabe(self):
        e = verteile_ads([], [], None, verteiler)
        self.assertEqual((e.artikel, e.firmenebene_ads, e.db2_gesamt), ({}, D(0), D(0)))

    def test_keine_geschluesselten_ads_ruft_den_verteiler_nicht_auf(self):
        def nie(betrag, gewichte):
            raise AssertionError("nicht erwartet")

        e = verteile_ads(VERKAEUFE, [Ausgabe(D("5"), D(0), artikel="A")], None, nie)
        self.assertEqual(e.artikel["A"].ads_direkt, D("5"))

    def test_float_wird_abgelehnt(self):
        with self.assertRaises(TypeError):
            rechne([Ausgabe(30.0, D(0), artikel="A")])
        with self.assertRaises(TypeError):
            rechne([], verkaeufe=[Verkauf("A", "K1", "G1", 600.0, D(6), D(100))])

    def test_unbekannter_topfart_wird_abgelehnt(self):
        with self.assertRaises(ValueError):
            Topf("firma", "x")

    def test_ohne_verteiler_und_ohne_modul_klare_meldung(self):
        # calc/verteilung.py gibt es inzwischen (T-114); das Fehlen wird nachgestellt.
        with (
            mock.patch("calc.ads_verteilung.import_module", side_effect=ImportError),
            self.assertRaises(ImportError) as ctx,
        ):
            verteile_ads(VERKAEUFE, [Ausgabe(D("10"), D(0), topf=G1)])
        self.assertIn("T-114", str(ctx.exception))

    def test_standardverteiler_ist_die_centgenaue_verteilung(self):
        from calc.verteilung import verteile

        self.assertIs(_standard_verteiler(), verteile)
