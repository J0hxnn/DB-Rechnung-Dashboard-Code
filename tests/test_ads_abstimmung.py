import random
from decimal import Decimal
from unittest import TestCase

from calc.ads_abstimmung import AdsBuchung, stimme_ab
from calc.verteilung import verteile

D = Decimal
SAETZE = {"s1": D("100.00"), "s2": D("50.00"), "s3": D("25.50")}


def b(satz, art, betrag, ziel="x"):
    return AdsBuchung(satz, art, ziel, D(betrag))


class StimmtTest(TestCase):
    def test_alles_zugeordnet_ist_ok_und_abschlussfaehig(self):
        r = stimme_ab(
            SAETZE,
            [
                b("s1", "direkt", "100.00", "A-1"),
                b("s2", "geschluesselt", "30.00", "A-1"),
                b("s2", "geschluesselt", "20.00", "A-2"),
                b("s3", "firma", "25.50"),
            ],
        )
        self.assertTrue(r.ok)
        self.assertTrue(r.abschlussfaehig)
        self.assertEqual(r.differenz, D(0))
        self.assertEqual(
            (r.summe_ads, r.summe_direkt, r.summe_geschluesselt, r.summe_firma),
            (D("175.50"), D("100.00"), D("50.00"), D("25.50")),
        )
        self.assertEqual(r.meldungen, [])

    def test_nicht_zugeordnet_blockiert_den_abschluss(self):
        r = stimme_ab(
            SAETZE,
            [
                b("s1", "direkt", "100.00"),
                b("s2", "nicht_zugeordnet", "50.00"),
                b("s3", "direkt", "25.50"),
            ],
        )
        self.assertFalse(r.abschlussfaehig)
        self.assertFalse(r.ok)  # Hinweis wird als Meldung geführt
        self.assertEqual(r.differenz, D(0))  # Summen stimmen trotzdem
        self.assertEqual(r.summe_nicht_zugeordnet, D("50.00"))
        self.assertTrue(any("nicht zugeordnet" in m for m in r.meldungen))

    def test_firmenebene_bewusst_gebucht_blockiert_nicht(self):
        r = stimme_ab({"s1": D("10.00")}, [b("s1", "firma", "10.00")])
        self.assertTrue(r.abschlussfaehig)

    def test_leere_periode_ist_ok(self):
        r = stimme_ab({}, [])
        self.assertTrue(r.abschlussfaehig)
        self.assertEqual(r.summe_ads, D(0))


class FehlerTest(TestCase):
    def test_satz_doppelt_verteilt(self):
        r = stimme_ab(
            {"s1": D("10.00")},
            [b("s1", "direkt", "10.00"), b("s1", "geschluesselt", "10.00")],
        )
        self.assertFalse(r.ok)
        self.assertEqual(r.doppelt, ["s1"])
        self.assertEqual(r.differenz, D("10.00"))  # zu viel verbucht
        self.assertFalse(r.abschlussfaehig)

    def test_satz_gar_nicht_verteilt(self):
        r = stimme_ab({"s1": D("10.00"), "s2": D("5.00")}, [b("s1", "direkt", "10.00")])
        self.assertEqual(r.nicht_verteilt, ["s2"])
        self.assertEqual(r.differenz, D("-5.00"))  # Ads fehlen
        self.assertFalse(r.abschlussfaehig)

    def test_ein_cent_abweichung_wird_gefunden(self):
        r = stimme_ab({"s1": D("10.00")}, [b("s1", "direkt", "9.99")])
        self.assertEqual(r.differenz, D("-0.01"))
        self.assertEqual(r.nicht_verteilt, ["s1"])
        self.assertFalse(r.ok)

    def test_buchung_auf_unbekannten_satz(self):
        r = stimme_ab(
            {"s1": D("10.00")}, [b("s1", "direkt", "10.00"), b("zz", "direkt", "1.00")]
        )
        self.assertEqual(r.unbekannt, ["zz"])
        self.assertFalse(r.abschlussfaehig)

    def test_buchung_validiert_eingaben(self):
        with self.assertRaises(ValueError):
            AdsBuchung("s1", "irgendwas", "x", D("1.00"))
        with self.assertRaises(TypeError):
            AdsBuchung("s1", "direkt", "x", 1.0)
        with self.assertRaises(TypeError):
            AdsBuchung("s1", "direkt", "x", True)


class EigenschaftenTest(TestCase):
    """Zufällige Perioden: Verteilt man jeden Satz mit calc.verteilung, stimmt die Abstimmung immer."""

    def test_geschluesselte_verteilung_stimmt_immer_ab(self):
        rnd = random.Random(115)
        for _ in range(300):
            saetze = {
                f"s{i}": D(rnd.randint(1, 500000)).scaleb(-2)
                for i in range(rnd.randint(0, 12))
            }
            buchungen = []
            for sid, betrag in saetze.items():
                art = rnd.choice(("direkt", "geschluesselt", "firma"))
                if art == "geschluesselt":
                    gewichte = {
                        f"A-{k}": rnd.randint(0, 50) for k in range(rnd.randint(1, 6))
                    }
                    if sum(gewichte.values()) == 0:
                        gewichte["A-0"] = 1
                    for sku, anteil in verteile(betrag, gewichte).items():
                        buchungen.append(AdsBuchung(sid, art, sku, anteil))
                else:
                    buchungen.append(AdsBuchung(sid, art, "Z", betrag))
            r = stimme_ab(saetze, buchungen)
            self.assertTrue(r.ok, (saetze, r.meldungen))
            self.assertEqual(r.differenz, D(0))
            self.assertTrue(r.abschlussfaehig)
