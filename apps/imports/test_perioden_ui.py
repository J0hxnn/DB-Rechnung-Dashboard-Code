from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from apps.imports.abschluss import abschliessen, ist_offen, wiederoeffnen
from apps.imports.models import Datenzeile, Kostenart, Periodenabschluss
from apps.reports.tests import baue_daten

D = Decimal


class PeriodenSeiteTest(TestCase):
    def setUp(self):
        self.periode = baue_daten()
        self.user = get_user_model().objects.create_user("anna", password="x")
        self.client.force_login(self.user)

    def test_liste_zeigt_status_und_knoepfe(self):
        html = self.client.get("/perioden/").content.decode()
        self.assertIn("2026-03", html)
        self.assertIn("abschließen", html)
        self.assertNotIn("wiederöffnen", html)
        abschliessen(self.periode, self.user)
        html = self.client.get("/perioden/").content.decode()
        self.assertIn("abgeschlossen", html)
        self.assertIn("wiederöffnen", html)
        self.assertIn(f"/perioden/{self.periode.pk}/stand/", html)

    def test_abschliessen_per_post(self):
        r = self.client.post(f"/perioden/{self.periode.pk}/abschliessen/", follow=True)
        self.assertEqual(r.redirect_chain[-1][0], "/perioden/")
        self.assertFalse(ist_offen(self.periode))
        self.assertIn("ist abgeschlossen", r.content.decode())

    def test_abschliessen_ohne_vollstaendige_stufen_meldet_grund(self):
        Kostenart.objects.filter(name="Wareneinsatz").update(stufe=None)
        self.client.post(f"/perioden/{self.periode.pk}/abschliessen/")
        self.assertTrue(ist_offen(self.periode))
        html = self.client.get("/perioden/").content.decode()
        self.assertIn("Abschluss nicht möglich", html)

    def test_wiederoeffnen_braucht_begruendung(self):
        abschliessen(self.periode, self.user)
        self.client.post(
            f"/perioden/{self.periode.pk}/wiederoeffnen/", {"begruendung": "  "}
        )
        self.assertFalse(ist_offen(self.periode))
        self.client.post(
            f"/perioden/{self.periode.pk}/wiederoeffnen/",
            {"begruendung": "Retoure fehlte"},
        )
        self.assertTrue(ist_offen(self.periode))
        w = Periodenabschluss.objects.first()
        self.assertEqual(
            (w.aktion, w.begruendung, w.nutzer_name),
            ("wiedergeoeffnet", "Retoure fehlte", "anna"),
        )

    def test_nur_post_und_login(self):
        for pfad in ("abschliessen", "wiederoeffnen"):
            self.assertEqual(
                self.client.get(f"/perioden/{self.periode.pk}/{pfad}/").status_code, 405
            )
        self.client.logout()
        self.assertEqual(self.client.get("/perioden/").status_code, 302)
        self.assertEqual(
            self.client.post(f"/perioden/{self.periode.pk}/abschliessen/").status_code,
            302,
        )
        self.assertEqual(
            self.client.get(f"/perioden/{self.periode.pk}/stand/").status_code, 302
        )

    def test_csrf_wird_erzwungen(self):
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.user)
        r = c.post(f"/perioden/{self.periode.pk}/abschliessen/")
        self.assertEqual(r.status_code, 403)
        self.assertTrue(ist_offen(self.periode))

    def test_stand_zeigt_gespeicherte_werte_auch_nach_aenderung(self):
        abschliessen(self.periode, self.user)
        wiederoeffnen(self.periode, self.user, "Test")
        Datenzeile.objects.filter(betrag=D("100.00")).update(betrag=D("555.00"))
        html = self.client.get(f"/perioden/{self.periode.pk}/stand/").content.decode()
        self.assertIn("110,00 €", html)  # gespeicherter DB von A-1, nicht der neue Wert
        self.assertIn("Seit dem Abschluss geändert", html)
        self.assertIn("Die Periode ist inzwischen wieder offen", html)

    def test_stand_unveraendert_zeigt_uebereinstimmung(self):
        abschliessen(self.periode, self.user)
        html = self.client.get(f"/perioden/{self.periode.pk}/stand/").content.decode()
        self.assertIn("stimmt mit dem gespeicherten Stand überein", html)
        self.assertIn("Markt B", html)

    def test_stand_ohne_abschluss(self):
        html = self.client.get(f"/perioden/{self.periode.pk}/stand/").content.decode()
        self.assertIn("noch nie abgeschlossen", html)
        self.assertEqual(self.client.get("/perioden/99999/stand/").status_code, 404)

    def test_begruendung_wird_escaped_und_keine_inline_skripte(self):
        abschliessen(self.periode, self.user)
        wiederoeffnen(
            self.periode,
            self.user,
            '<script>alert(1)</script>"><img src=x onerror=alert(1)>',
        )
        html = self.client.get("/perioden/").content.decode()
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<img src=x", html)
        self.assertNotIn("style=", html)
        self.assertEqual(html.count("<script>"), 0)
