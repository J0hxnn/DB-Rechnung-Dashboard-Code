import re

from django.test import TestCase, override_settings
from django.urls import URLPattern, URLResolver, get_resolver

OFFEN = {"/login/", "/datenschutz/", "/passwort-vergessen/"}


def alle_pfade(patterns=None, prefix=""):
    """Liefert alle URL-Pfade; Parameter werden durch Platzhalter ersetzt."""
    out = []
    for p in patterns if patterns is not None else get_resolver().url_patterns:
        teil = str(p.pattern)
        if isinstance(p, URLResolver):
            out += alle_pfade(p.url_patterns, prefix + teil)
        elif isinstance(p, URLPattern):
            out.append(prefix + teil)
    return out


def konkret(pfad):
    return "/" + re.sub(r"<[^>]+>", "1", pfad).lstrip("/")


class LoginPflichtTest(TestCase):
    def test_middleware_schuetzt_beispielseite(self):
        with override_settings(ROOT_URLCONF="apps.accounts.test_urls"):
            r = self.client.get("/geschuetzt/7/")
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r["Location"].startswith("/login/?next="))
            self.assertNotIn(b"geheim", r.content)
            # Gegenprobe: angemeldet erreichbar
            from django.contrib.auth import get_user_model

            self.client.force_login(
                get_user_model().objects.create_user("t", password="x")
            )
            self.assertEqual(self.client.get("/geschuetzt/7/").status_code, 200)

    def _landet_beim_login(self, pfad):
        """Folgt Weiterleitungen (höchstens zwei, z. B. Admin -> /admin/login/ -> /login/)."""
        r = self.client.get(pfad)
        for _ in range(2):
            self.assertEqual(r.status_code, 302, pfad)
            if r["Location"].startswith("/login/"):
                return
            r = self.client.get(r["Location"])
        self.fail(f"{pfad} landet nicht beim Login: {r['Location']}")

    @override_settings(ROOT_URLCONF="apps.accounts.test_urls")
    def test_alle_urls_ohne_anmeldung_fuehren_zum_login(self):
        pfade = {konkret(p) for p in alle_pfade() if not set("^(?$") & set(p)}
        for pfad in sorted(pfade - OFFEN):
            with self.subTest(pfad=pfad):
                self._landet_beim_login(pfad)

    def test_admin_hat_keine_eigene_login_tuer(self):
        for pfad in [
            "/admin/",
            "/admin/login/",
            "/admin/auth/user/",
            "/admin/imports/kostenart/",
        ]:
            with self.subTest(pfad=pfad):
                self._landet_beim_login(pfad)
        r = self.client.get("/admin/login/?next=/admin/")
        self.assertEqual(r["Location"], "/login/?next=/admin/")

    def test_unbekannte_urls_geben_nie_200(self):
        self._landet_beim_login("/auswertung/ranglisten/")  # Auswertung ist geschützt
        for pfad in ["/irgendwas/", "/media/x.xlsx", "/uploads/1/", "/register/"]:
            with self.subTest(pfad=pfad):
                self.assertEqual(self.client.get(pfad).status_code, 404)

    def test_offene_seiten(self):
        for pfad in OFFEN:
            self.assertEqual(self.client.get(pfad).status_code, 200, pfad)

    def test_offene_seite_nimmt_kein_post_an(self):
        r = self.client.post("/datenschutz/", {})
        self.assertEqual(r.status_code, 405)  # offen, aber nur lesend


class UploadRoutingTest(TestCase):
    """T-027, 2. Kriterium: Uploads werden nie ueber Dateipfade/MEDIA ausgeliefert.

    Sobald das Upload-Modell existiert (Phase Import), muss dessen Primaerschluessel eine
    UUID4 sein und der Abruf-View login-pflichtig bleiben (LoginRequiredMiddleware gilt
    global); der Test dort wird um den Abruf erweitert.
    """

    def test_kein_media_routing(self):
        self.assertFalse([p for p in alle_pfade() if "media" in p or "upload" in p])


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
