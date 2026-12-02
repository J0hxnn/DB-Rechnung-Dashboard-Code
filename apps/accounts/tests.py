import re

from django.test import TestCase, override_settings


@override_settings(IMPRESSUM_URL="https://example.invalid/impressum")
class DatenschutzSeiteTests(TestCase):
    def test_ohne_login_erreichbar(self):
        r = self.client.get("/datenschutz/")
        self.assertEqual(r.status_code, 200)

    def test_inhalt_pflichtangaben(self):
        html = self.client.get("/datenschutz/").content.decode()
        for text in (
            "IP-Adresse",
            "Session-Cookie",
            "Hostinger",
            "Art. 6 Abs. 1 lit. f",
        ):
            self.assertIn(text, html)

    def test_footer_impressum_link(self):
        html = self.client.get("/datenschutz/").content.decode()
        self.assertIn('href="https://example.invalid/impressum"', html)

    def test_nur_session_und_csrf_cookie(self):
        r = self.client.get("/datenschutz/")
        self.assertTrue(set(r.cookies.keys()) <= {"sessionid", "csrftoken"})

    def test_keine_externen_ressourcen(self):
        html = self.client.get("/datenschutz/").content.decode()
        # Links auf das Impressum sind Navigation, keine geladenen Ressourcen.
        geladen = re.findall(r'(?:src|href)="(https?://[^"]+)"', html)
        geladen = [u for u in geladen if "impressum" not in u]
        self.assertEqual(geladen, [])
        self.assertNotIn("@import", html)
