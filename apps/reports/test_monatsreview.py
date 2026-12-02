from datetime import date
from decimal import Decimal
from io import StringIO
from typing import Any

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.ads.models import AdsKostensatz, Kampagnenzuordnung
from apps.imports.abschluss import abschliessen
from apps.imports.models import Artikel, Import, Kanal, Monatsreview, Periode
from apps.reports.auswertung import db_je_kanal

D = Decimal


def befehl(*args: str) -> str:
    out = StringIO()
    call_command("monats_review", *args, stdout=out)
    return out.getvalue()


class MonatsreviewTest(TestCase):
    maerz26: Periode
    feb26: Periode
    maerz25: Periode
    nutzer: Any

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", "--realistisch", "--monate", "24", stdout=StringIO())
        cls.nutzer = get_user_model().objects.create_user("t", password="x")
        cls.maerz26 = Periode.objects.get(jahr=2026, monat=3)
        cls.feb26 = Periode.objects.get(jahr=2026, monat=2)
        cls.maerz25 = Periode.objects.get(jahr=2025, monat=3)
        # Ads im März 2026: ein Produkt direkt (so teuer, dass DB2 negativ wird), ein Kanal geschlüsselt
        lauf = Import.objects.filter(periode=cls.maerz26).first()
        artikel = Artikel.objects.get(artikelnummer="DEMO-001")
        kanal = Kanal.objects.get(name="TB.One")
        for nr, (kampagne, kosten) in enumerate(
            (("K-direkt", "99999.00"), ("K-kanal", "1234.56")), start=1
        ):
            AdsKostensatz.objects.create(
                datum=date(2026, 3, 10),
                plattform="google",
                konto="k",
                kampagne=kampagne,
                klicks=100,
                impressionen=1000,
                kosten_netto=D(kosten),
                import_lauf=lauf,
                zeile_nr=nr,
            )
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="k",
            kampagne="K-direkt",
            gueltig_ab=date(2026, 1, 1),
            artikel=artikel,
        )
        Kampagnenzuordnung.objects.create(
            plattform="google",
            konto="k",
            kampagne="K-kanal",
            gueltig_ab=date(2026, 1, 1),
            kanal=kanal,
        )
        for p in (cls.maerz25, cls.maerz26):
            abschliessen(p, cls.nutzer)

    def review(self) -> Monatsreview:
        befehl("--periode", "2026-03")
        return Monatsreview.objects.get(periode=self.maerz26)

    def test_standard_ist_die_zuletzt_abgeschlossene_periode_und_idempotent(self):
        self.assertIn("erstellt", befehl())
        self.assertEqual(Monatsreview.objects.get().periode, self.maerz26)
        erstellt = Monatsreview.objects.get().erstellt
        self.assertIn("gibt es schon", befehl())
        self.assertIn("gibt es schon", befehl("--periode", "2026-03"))
        self.assertEqual(Monatsreview.objects.count(), 1)
        self.assertEqual(Monatsreview.objects.get().erstellt, erstellt)  # unverändert

    def test_neu_ueberschreibt(self):
        befehl()
        self.assertIn("erstellt", befehl("--neu"))
        self.assertEqual(Monatsreview.objects.count(), 1)

    def test_ohne_abgeschlossene_periode_nichts_zu_tun(self):
        Monatsreview.objects.all().delete()
        from apps.imports.abschluss import wiederoeffnen

        for p in (self.maerz25, self.maerz26):
            wiederoeffnen(p, self.nutzer, "Test")
        self.assertIn("nichts zu tun", befehl())
        self.assertEqual(Monatsreview.objects.count(), 0)

    def test_fehler_im_befehl(self):
        for args in (
            ("--periode", "2026-02"),
            ("--periode", "murks"),
            ("--periode", "2099-01"),
        ):
            with self.assertRaises(CommandError):
                befehl(*args)

    def test_kennzahlen_gegen_vormonat_und_vorjahr(self):
        inhalt = self.review().inhalt
        self.assertEqual(inhalt["periode"], "2026-03")
        self.assertEqual(
            (inhalt["vormonat"], inhalt["vorjahr"]), ("2026-02", "2025-03")
        )
        live_vm = sum((z.erloese for z in db_je_kanal(self.feb26)), D(0))
        live_vj = sum((z.erloese for z in db_je_kanal(self.maerz25)), D(0))
        k = inhalt["kennzahlen"]["erloese"]
        self.assertEqual(D(k["vormonat"]["vergleich"]), live_vm)
        self.assertEqual(D(k["vorjahr"]["vergleich"]), live_vj)
        self.assertEqual(D(k["vormonat"]["abweichung"]), D(k["wert"]) - live_vm)
        self.assertEqual(D(k["vorjahr"]["abweichung"]), D(k["wert"]) - live_vj)
        db = inhalt["kennzahlen"]["db"]
        self.assertEqual(
            D(db["wert"]), sum((z.db for z in db_je_kanal(self.maerz26)), D(0))
        )

    def test_hoechstens_fuenf_abweichungen_nach_betrag_sortiert(self):
        ab = self.review().inhalt["abweichungen"]
        self.assertLessEqual(len(ab), 5)
        betraege = [abs(D(a["differenz"])) for a in ab]
        self.assertEqual(betraege, sorted(betraege, reverse=True))
        for a in ab:
            self.assertEqual(D(a["differenz"]), D(a["db"]) - D(a["vormonat"]))

    def test_db2_gesamt_top_flop_und_ads_aber_negativ(self):
        db2 = self.review().inhalt["db2"]
        self.assertTrue(db2["ads_verfuegbar"])
        g = db2["gesamt"]
        ads = D(g["ads_direkt"]) + D(g["ads_geschluesselt"]) + D(g["ads_firmenebene"])
        self.assertEqual(D(g["db2"]), D(g["db1"]) - ads)
        self.assertEqual(D(g["ads_direkt"]), D("99999.00"))  # K-direkt, ein Produkt
        self.assertEqual(
            D(g["ads_geschluesselt"]) + D(g["ads_firmenebene"]), D("1234.56")
        )
        self.assertEqual(len(db2["top"]), 5)
        self.assertEqual(len(db2["flop"]), 5)
        top_namen = {t["name"] for t in db2["top"]}
        self.assertFalse(
            top_namen & {f["name"] for f in db2["flop"]}
        )  # nie in beiden Listen
        werte = [D(t["db2"]) for t in db2["top"]]
        self.assertEqual(werte, sorted(werte, reverse=True))
        namen = [z["name"] for z in db2["ads_negativ"]]
        self.assertTrue(any("DEMO-001" in n for n in namen))
        for z in db2["ads_negativ"]:
            self.assertGreater(D(z["ads"]), 0)
            self.assertLess(D(z["db2"]), 0)
        self.assertIsNotNone(db2["vormonat_db2"])

    def test_abstimmung_regel3_ok_andere_nicht_geprueft(self):
        stati = {
            p["regel"]: p["status"]
            for p in self.review().inhalt["abstimmung"]["pruefungen"]
        }
        self.assertEqual(stati["Einstufig = mehrstufig"], "ok")
        self.assertEqual(stati["Fixkostenblock"], "nicht geprueft")

    def test_erste_periode_ohne_vormonat(self):
        jan25 = Periode.objects.get(jahr=2025, monat=1)
        abschliessen(jan25, self.nutzer)
        befehl("--periode", "2025-01")
        inhalt = Monatsreview.objects.get(periode=jan25).inhalt
        self.assertIsNone(inhalt["vormonat"])
        self.assertIsNone(inhalt["kennzahlen"]["db"]["vormonat"]["vergleich"])
        self.assertEqual(inhalt["abweichungen"], [])

    def test_betraege_im_review_sind_strings(self):
        inhalt = self.review().inhalt
        self.assertIsInstance(inhalt["kennzahlen"]["db"]["wert"], str)
        self.assertIsInstance(inhalt["db2"]["gesamt"]["db2"], str)


class MonatsreviewSeiteTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", "--realistisch", "--monate", "14", stdout=StringIO())
        cls.nutzer = get_user_model().objects.create_user("t", password="x")
        cls.periode = Periode.objects.get(jahr=2026, monat=2)
        abschliessen(cls.periode, cls.nutzer)
        befehl("--periode", "2026-02")

    def setUp(self):
        self.client.force_login(self.nutzer)

    def test_seite_zeigt_review(self):
        html = self.client.get("/auswertung/monatsreview/").content.decode()
        for text in (
            "2026-02",
            "Kennzahlen gegen Vormonat und Vorjahr",
            "Top 5 nach DB2",
            "Ads, aber negativer DB2",
            "€",
        ):
            self.assertIn(text, html)
        self.assertIn("/auswertung/monatsreview/", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("style=", html)

    def test_seite_je_periode_und_404(self):
        self.assertEqual(
            self.client.get(f"/auswertung/monatsreview/{self.periode.pk}/").status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/auswertung/monatsreview/99999/").status_code, 404
        )

    def test_nur_angemeldet_und_nur_get(self):
        self.assertEqual(self.client.post("/auswertung/monatsreview/").status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.get("/auswertung/monatsreview/").status_code, 302)

    def test_ohne_review_freundliche_meldung(self):
        Monatsreview.objects.all().delete()
        html = self.client.get("/auswertung/monatsreview/").content.decode()
        self.assertIn("Noch kein Review", html)
