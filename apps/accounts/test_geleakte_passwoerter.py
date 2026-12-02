import hashlib
from unittest import mock

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.test import TestCase

HIBP = "apps.accounts.validators.hibp_antwort"
PW = "Ein-gutes-langes-Passwort-2026"


def sha1(pw):
    return hashlib.sha1(pw.encode(), usedforsecurity=False).hexdigest().upper()


class HaeufigeTest(TestCase):
    @mock.patch(HIBP, return_value="")
    def test_haeufiges_passwort_mit_begruendung_abgelehnt(self, _):
        with self.assertRaises(ValidationError) as ctx:
            validate_password("polniypizdec0211")
        self.assertTrue(
            any("häufig" in m or "common" in m.lower() for m in ctx.exception.messages)
        )


class GeleaktTest(TestCase):
    @mock.patch(HIBP)
    def test_geleaktes_passwort_abgelehnt_und_nur_praefix_gesendet(self, api):
        h = sha1(PW)
        api.return_value = f"0000000000000000000000000000000000A:3\r\n{h[5:]}:42\r\n"
        with self.assertRaises(ValidationError) as ctx:
            validate_password(PW)
        self.assertEqual(ctx.exception.error_list[0].code, "password_pwned")
        api.assert_called_once_with(h[:5])
        self.assertEqual(len(api.call_args.args[0]), 5)

    @mock.patch(HIBP)
    def test_nicht_geleaktes_passwort_akzeptiert(self, api):
        api.return_value = "0000000000000000000000000000000000A:3\r\n"
        validate_password(PW)

    @mock.patch(HIBP)
    def test_padding_eintraege_mit_null_zaehlen_nicht(self, api):
        api.return_value = f"{sha1(PW)[5:]}:0\r\n"
        validate_password(PW)

    @mock.patch(HIBP, side_effect=OSError("offline"))
    def test_api_ausfall_nimmt_passwort_an_und_warnt(self, _):
        with self.assertLogs("apps.accounts.validators", "WARNING"):
            validate_password(PW)
