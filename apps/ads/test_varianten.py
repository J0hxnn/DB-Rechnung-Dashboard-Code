from datetime import UTC, date, datetime
from decimal import Decimal

from django.test import TestCase

from apps.ads.models import AdsKostensatz
from apps.ads.varianten import nettoumsatz_je_sku, verteile_ausgabe, verteile_satz
from apps.imports.models import Artikel, Datenzeile, Import, Kanal, Kostenart, Periode

D = Decimal


class VariantenDbTest(TestCase):
    def setUp(self):
        self.periode = Periode.objects.create(
            jahr=2026, monat=3, beginn=date(2026, 3, 1), ende=date(2026, 3, 31)
        )
        self.april = Periode.objects.create(
            jahr=2026, monat=4, beginn=date(2026, 4, 1), ende=date(2026, 4, 30)
        )
        self.ay = Kanal.objects.create(name="About You")
        self.otto = Kanal.objects.create(name="Otto")
        self.art = {
            n: Artikel.objects.create(
                artikelnummer=n, bezeichnung=n, einstandspreis=D("1.0")
            )
            for n in ("100-S", "100-M", "100-L", "1000")
        }
        self.kosten = Kostenart.objects.create(name="Versand")
        self.nr = 0

    def lauf(self, kanal, periode=None, status=Import.Status.UEBERNOMMEN):
        return Import.objects.create(
            periode=periode or self.periode, kanal=kanal, quelle="x.csv", status=status
        )

    def zeile(self, lauf, sku, betrag, basis="netto", satz=None, kostenart=None):
        self.nr += 1
        Datenzeile.objects.create(
            import_lauf=lauf,
            zeile_nr=self.nr,
            belegzeit=datetime(2026, 3, 5, tzinfo=UTC),
            kanal=lauf.kanal,
            artikel=self.art[sku],
            kostenart=kostenart,
            betrag=D(betrag),
            basis=basis,
            steuersatz=satz,
        )

    def test_nettoumsatz_nur_dieser_kanal_monat_und_uebernommene_importe(self):
        ay = self.lauf(self.ay)
        self.zeile(ay, "100-S", "30.00")
        self.zeile(
            ay, "100-S", "119.00", basis="brutto", satz=D("0.19")
        )  # netto 100,00
        self.zeile(ay, "100-M", "50.00")
        self.zeile(ay, "100-L", "9.99", kostenart=self.kosten)  # Kosten zählen nicht
        self.zeile(self.lauf(self.otto), "100-S", "777.00")  # anderer Kanal
        self.zeile(self.lauf(self.ay, self.april), "100-S", "888.00")  # anderer Monat
        self.zeile(
            self.lauf(self.ay, status=Import.Status.ZURUECKGENOMMEN), "100-M", "999.00"
        )
        u = nettoumsatz_je_sku(self.periode, self.ay, ["100-S", "100-M", "100-L"])
        self.assertEqual(u, {"100-S": D("130.00"), "100-M": D("50.00")})

    def test_verteilung_nach_umsatz_und_ohne_umsatz_gleich(self):
        ay = self.lauf(self.ay)
        self.zeile(ay, "100-S", "300.00")
        self.zeile(ay, "100-M", "100.00")
        r = verteile_ausgabe(D("100.00"), ["100-S", "100-M"], self.periode, self.ay)
        self.assertEqual(r, {"100-M": D("25.00"), "100-S": D("75.00")})
        r2 = verteile_ausgabe(
            D("10.00"), ["100-S", "100-L", "1000"], self.periode, self.otto
        )
        self.assertEqual(
            r2, {"100-L": D("5.00"), "100-S": D("5.00")}
        )  # Otto: kein Umsatz, ohne Versand

    def test_satz_wird_ueber_die_zuordnung_verteilt_oder_gemeldet(self):
        ay = self.lauf(self.ay)
        self.zeile(ay, "100-S", "100.00")
        self.zeile(ay, "100-M", "100.00")
        satz = AdsKostensatz.objects.create(
            datum=date(2026, 3, 10),
            plattform="aboutyou",
            konto="k",
            kampagne="K",
            item_id="AY-1",
            klicks=1,
            impressionen=1,
            kosten_netto=D("33.33"),
            import_lauf=ay,
            zeile_nr=1,
        )
        stub = {("aboutyou", "AY-1"): ["100-S", "100-M"]}
        r = verteile_satz(satz, self.periode, lambda p, i: stub.get((p, i), []))
        self.assertEqual(r, {"100-M": D("16.67"), "100-S": D("16.66")})
        self.assertEqual(sum(r.values(), D(0)), D("33.33"))
        self.assertIsNone(
            verteile_satz(satz, self.periode, lambda p, i: [])
        )  # nicht gemappt
        satz.item_id = ""
        self.assertIsNone(verteile_satz(satz, self.periode, lambda p, i: ["100-S"]))
