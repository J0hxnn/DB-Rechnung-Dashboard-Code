"""T-135: Nutzer und Passwörter über die Admin verwalten, ohne Mail."""

from unittest import mock

from axes.models import AccessAttempt
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Kontostatus
from .test_bruteforce import FALSCH, LIMIT, RICHTIG, eingeloggt, versuch

NEU = "ein-sehr-langes-neues-passwort-42"
HIBP = mock.patch("apps.accounts.validators.hibp_antwort", return_value="")


class AdminTestBasis(TestCase):
    def setUp(self):
        patcher = HIBP
        patcher.start()
        self.addCleanup(patcher.stop)
        self.admin = get_user_model().objects.create_superuser(
            "chefin", password=RICHTIG
        )
        self.nutzer = get_user_model().objects.create_user("fuchs.k7", password=RICHTIG)
        self.client.force_login(self.admin)

    def aktion(self, name, *nutzer):
        return self.client.post(
            reverse("admin:auth_user_changelist"),
            {"action": name, "_selected_action": [n.pk for n in nutzer]},
            follow=True,
        )


class AnlegenUndPasswort(AdminTestBasis):
    def test_createsuperuser_legt_einen_admin_an(self):
        call_command("createsuperuser", interactive=False, username="boss", email="")
        u = get_user_model().objects.get(username="boss")
        self.assertTrue(u.is_staff and u.is_superuser)

    def test_nutzer_ueber_die_admin_anlegen_passwort_muss_geaendert_werden(self):
        r = self.client.post(
            reverse("admin:auth_user_add"),
            {"username": "dachs.m3", "password1": NEU, "password2": NEU},
        )
        self.assertEqual(
            r.status_code,
            302,
            getattr(r, "context", None) and r.context["adminform"].form.errors,
        )
        neu = get_user_model().objects.get(username="dachs.m3")
        self.assertTrue(neu.check_password(NEU))
        self.assertFalse(neu.is_staff)  # kein Zugang zur Admin
        self.assertTrue(neu.kontostatus.muss_passwort_aendern)
        # erste Anmeldung führt zur Passwortänderung
        c = self.client_class()
        self.assertEqual(
            c.post("/login/", {"username": "dachs.m3", "password": NEU}).status_code,
            302,
        )
        self.assertRedirects(
            c.get("/auswertung/ranglisten/"),
            "/passwort/",
            fetch_redirect_response=False,
        )

    def test_passwort_setzen_verlangt_den_wechsel_und_gilt_sofort(self):
        r = self.client.post(
            reverse("admin:auth_user_password_change", args=[self.nutzer.pk]),
            {"password1": NEU, "password2": NEU},
        )
        self.assertEqual(r.status_code, 302)
        self.nutzer.refresh_from_db()
        self.assertTrue(self.nutzer.check_password(NEU))
        self.assertTrue(
            Kontostatus.objects.get(benutzer=self.nutzer).muss_passwort_aendern
        )

    def test_zu_kurzes_passwort_wird_abgelehnt(self):
        r = self.client.post(
            reverse("admin:auth_user_password_change", args=[self.nutzer.pk]),
            {"password1": "kurz", "password2": "kurz"},
        )
        self.assertEqual(r.status_code, 200)
        self.nutzer.refresh_from_db()
        self.assertTrue(self.nutzer.check_password(RICHTIG))

    def test_eigenes_passwort_setzen_erzwingt_keinen_wechsel(self):
        self.client.post(
            reverse("admin:auth_user_password_change", args=[self.admin.pk]),
            {"password1": NEU, "password2": NEU},
        )
        self.assertFalse(
            Kontostatus.objects.filter(
                benutzer=self.admin, muss_passwort_aendern=True
            ).exists()
        )

    def test_nicht_staff_bekommt_403_statt_einer_weiterleitungsschleife(self):
        c = self.client_class()
        c.force_login(self.nutzer)
        for pfad in (
            "/admin/",
            reverse("admin:auth_user_changelist"),
            "/admin/login/?next=/admin/",
        ):
            r = c.get(pfad, follow=True)  # darf nicht in einer Schleife enden
            self.assertEqual(r.status_code, 403, pfad)
            self.assertNotContains(r, "Nutzer hinzufügen", status_code=403)

    def test_es_wird_keine_mail_verschickt(self):
        self.client.post(
            reverse("admin:auth_user_add"),
            {"username": "x.y", "password1": NEU, "password2": NEU},
        )
        self.assertEqual(mail.outbox, [])


class SperrenUndEntsperren(AdminTestBasis):
    def test_konto_sperren_und_entsperren(self):
        self.aktion("sperren", self.nutzer)
        self.nutzer.refresh_from_db()
        self.assertFalse(self.nutzer.is_active)
        c = self.client_class()
        self.assertEqual(
            c.post(
                "/login/", {"username": "fuchs.k7", "password": RICHTIG}
            ).status_code,
            200,
        )
        self.aktion("entsperren", self.nutzer)
        self.nutzer.refresh_from_db()
        self.assertTrue(self.nutzer.is_active)
        self.assertEqual(
            c.post(
                "/login/", {"username": "fuchs.k7", "password": RICHTIG}
            ).status_code,
            302,
        )

    def test_gesperrtes_konto_verliert_die_laufende_sitzung(self):
        c = self.client_class()
        c.force_login(self.nutzer)
        self.assertEqual(c.get("/datenschutz/").status_code, 200)
        self.assertEqual(c.get("/auswertung/ranglisten/").status_code, 200)
        self.aktion("sperren", self.nutzer)
        r = c.get("/auswertung/ranglisten/")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/login/"))

    def test_eigenes_konto_wird_nicht_gesperrt(self):
        self.aktion("sperren", self.admin, self.nutzer)
        self.admin.refresh_from_db()
        self.nutzer.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertFalse(self.nutzer.is_active)

    def test_axes_sperre_aufheben(self):
        for _ in range(LIMIT):
            versuch(self.client_class(), "fuchs.k7", FALSCH, ip="203.0.113.7")
        c = self.client_class()
        self.assertFalse(eingeloggt(versuch(c, "fuchs.k7", RICHTIG, ip="203.0.113.7")))
        self.assertTrue(AccessAttempt.objects.filter(username="fuchs.k7").exists())
        r = self.aktion("sperre_aufheben", self.nutzer)
        self.assertContains(r, "Sperre aufgehoben")
        self.assertTrue(eingeloggt(versuch(c, "fuchs.k7", RICHTIG, ip="203.0.113.7")))

    def test_liste_zeigt_sperre_nach_fehlversuchen(self):
        for _ in range(LIMIT):
            versuch(self.client_class(), "fuchs.k7", FALSCH, ip="203.0.113.7")
        r = self.client.get(reverse("admin:auth_user_changelist"))
        self.assertContains(r, "Gesperrt (Fehlversuche)")
        self.assertContains(r, "icon-yes")

    def test_passwortwechsel_erzwingen_per_aktion(self):
        self.aktion("passwortwechsel_erzwingen", self.nutzer)
        self.assertTrue(
            Kontostatus.objects.get(benutzer=self.nutzer).muss_passwort_aendern
        )


class PasswortVergessen(TestCase):
    def test_seite_nennt_den_admin_und_ist_ohne_anmeldung_erreichbar(self):
        r = self.client.get("/passwort-vergessen/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "an den Admin wenden")
        self.assertContains(r, "keine automatische Rücksetzung per E-Mail")

    def test_link_auf_der_anmeldeseite(self):
        self.assertContains(self.client.get("/login/"), 'href="/passwort-vergessen/"')

    def test_keine_ruecksetzung_per_mail(self):
        r = self.client.post("/passwort-vergessen/", {"email": "x@example.invalid"})
        self.assertEqual(r.status_code, 405)
        self.assertEqual(mail.outbox, [])

    def test_keine_django_reset_routen(self):
        for pfad in ("/password_reset/", "/reset/abc/def/"):
            self.assertEqual(self.client.get(pfad).status_code, 404, pfad)


class Dokumentation(TestCase):
    def test_deploy_doku_beschreibt_createsuperuser_und_die_admin_schritte(self):
        from pathlib import Path

        doku = (Path(__file__).resolve().parents[2] / "docs" / "deploy.md").read_text(
            encoding="utf-8"
        )
        for stichwort in (
            "createsuperuser",
            "Nutzer anlegen",
            "Passwort setzen",
            "Sperre nach Fehlversuchen aufheben",
            "Passwort vergessen",
        ):
            self.assertIn(stichwort, doku)
