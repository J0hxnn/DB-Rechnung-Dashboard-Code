import datetime as dt
import io
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook

from apps.reports.models import PlanWert
from apps.reports.test_kennzahlen import periode_mit

D = Decimal
CSV_KOPF = "Periode;Kennzahl;Plan\n"


def csv_datei(text, name="plan.csv"):
    return SimpleUploadedFile(name, text.encode("utf-8"), content_type="text/csv")


def xlsx_datei(zeilen, name="plan.xlsx"):
    mappe = Workbook()
    for z in zeilen:
        mappe.active.append(z)
    roh = io.BytesIO()
    mappe.save(roh)
    return SimpleUploadedFile(name, roh.getvalue())


class PlanUploadTest(TestCase):
    def setUp(self):
        self.nutzer = get_user_model().objects.create_user("t", password="x")
        self.client.force_login(self.nutzer)

    def hoch(self, datei):
        return self.client.post("/auswertung/plan/", {"datei": datei})

    def test_csv_wird_uebernommen_quote_als_anteil(self):
        r = self.hoch(
            csv_datei(
                CSV_KOPF
                + "2026-03;Nettoumsatz;250.000,00\n2026-03;DB-Quote;60 %\n03/2026;Betriebsergebnis;1.234,5\n"
            )
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn("3 neu, 0 geändert, 0 unverändert", r.content.decode())
        werte = {
            p.kennzahl: p.betrag
            for p in PlanWert.objects.filter(periode__jahr=2026, periode__monat=3)
        }
        self.assertEqual(
            werte,
            {
                "umsatz": D("250000"),
                "db_quote": D("0.6"),
                "betriebsergebnis": D("1234.5"),
            },
        )
        self.assertTrue(
            all(p.geaendert_von == self.nutzer for p in PlanWert.objects.all())
        )

    def test_xlsx_mit_datum_und_zahlen(self):
        r = self.hoch(
            xlsx_datei(
                [
                    ["Periode", "Kennzahl", "Plan"],
                    [dt.date(2026, 4, 1), "umsatz", 1000.5],
                    ["2026-05", "DB", 400],
                ]
            )
        )
        self.assertIn("2 neu", r.content.decode())
        self.assertEqual(PlanWert.objects.get(periode__monat=4).betrag, D("1000.5"))
        self.assertEqual(
            PlanWert.objects.get(periode__monat=5, kennzahl="db").betrag, D("400")
        )

    def test_alles_oder_nichts_mit_zeilennummern(self):
        r = self.hoch(
            csv_datei(
                CSV_KOPF
                + "2026-03;Nettoumsatz;100\n2026-13;Nettoumsatz;100\n2026-03;Gibtsnicht;5\n2026-03;DB;abc\n"
            )
        )
        html = r.content.decode()
        self.assertIn("Nichts übernommen", html)
        for erwartet in (
            "Zeile 3:",
            "Zeile 4:",
            "Zeile 5:",
            "keine Periode",
            "Unbekannte Kennzahl",
        ):
            self.assertIn(erwartet, html)
        self.assertEqual(PlanWert.objects.count(), 0)

    def test_doppelte_zeile_und_fehlende_spalte(self):
        r = self.hoch(csv_datei(CSV_KOPF + "2026-03;Nettoumsatz;1\n2026-03;umsatz;2\n"))
        self.assertIn("Doppelt", r.content.decode())
        self.assertEqual(PlanWert.objects.count(), 0)
        r = self.hoch(csv_datei("Periode;Kennzahl\n2026-03;umsatz\n"))
        self.assertIn("Spalte „Plan“ fehlt", r.content.decode())

    def test_ueberschreiben_zaehlt_geaendert_und_unveraendert(self):
        self.hoch(csv_datei(CSV_KOPF + "2026-03;umsatz;100\n2026-03;db;50\n"))
        anderer = get_user_model().objects.create_user("u", password="x")
        self.client.force_login(anderer)
        r = self.hoch(csv_datei(CSV_KOPF + "2026-03;umsatz;120\n2026-03;db;50\n"))
        self.assertIn("0 neu, 1 geändert, 1 unverändert", r.content.decode())
        p = PlanWert.objects.get(kennzahl="umsatz")
        self.assertEqual((p.betrag, p.geaendert_von), (D("120"), anderer))
        self.assertEqual(
            PlanWert.objects.get(kennzahl="db").geaendert_von, self.nutzer
        )  # unverändert bleibt

    def test_ungeeignete_dateien_werden_abgelehnt(self):
        for datei in (
            SimpleUploadedFile("plan.exe", b"MZ\x90"),
            SimpleUploadedFile("plan.xlsx", b"kein zip"),
            SimpleUploadedFile("leer.csv", b""),
        ):
            r = self.hoch(datei)
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("Plan übernommen", r.content.decode())
        self.assertEqual(PlanWert.objects.count(), 0)

    def test_ohne_anmeldung_login(self):
        self.client.logout()
        for methode in (self.client.get, self.client.post):
            r = methode("/auswertung/plan/")
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r["Location"].startswith("/login/"))

    def test_hochgeladener_plan_erscheint_auf_der_startseite(self):
        periode_mit(2026, 3, "200.00", "80.00", "50.00")
        self.hoch(csv_datei(CSV_KOPF + "2026-03;Nettoumsatz;250\n"))
        html = self.client.get("/?periode=2026-03").content.decode()
        self.assertIn("250,00 €", html)
        self.assertIn("−50,00 € (−20,00 %)", html)
