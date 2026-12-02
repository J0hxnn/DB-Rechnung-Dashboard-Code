import html
import json
import re
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import TestCase

from apps.reports.auswertung import db_je_kanal
from apps.reports.test_kennzahlen import periode_mit

D = Decimal


def diagramm_daten(antwort):
    roh = re.findall(r'data-diagramm="([^"]*)"', antwort.content.decode())
    return [json.loads(html.unescape(r)) for r in roh]


class DiagrammeTest(TestCase):
    def setUp(self):
        self.p = periode_mit(2026, 3, "200.00", "80.00", "50.00")
        periode_mit(2026, 2, "100.00", "40.00", "50.00")
        periode_mit(
            2025, 4, "300.00", "90.00", "50.00"
        )  # ältester Monat im 12-Monats-Fenster
        self.client.force_login(get_user_model().objects.create_user("t", password="x"))
        self.antwort = self.client.get("/auswertung/diagramme/?periode=2026-03")

    def test_verlauf_12_monate_mit_luecken_und_rechenkernwerten(self):
        verlauf, _ = diagramm_daten(self.antwort)
        self.assertEqual(verlauf["typ"], "line")
        self.assertEqual(len(verlauf["labels"]), 12)
        self.assertEqual(
            (verlauf["labels"][0], verlauf["labels"][-1]), ("2025-04", "2026-03")
        )
        reihen = {r["name"]: r["werte"] for r in verlauf["reihen"]}
        self.assertEqual(reihen["Nettoumsatz"][-1], "200.00")
        self.assertEqual(reihen["Deckungsbeitrag"][-1], "120.00")
        self.assertEqual(reihen["Betriebsergebnis"][-1], "70.00")
        self.assertEqual(reihen["Nettoumsatz"][-2], "100.00")
        self.assertEqual(reihen["Nettoumsatz"][0], "300.00")
        self.assertIsNone(reihen["Nettoumsatz"][1])  # 2025-05 ohne Daten: Lücke statt 0
        self.assertEqual(
            verlauf["reihen"][0]["name"], "Betriebsergebnis"
        )  # hervorgehobene Reihe zuerst

    def test_db_je_kanal_wie_rangliste(self):
        _, kanaele = diagramm_daten(self.antwort)
        erwartet = db_je_kanal(self.p)
        self.assertEqual(kanaele["labels"], [z.name for z in erwartet])
        self.assertEqual(kanaele["reihen"][0]["werte"], [str(z.db) for z in erwartet])

    def test_bibliothek_lokal_ohne_cdn(self):
        seite = self.antwort.content.decode()
        self.assertIn("/static/vendor/chartjs/chart.umd.min.js", seite)
        for url in re.findall(r'<(?:script|link)[^>]+(?:src|href)="([^"]+)"', seite):
            self.assertTrue(url.startswith("/"), f"externe Ressource: {url}")
        self.assertIsNotNone(finders.find("vendor/chartjs/chart.umd.min.js"))
        self.assertIsNotNone(finders.find("vendor/chartjs/LICENSE.md"))
        self.assertNotIn("<script>", seite)
        self.assertNotIn("style=", seite)

    def test_werte_auch_als_tabelle_und_beschriftung(self):
        seite = self.antwort.content.decode()
        self.assertIn("Werte als Tabelle", seite)
        self.assertIn("120,00 €", seite)
        self.assertEqual(seite.count('role="img"'), 2)

    def test_ohne_anmeldung_login(self):
        self.client.logout()
        self.assertEqual(self.client.get("/auswertung/diagramme/").status_code, 302)
