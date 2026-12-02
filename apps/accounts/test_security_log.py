from django.contrib.auth import get_user_model
from django.test import TestCase

from . import security_log


class SicherheitsProtokollTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("anna", password="geheim-123")

    def _log(self):
        return self.assertLogs("security", level="INFO")

    def test_login_erfolg_und_logout(self):
        with self._log() as cm:
            self.client.force_login(self.user)
            self.client.logout()
        text = "\n".join(cm.output)
        self.assertIn("ereignis=login_erfolgreich", text)
        self.assertIn("ereignis=logout", text)

    def test_login_fehlgeschlagen_ohne_passwort(self):
        with self._log() as cm:
            # echter Anmeldeversuch über die Anmeldeseite (axes braucht die Anfrage)
            self.client.post(
                "/login/", {"username": "anna", "password": "falsch-GEHEIM-999"}
            )
        text = "\n".join(cm.output)
        self.assertIn("ereignis=login_fehlgeschlagen", text)
        self.assertIn("anna", text)
        self.assertNotIn("falsch-GEHEIM-999", text)

    def test_zeilenumbruch_wird_neutralisiert(self):
        with self._log() as cm:
            security_log.login_fehlgeschlagen(None, "x\nereignis=login_erfolgreich\r")
        self.assertEqual(len(cm.output), 1)
        self.assertNotIn("\n", cm.output[0])
        self.assertIn("\\x0a", cm.output[0])

    def test_sperre_entsperrung_upload_passwort(self):
        with self._log() as cm:
            security_log.sperre("anna", ip="203.0.113.5")
            security_log.entsperrung("anna", wer="admin")
            security_log.passwort_geaendert(None, self.user)
            security_log.upload(self.user, "a.csv", "ab" * 32, "angenommen")
        text = "\n".join(cm.output)
        for name in ("sperre", "entsperrung", "passwort_geaendert", "upload"):
            self.assertIn(f"ereignis={name}", text)
        self.assertIn("sha256=", text)

    def test_csrf_fehler_wird_protokolliert(self):
        from django.test import Client

        c = Client(enforce_csrf_checks=True)
        with self._log() as cm:
            r = c.post("/admin/login/", {"x": "1"})
        self.assertEqual(r.status_code, 403)
        text = "\n".join(cm.output)
        self.assertIn("ereignis=csrf_fehler", text)

    def test_session_id_nie_im_log(self):
        self.client.force_login(self.user)
        sid = self.client.cookies["sessionid"].value
        with self._log() as cm:
            self.client.logout()
        self.assertNotIn(sid, "\n".join(cm.output))
