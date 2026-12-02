from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase
from django.urls import NoReverseMatch, reverse

NEU = "ein-neues-langes-passwort-xyz"


def konten_anlegen(*namen):
    out = StringIO()
    call_command("konten_anlegen", *namen, stdout=out, stderr=StringIO())
    return dict(zeile.split("\t") for zeile in out.getvalue().strip().splitlines())


class KontenAnlegenTest(TestCase):
    def test_keine_standardkonten(self):
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_keine_selbstregistrierung_und_keine_hinweise(self):
        for pfad in [
            "/register/",
            "/registrieren/",
            "/signup/",
            "/passwort-vergessen/",
            "/password_reset/",
        ]:
            self.assertEqual(self.client.get(pfad).status_code, 404, pfad)
        for name in ["register", "signup", "password_reset"]:
            with self.assertRaises(NoReverseMatch):
                reverse(name)
        form = self.client.get("/login/").content.decode().lower()
        self.assertNotIn("hinweis", form)
        self.assertNotIn("sicherheitsfrage", form)

    def test_zwei_konten_mit_zufallspasswort(self):
        pw = konten_anlegen("fuchs.k7", "dachs.m3")
        self.assertEqual(set(pw), {"fuchs.k7", "dachs.m3"})
        self.assertNotEqual(pw["fuchs.k7"], pw["dachs.m3"])
        for name, passwort in pw.items():
            self.assertGreaterEqual(len(passwort), 20)
            nutzer = get_user_model().objects.get(username=name)
            self.assertTrue(nutzer.check_password(passwort))
            self.assertTrue(nutzer.kontostatus.muss_passwort_aendern)

    def test_standardnamen_und_doppelte_abgelehnt(self):
        with self.assertRaises(CommandError):
            konten_anlegen("admin")
        with self.assertRaises(CommandError):
            konten_anlegen("a.b", "a.b")
        konten_anlegen("ein.name")
        with self.assertRaises(CommandError):
            konten_anlegen("ein.name")
        self.assertFalse(get_user_model().objects.filter(username="admin").exists())


class ErstesPasswortTest(TestCase):
    def setUp(self):
        self.pw = konten_anlegen("fuchs.k7")["fuchs.k7"]
        self.c = Client()
        self.c.force_login(get_user_model().objects.get(username="fuchs.k7"))

    def test_erzwungener_wechsel_vor_allem_anderen(self):
        for pfad in ["/", "/datenschutz/", "/irgendwas/"]:
            r = self.c.get(pfad)
            self.assertRedirects(r, "/passwort/", fetch_redirect_response=False)
        self.assertEqual(self.c.get("/passwort/").status_code, 200)

    def test_wechsel_verlangt_altes_passwort(self):
        r = self.c.post(
            "/passwort/",
            {
                "old_password": "falsch-falsch-falsch",
                "new_password1": NEU,
                "new_password2": NEU,
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(
            get_user_model()
            .objects.get(username="fuchs.k7")
            .kontostatus.muss_passwort_aendern
        )

    def test_wechsel_hebt_zwang_auf_und_beendet_andere_sitzungen(self):
        zweite = Client()
        zweite.force_login(get_user_model().objects.get(username="fuchs.k7"))
        with_patch = self._ohne_hibp()
        with with_patch:
            r = self.c.post(
                "/passwort/",
                {"old_password": self.pw, "new_password1": NEU, "new_password2": NEU},
            )
        self.assertEqual(r.status_code, 302)
        nutzer = get_user_model().objects.get(username="fuchs.k7")
        self.assertFalse(nutzer.kontostatus.muss_passwort_aendern)
        self.assertTrue(nutzer.check_password(NEU))
        # aktuelle Sitzung bleibt gültig, die zweite ist beendet
        self.assertEqual(self.c.get("/datenschutz/").status_code, 200)
        antwort = zweite.get("/passwort/")
        self.assertEqual(antwort.status_code, 302)
        self.assertTrue(antwort["Location"].startswith("/login/"))

    def test_logout_bleibt_erlaubt(self):
        r = self.c.post("/logout/")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/login/"))

    def _ohne_hibp(self):
        from unittest import mock

        return mock.patch("apps.accounts.validators.hibp_antwort", return_value="")
