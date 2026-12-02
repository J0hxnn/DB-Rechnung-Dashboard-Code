from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

LIMIT = 10
FALSCH = "voellig-falsches-passwort"
RICHTIG = "das-richtige-lange-passwort-1"


def versuch(client, name, passwort, ip="203.0.113.7"):
    return client.post(
        "/login/",
        {"username": name, "password": passwort},
        headers={"x-forwarded-for": ip},
        REMOTE_ADDR="10.0.0.1",  # Adresse des Proxys
    )


def eingeloggt(response):
    return response.status_code == 302


class BruteForceTest(TestCase):
    def setUp(self):
        for name in ("fuchs.k7", "dachs.m3"):
            get_user_model().objects.create_user(name, password=RICHTIG)

    def test_30_fehlversuche_sperren_ab_dem_limit(self):
        ergebnisse = [
            versuch(self.client, "fuchs.k7", FALSCH).status_code for _ in range(30)
        ]
        self.assertEqual(ergebnisse[: LIMIT - 1], [200] * (LIMIT - 1))
        self.assertTrue(
            all(code == 429 for code in ergebnisse[LIMIT - 1 :]), ergebnisse
        )
        # auch das richtige Passwort kommt jetzt nicht mehr durch
        self.assertFalse(eingeloggt(versuch(self.client, "fuchs.k7", RICHTIG)))

    def test_limit_ist_deutlich_unter_100(self):
        from django.conf import settings

        self.assertLess(settings.AXES_FAILURE_LIMIT, 100)
        self.assertEqual(settings.AXES_LOCKOUT_PARAMETERS, ["username", "ip_address"])

    def test_erfolgreicher_login_setzt_zaehler_zurueck(self):
        for _ in range(LIMIT - 1):
            versuch(self.client, "fuchs.k7", FALSCH)
        self.assertTrue(eingeloggt(versuch(self.client, "fuchs.k7", RICHTIG)))
        self.client.logout()
        for _ in range(LIMIT - 1):
            self.assertEqual(versuch(self.client, "fuchs.k7", FALSCH).status_code, 200)
        self.assertTrue(eingeloggt(versuch(self.client, "fuchs.k7", RICHTIG)))

    def test_sperre_je_konto_gilt_von_jeder_ip(self):
        for _ in range(LIMIT):
            versuch(self.client, "fuchs.k7", FALSCH, ip="203.0.113.7")
        self.assertFalse(
            eingeloggt(versuch(self.client, "fuchs.k7", RICHTIG, ip="198.51.100.9"))
        )
        # anderes Konto von anderer IP bleibt nutzbar
        self.assertTrue(
            eingeloggt(versuch(self.client, "dachs.m3", RICHTIG, ip="198.51.100.9"))
        )

    def test_sperre_je_ip_gilt_fuer_alle_konten(self):
        for i in range(LIMIT):
            versuch(self.client, f"unbekannt{i}", FALSCH, ip="203.0.113.7")
        self.assertFalse(
            eingeloggt(versuch(self.client, "dachs.m3", RICHTIG, ip="203.0.113.7"))
        )
        self.assertTrue(
            eingeloggt(versuch(self.client, "dachs.m3", RICHTIG, ip="198.51.100.9"))
        )

    def test_gefaelschter_erster_xff_eintrag_umgeht_ip_sperre_nicht(self):
        # Angreifer schickt wechselnde erste Eintraege; Caddy haengt die echte IP an.
        for i in range(LIMIT):
            self.client.post(
                "/login/",
                {"username": f"x{i}", "password": FALSCH},
                headers={"x-forwarded-for": f"1.2.3.{i}, 203.0.113.7"},
                REMOTE_ADDR="10.0.0.1",
            )
        self.assertFalse(
            eingeloggt(versuch(self.client, "dachs.m3", RICHTIG, ip="203.0.113.7"))
        )

    def test_ohne_xff_zaehlt_remote_addr(self):
        from django.test import RequestFactory

        from apps.accounts.clientip import client_ip

        r = RequestFactory().post("/login/", REMOTE_ADDR="192.0.2.5")
        self.assertEqual(client_ip(r), "192.0.2.5")
        r = RequestFactory().post(
            "/login/", headers={"x-forwarded-for": "kein-ip"}, REMOTE_ADDR="192.0.2.5"
        )
        self.assertEqual(client_ip(r), "192.0.2.5")

    def test_entsperren_per_befehl(self):
        for _ in range(LIMIT):
            versuch(self.client, "fuchs.k7", FALSCH)
        self.assertFalse(eingeloggt(versuch(self.client, "fuchs.k7", RICHTIG)))
        call_command("axes_reset_username", "fuchs.k7")
        call_command("axes_reset_ip", "203.0.113.7")
        self.assertTrue(eingeloggt(versuch(self.client, "fuchs.k7", RICHTIG)))

    @override_settings(AXES_ENABLED=True)
    def test_benutzername_statt_oeffentlicher_mailadresse(self):
        # Konten-Befehl (T-028) nutzt frei gewaehlte Benutzernamen, keine Mailadressen
        self.assertFalse(
            any(
                "@" in n
                for n in get_user_model().objects.values_list("username", flat=True)
            )
        )
