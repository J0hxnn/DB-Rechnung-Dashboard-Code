import json
import logging
import os
import subprocess
import sys

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.utils.log import AdminEmailHandler

from config.fehlermail import OhneRequestAdminEmailHandler


@override_settings(
    ROOT_URLCONF="tests.urls_fehlermail",
    DEBUG=False,
    ADMINS=["admin@example.invalid"],
    SERVER_EMAIL="controlling@example.invalid",
    DEFAULT_EXCEPTION_REPORTER_FILTER="config.fehlermail.OhneVariablenFilter",
    ALLOWED_HOSTS=["testserver"],
)
class FehlermailTest(TestCase):
    def setUp(self):
        # Mail-Handler wie in der Produktion, aber in dieses Logging eingehängt
        self.handler = OhneRequestAdminEmailHandler()
        self.logger = logging.getLogger("django.request")
        self.logger.addHandler(self.handler)
        self.addCleanup(self.logger.removeHandler, self.handler)
        # Djangos eigener Standard-Handler würde die Anfrage mitschicken; in der Produktion ist
        # er durch config.fehlermail ersetzt (siehe settings_prod), hier entfernen.
        for name in ("django", "django.request"):
            logger = logging.getLogger(name)
            for h in list(logger.handlers):
                if isinstance(h, AdminEmailHandler) and h is not self.handler:
                    logger.removeHandler(h)
                    self.addCleanup(logger.addHandler, h)
        get_user_model().objects.create_user(
            "anna.nutzerin",
            email="anna.nutzerin@example.invalid",
            password="pw-Test-12345",
        )

    def _fehler(self):
        c = Client(raise_request_exception=False, HTTP_USER_AGENT="Geheimbrowser/1.0")
        c.login(username="anna.nutzerin", password="pw-Test-12345")
        return c.post(
            "/kaputt/",
            {"kundenname": "Erika Mustermann", "email": "erika@example.invalid"},
            REMOTE_ADDR="203.0.113.77",
            HTTP_X_FORWARDED_FOR="198.51.100.9",
        )

    def test_fehler_loest_mail_an_admins_aus(self):
        self.assertEqual(self._fehler().status_code, 500)
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.to, ["admin@example.invalid"])
        self.assertIn("/kaputt/", m.subject)
        self.assertIn("RuntimeError", m.body)
        self.assertIn("Request data not supplied", m.body)

    def test_keine_personenbezogenen_daten_in_der_mail(self):
        self._fehler()
        m = mail.outbox[0]
        text = m.subject + "\n" + m.body
        for verboten in (
            "anna.nutzerin",
            "anna.nutzerin@example.invalid",
            "anna.kunde@example.invalid",  # lokale Variable im Frame
            "Erika Mustermann",
            "erika@example.invalid",
            "203.0.113.77",
            "198.51.100.9",
            "Geheimbrowser",
        ):
            self.assertNotIn(verboten, text, verboten)

    def test_ohne_admins_keine_mail(self):
        with override_settings(ADMINS=[]):
            self._fehler()
        self.assertEqual(len(mail.outbox), 0)


def test_produktions_settings_verdrahten_fehlermails() -> None:
    skript = (
        "import json, django; django.setup(); from django.conf import settings as s; "
        "print(json.dumps({'admins': s.ADMINS, 'prefix': s.EMAIL_SUBJECT_PREFIX, "
        "'filter': s.DEFAULT_EXCEPTION_REPORTER_FILTER, "
        "'handler': s.LOGGING['handlers']['mail_admins']['class'], "
        "'logger': s.LOGGING['loggers']['django']['handlers']}))"
    )
    env = dict(os.environ)
    env.update(
        DJANGO_SETTINGS_MODULE="config.settings_prod",
        DJANGO_SECRET_KEY="ci-only-0123456789-abcdefghijklmnopqrstuvwxyz-ABCDEFGH",
        DJANGO_ALLOWED_HOSTS="example.invalid",
        DJANGO_ADMINS="a@example.invalid, b@example.invalid",
        APP_VERSION="abc1234",
    )
    r = subprocess.run(
        [sys.executable, "-c", skript],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    d = json.loads(r.stdout.strip().splitlines()[-1])
    assert d["admins"] == ["a@example.invalid", "b@example.invalid"]
    assert "abc1234" in d["prefix"]
    assert d["filter"] == "config.fehlermail.OhneVariablenFilter"
    assert d["handler"] == "config.fehlermail.OhneRequestAdminEmailHandler"
    assert "mail_admins" in d["logger"]
