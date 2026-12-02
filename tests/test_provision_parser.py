"""T-099: Provisionsabrechnung (Avocado/Stripe) lesen, synthetisch im Aufbau der echten Datei."""

import datetime as dt
from decimal import Decimal
from unittest import TestCase

from calc.provision import (
    ABSCHNITTE,
    AbrechnungsFehler,
    lese_provisionsabrechnung,
    pruefe_abrechnung,
)

D = Decimal


def n(x):
    """Zahl für den Rechenkern: Decimal (Gleitkomma über repr, so wie der Import es tut)."""
    return D(repr(x)) if isinstance(x, float) else x


KOPF = [
    "Gebucht", "Provisionsabrechnung", "Abrechnungsdatum", "Auszahlungsbeleg",
    "Auszahlungsdatum", "Bestellnummer", "Kunde", "Lieferland", "Transaktionstyp",
    "Status", "Beschreibung", "GTIN", "Warenwert", "Provision %", "USt %",
    "Provision € (inkl. USt)",
]  # fmt: skip
TITEL = (
    "Provisionsabrechnung (Stripe) für den Zeitraum vom 01. bis 30. November 2026"
    " - Detailaufschlüsselung"
)
TAG = dt.datetime(2026, 11, 5)


def leer():
    return [None] * 16


def kopf_zeile():
    return list(KOPF)


def datenzeile(bestell, warenwert, brutto, typ="Gutschrift", status="Ware verschickt", land="DE",
               nummer="S100", gtin="4000000000001"):  # fmt: skip
    z = leer()
    z[0:6] = [
        TAG,
        nummer,
        dt.datetime(2026, 12, 1),
        "A900",
        dt.datetime(2026, 12, 3),
        bestell,
    ]
    z[6] = "ERFUNDENER KUNDENNAME"  # darf nirgends landen
    z[7:12] = [land, typ, status, "Testprodukt", gtin]
    z[12:16] = [n(warenwert), D("0.185"), D("0.19"), n(brutto)]
    return z


def summe(label, warenwert, provision):
    z = leer()
    z[0] = label
    z[12], z[15] = n(warenwert), n(provision)
    return z


def abschnitt(titel, zeilen, zw_warenwert, zw_provision):
    return [
        [titel] + [None] * 15,
        leer(),
        kopf_zeile(),
        leer(),
        *zeilen,
        leer(),
        summe("Zwischensumme:", zw_warenwert, zw_provision),
        leer(),
    ]


def schlusszeilen(warenwert, provision, abgezogen=None, rechnung=None):
    gesamt = summe("Gesamt:", warenwert, provision)
    abz = leer()  # wie in der echten Datei: der Betrag steht in der Provisionsspalte
    abz[0] = f"Abgezogene Provision auf {warenwert}".replace(".", ",")
    abz[15] = n(provision if abgezogen is None else abgezogen)
    rech = leer()
    rech[0], rech[15] = (
        "Rechnungsbetrag:",
        n(provision if rechnung is None else rechnung),
    )
    return [gesamt, leer(), abz, leer(), rech]


def tabelle(**kw):
    """Gültige Abrechnung: 2 versendet (150 / 33,03), 1 Erstattung (-40 / -8,81), 1 Storno (20 / 4,40)."""
    rows = [leer(), [TITEL] + [None] * 15, leer(), leer()]
    rows += abschnitt(
        "Versendete Artikel",
        [datenzeile("b1", 100.0, 22.02), datenzeile("b2", 50.0, 11.01)],
        kw.get("zw1_w", 150.0),
        kw.get("zw1_p", 33.03),
    )
    rows += abschnitt(
        "Rückabgewickelte Artikel",
        [datenzeile("b1", -40.0, -8.81, "Belastung", "Retoure angekommen")],
        -40.0,
        -8.81,
    )
    rows += abschnitt(
        "Nicht verfügbare Artikel (Händlerstorno)",
        [datenzeile("b3", 20.0, 4.40, "Belastung", "Storniert durch Händler")],
        20.0,
        4.40,
    )
    rows += schlusszeilen(
        kw.get("ges_w", 130.0),
        kw.get("ges_p", 28.62),
        kw.get("abgezogen"),
        kw.get("rechnung"),
    )
    return rows


class LesenTest(TestCase):
    def test_kopfdaten_und_zeitraum(self):
        a = lese_provisionsabrechnung(tabelle())
        self.assertEqual(a.nummer, "S100")
        self.assertEqual(
            (a.zeitraum_von, a.zeitraum_bis),
            (dt.date(2026, 11, 1), dt.date(2026, 11, 30)),
        )

    def test_abschnitte_nach_ueberschrift_nicht_nach_status(self):
        a = lese_provisionsabrechnung(tabelle())
        self.assertEqual(
            [(z.bestellnummer, z.abschnitt) for z in a.zeilen],
            [
                ("b1", "versendet"),
                ("b2", "versendet"),
                ("b1", "rueckabgewickelt"),
                ("b3", "nicht_verfuegbar"),
            ],
        )
        self.assertEqual(
            set(ABSCHNITTE.values()),
            {"versendet", "rueckabgewickelt", "nicht_verfuegbar"},
        )

    def test_felder_und_vorzeichen(self):
        a = lese_provisionsabrechnung(tabelle())
        z = a.zeilen[2]
        self.assertEqual((z.warenwert, z.provision_brutto), (D("-40"), D("-8.81")))
        self.assertEqual((z.provision_satz, z.ust_satz), (D("0.185"), D("0.19")))
        self.assertEqual(
            (z.transaktionstyp, z.status, z.lieferland, z.gtin),
            ("Belastung", "Retoure angekommen", "DE", "4000000000001"),
        )
        self.assertEqual(
            (z.gebucht, z.abrechnungsnummer, z.auszahlungsbeleg),
            (dt.date(2026, 11, 5), "S100", "A900"),
        )
        self.assertEqual(z.auszahlungsdatum, dt.date(2026, 12, 3))

    def test_zeilennummern_der_datei(self):
        a = lese_provisionsabrechnung(tabelle())
        self.assertEqual(
            a.zeilen[0].zeile, 9
        )  # wie in der echten Datei: erste Datenzeile = 9

    def test_kunde_wird_nicht_gelesen_und_nicht_gespeichert(self):
        a = lese_provisionsabrechnung(tabelle())
        text = repr(a) + "".join(repr(z) for z in a.zeilen)
        self.assertNotIn("KUNDENNAME", text)
        self.assertNotIn("kunde", {f for f in a.zeilen[0].__dataclass_fields__})

    def test_beträge_ohne_gleitkommarest(self):
        a = lese_provisionsabrechnung(tabelle())
        self.assertEqual(
            a.zeilen[0].provision_satz, D("0.185")
        )  # nicht 0.18500000000000000222
        self.assertEqual(a.zeilen[0].provision_brutto, D("22.02"))

    def test_summen_der_datei(self):
        a = lese_provisionsabrechnung(tabelle())
        self.assertEqual(a.zwischensummen["versendet"], (D("150"), D("33.03")))
        self.assertEqual(a.zwischensummen["rueckabgewickelt"], (D("-40"), D("-8.81")))
        self.assertEqual(
            (a.gesamt_warenwert, a.gesamt_provision), (D("130"), D("28.62"))
        )
        self.assertEqual(
            (a.abgezogene_provision, a.rechnungsbetrag), (D("28.62"), D("28.62"))
        )

    def test_texte_im_datum_werden_gelesen(self):
        t = tabelle()
        t[8][0] = "05.11.2026"
        self.assertEqual(
            lese_provisionsabrechnung(t).zeilen[0].gebucht, dt.date(2026, 11, 5)
        )

    def test_leere_zeilen_und_kurze_zeilen(self):
        t = [
            z[:12] if i % 5 == 0 and not any(z) else z for i, z in enumerate(tabelle())
        ]
        self.assertEqual(len(lese_provisionsabrechnung(t).zeilen), 4)


class NettoTest(TestCase):
    def test_netto_je_zeile_ist_ungerundet(self):
        z = lese_provisionsabrechnung(tabelle()).zeilen[0]
        self.assertEqual(z.provision_netto, D("22.02") / D("1.19"))
        self.assertGreater(len(str(z.provision_netto).split(".")[1]), 2)

    def test_netto_der_abrechnung_wird_erst_als_summe_gerundet(self):
        a = lese_provisionsabrechnung(tabelle())
        self.assertEqual(a.netto_gesamt, D("24.05"))  # 28,62 / 1,19 = 24,0504...
        self.assertEqual(a.ust_gesamt, D("4.57"))
        self.assertEqual(a.netto_gesamt + a.ust_gesamt, D("28.62"))

    def test_erstattungen_sind_negative_kosten(self):
        a = lese_provisionsabrechnung(tabelle())
        self.assertLess(a.zeilen[2].provision_netto, 0)
        je = a.netto_je_abschnitt
        self.assertEqual(je["rueckabgewickelt"], D("-7.40"))  # -8,81 / 1,19
        self.assertEqual(je["versendet"], D("27.76"))

    def test_netto_je_bestellnummer_summiert_alle_zeilen(self):
        a = lese_provisionsabrechnung(tabelle())
        je = a.netto_je_bestellung
        self.assertEqual(sorted(je), ["b1", "b2", "b3"])
        self.assertEqual(je["b1"], (D("22.02") - D("8.81")) / D("1.19"))  # ungerundet
        self.assertEqual(
            sum(je.values()).quantize(D("0.01")), D("24.05")
        )  # erst die Summe runden

    def test_mehrere_ust_saetze_werden_je_satz_gerundet(self):
        t = tabelle()
        t[8][14] = D("0.07")  # eine Zeile mit anderem Steuersatz
        a = lese_provisionsabrechnung(t)
        erwartet = (
            D("22.02") / D("1.07")
            + D("11.01") / D("1.19")
            + D("-8.81") / D("1.19")
            + D("4.40") / D("1.19")
        )
        self.assertEqual(
            a.netto_gesamt,
            (D("22.02") / D("1.07")).quantize(D("0.01"))
            + (D("6.60") / D("1.19")).quantize(D("0.01")),
        )
        self.assertAlmostEqual(float(a.netto_gesamt), float(erwartet), delta=0.02)


class KontrollsummenTest(TestCase):
    def meldungen(self, **kw):
        return pruefe_abrechnung(lese_provisionsabrechnung(tabelle(**kw)))

    def test_stimmige_abrechnung_hat_keine_fehler(self):
        m = self.meldungen()
        self.assertEqual([x for x in m if x.schwere == "fehler"], [])

    def test_zwischensumme_weicht_ab(self):
        m = [x for x in self.meldungen(zw1_p=33.04) if x.schwere == "fehler"]
        self.assertTrue(any("Versendete" in x.text and "0,01" in x.text for x in m), m)

    def test_warenwert_zwischensumme_weicht_ab(self):
        m = [x for x in self.meldungen(zw1_w=151.0) if x.schwere == "fehler"]
        self.assertTrue(any("Warenwert" in x.text for x in m), m)

    def test_gesamt_weicht_ab(self):
        m = [x for x in self.meldungen(ges_p=28.63) if x.schwere == "fehler"]
        self.assertTrue(any("Gesamt" in x.text for x in m), m)

    def test_rechnungsbetrag_weicht_ab(self):
        m = [x for x in self.meldungen(rechnung=28.60) if x.schwere == "fehler"]
        self.assertTrue(any("Rechnungsbetrag" in x.text for x in m), m)

    def test_abgezogene_provision_weicht_ab(self):
        m = [x for x in self.meldungen(abgezogen=28.60) if x.schwere == "fehler"]
        self.assertTrue(any("Abgezogene" in x.text for x in m), m)

    def test_zeile_weicht_von_warenwert_mal_satz_ab_ist_eine_warnung(self):
        t = tabelle()
        t[8][15] = D("22.03")
        m = pruefe_abrechnung(lese_provisionsabrechnung(t))
        self.assertTrue(any(x.schwere == "warnung" and x.zeile == 9 for x in m), m)

    def test_haendlerstorno_abschnitt_wird_markiert(self):
        m = [x for x in self.meldungen() if x.schwere == "hinweis"]
        self.assertEqual(len(m), 1)
        self.assertIn("Händlerstorno", m[0].text)
        self.assertIn("positiv", m[0].text)

    def test_kein_hinweis_ohne_positive_stornoprovision(self):
        t = tabelle()
        for i, z in enumerate(t):
            if z[5] == "b3":
                t[i] = datenzeile(
                    "b3", -20.0, -4.40, "Belastung", "Storniert durch Händler"
                )
            if z[0] == "Zwischensumme:" and z[12] == 20.0:
                z[12], z[15] = D("-20.0"), D("-4.40")
        m = [
            x
            for x in pruefe_abrechnung(lese_provisionsabrechnung(t))
            if x.schwere == "hinweis"
        ]
        self.assertEqual(m, [])


class FehlerTest(TestCase):
    def test_unbekannter_abschnitt(self):
        t = tabelle()
        t[4][0] = "Sonstige Artikel"
        with self.assertRaises(AbrechnungsFehler) as ctx:
            lese_provisionsabrechnung(t)
        self.assertIn("Sonstige Artikel", str(ctx.exception))

    def test_pflichtspalte_fehlt(self):
        t = tabelle()
        t[6] = [k for k in KOPF if k != "Warenwert"] + [None]
        with self.assertRaises(AbrechnungsFehler) as ctx:
            lese_provisionsabrechnung(t)
        self.assertIn("Warenwert", str(ctx.exception))

    def test_zeitraum_nicht_lesbar(self):
        t = tabelle()
        t[1][0] = "Irgendein Titel"
        with self.assertRaises(AbrechnungsFehler) as ctx:
            lese_provisionsabrechnung(t)
        self.assertIn("Zeitraum", str(ctx.exception))

    def test_mehrere_abrechnungsnummern(self):
        t = tabelle()
        t[8][1] = "S999"
        with self.assertRaises(AbrechnungsFehler) as ctx:
            lese_provisionsabrechnung(t)
        self.assertIn("S999", str(ctx.exception))

    def test_satz_ueber_eins_wird_abgelehnt(self):
        t = tabelle()
        t[8][13] = D("18.5")
        with self.assertRaises(AbrechnungsFehler):
            lese_provisionsabrechnung(t)

    def test_betrag_kein_zahlwert(self):
        t = tabelle()
        t[8][12] = "abc"
        with self.assertRaises(AbrechnungsFehler) as ctx:
            lese_provisionsabrechnung(t)
        self.assertIn("Zeile 9", str(ctx.exception))

    def test_datum_nicht_lesbar(self):
        t = tabelle()
        t[8][0] = "kein Datum"
        with self.assertRaises(AbrechnungsFehler) as ctx:
            lese_provisionsabrechnung(t)
        self.assertIn("Zeile 9", str(ctx.exception))

    def test_unerwartete_zeile_im_abschnitt(self):
        t = tabelle()
        z = leer()
        z[10] = "irgendwas"
        t.insert(9, z)
        with self.assertRaises(AbrechnungsFehler):
            lese_provisionsabrechnung(t)

    def test_leere_datei_und_datei_ohne_abschnitt(self):
        for t in ([], [leer()], [[TITEL] + [None] * 15]):
            with self.subTest(t=t), self.assertRaises(AbrechnungsFehler):
                lese_provisionsabrechnung(t)

    def test_summenzeilen_fehlen(self):
        t = [z for z in tabelle() if z[0] not in ("Gesamt:",)]
        a = lese_provisionsabrechnung(t)
        m = pruefe_abrechnung(a)
        self.assertTrue(any(x.schwere == "fehler" and "Gesamt" in x.text for x in m))
