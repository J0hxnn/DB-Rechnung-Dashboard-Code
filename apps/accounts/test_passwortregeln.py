from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.test import TestCase


def ok(passwort):
    try:
        validate_password(passwort)
    except ValidationError as e:
        return False, [m for m in e.messages]
    return True, []


class PasswortRegelnTest(TestCase):
    def test_14_abgelehnt_15_akzeptiert(self):
        self.assertFalse(ok("kqzvbwmdhxjpfe")[0])  # 14
        self.assertTrue(ok("kqzvbwmdhxjpfel")[0])  # 15

    def test_64_zeichen_und_umlaute(self):
        self.assertTrue(ok("kqzvbwmdhxjpfelr" * 4)[0])  # 64
        self.assertEqual(len("kqzvbwmdhxjpfelr" * 4), 64)
        self.assertTrue(ok("Müßtegrößenwähler äöü")[0])

    def test_keine_zusammensetzungsregeln(self):
        # nur Kleinbuchstaben, keine Ziffer, kein Sonderzeichen: erlaubt
        self.assertTrue(ok("nurkleinbuchstabenlang")[0])
        # Leerzeichen (Passphrase) erlaubt
        self.assertTrue(ok("correct horse staple pony")[0])


class LoginSeiteTest(TestCase):
    def setUp(self):
        self.html = self.client.get("/login/").content.decode()

    def test_einfuegen_und_passwortmanager(self):
        self.assertNotIn("onpaste", self.html.lower())
        self.assertIn('autocomplete="current-password"', self.html)
        self.assertIn('autocomplete="username"', self.html)

    def test_anzeigen_knopf_ohne_inline_skript(self):
        self.assertIn("passwort-anzeigen.js", self.html)
        self.assertNotIn("<script>", self.html)

    def test_js_enthaelt_anzeigen_knopf(self):
        from pathlib import Path

        js = Path("apps/accounts/static/accounts/passwort-anzeigen.js").read_text()
        self.assertIn("Anzeigen", js)
        self.assertIn("feld.type", js)
