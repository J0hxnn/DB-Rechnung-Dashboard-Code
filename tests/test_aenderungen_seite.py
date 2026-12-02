"""Seite „Änderungsprotokoll“ (T-107): /aenderungen/, schreibgeschützt."""

from datetime import UTC, datetime

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.imports.models import Aenderung, Kanal, Kostenart, Stufe


class SeiteTest(TestCase):
    def setUp(self):
        self.nutzer = get_user_model().objects.create_user("anna", password="x")
        stufe = Stufe.objects.create(name="DB I", reihenfolge=1, bezugsobjekt="artikel")
        Kostenart.objects.create(name="Verpackung", stufe=stufe)
        Kanal.objects.create(name="Avocado Store")

    def test_ohne_anmeldung_umleitung_zum_login(self):
        r = self.client.get("/aenderungen/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login/", r["Location"])

    def test_protokoll_ist_einsehbar(self):
        self.client.force_login(self.nutzer)
        r = self.client.get("/aenderungen/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Verpackung")
        self.assertContains(r, "DB I")
        self.assertContains(r, "imports.kostenart")

    def test_zeitpunkt_in_berliner_zeit(self):
        self.client.force_login(self.nutzer)
        Aenderung.objects.update(zeitpunkt=datetime(2026, 1, 31, 23, 30, tzinfo=UTC))
        r = self.client.get("/aenderungen/")
        self.assertContains(r, "01.02.2026 00:30")

    def test_filter_nach_modell(self):
        self.client.force_login(self.nutzer)
        r = self.client.get("/aenderungen/", {"modell": "imports.kanal"})
        self.assertContains(r, "Avocado Store")
        self.assertNotContains(r, "Verpackung")

    def test_suche(self):
        self.client.force_login(self.nutzer)
        r = self.client.get("/aenderungen/", {"q": "verpack"})
        self.assertContains(r, "Verpackung")
        self.assertNotContains(r, "Avocado Store")

    def test_leeres_protokoll_zeigt_hinweis(self):
        Aenderung.objects.all().delete()
        self.client.force_login(self.nutzer)
        self.assertContains(self.client.get("/aenderungen/"), "Keine Änderungen")

    def test_seite_ist_nur_lesend(self):
        self.client.force_login(self.nutzer)
        r = self.client.post("/aenderungen/", {"x": "1"})
        self.assertEqual(r.status_code, 405)

    def test_werte_werden_escaped(self):
        Kanal.objects.create(name="<script>alert(1)</script>")
        self.client.force_login(self.nutzer)
        r = self.client.get("/aenderungen/")
        self.assertNotContains(r, "<script>alert(1)</script>")
        self.assertContains(r, "&lt;script&gt;")

    def test_blaettern(self):
        Aenderung.objects.bulk_create(
            [
                Aenderung(modell="x", objekt_id="1", aktion="angelegt", feld=f"f{i}")
                for i in range(130)
            ]
        )
        self.client.force_login(self.nutzer)
        seite1 = self.client.get("/aenderungen/")
        seite2 = self.client.get("/aenderungen/", {"seite": "2"})
        self.assertContains(seite1, "Weiter")
        self.assertContains(seite2, "Zurück")
        self.assertEqual(
            self.client.get("/aenderungen/", {"seite": "999"}).status_code, 200
        )

    def test_darstellung_hat_umschalter_und_stylesheet(self):
        self.client.force_login(self.nutzer)
        r = self.client.get("/aenderungen/")
        self.assertContains(r, 'data-modus="dunkel"')
        self.assertContains(r, 'data-zweck="arbeit"')
        self.assertContains(r, "modusknopf")
        self.assertContains(r, "joflo.css")
        self.assertNotContains(r, "style=")  # CSP: kein Inline-Style
