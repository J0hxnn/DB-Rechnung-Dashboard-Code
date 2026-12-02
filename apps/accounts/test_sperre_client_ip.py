"""Die IP-Sperre zählt die Adresse, die die ClientIpMiddleware aus vertrauten Proxys setzt.

Ein gefälschter X-Forwarded-For-Header von einer nicht vertrauten Adresse darf weder die
gesperrte IP verändern noch die Sperre umgehen (Sicherheitsfix zu T-032/T-039).
"""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from .test_bruteforce import FALSCH, LIMIT, RICHTIG, eingeloggt, versuch

MIDDLEWARE = [
    "config.middleware.ClientIpMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "apps.imports.middleware.AktuellerNutzerMiddleware",
    "apps.accounts.middleware.PasswortWechselErzwingenMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "axes.middleware.AxesMiddleware",
]
PROXY = "172.20.0.5"  # vertrauter Caddy


@override_settings(MIDDLEWARE=MIDDLEWARE, TRUSTED_PROXIES=("172.20.0.0/24",))
class GesperrteIpTest(TestCase):
    def setUp(self):
        for name in ("fuchs.k7", "dachs.m3"):
            get_user_model().objects.create_user(name, password=RICHTIG)

    def fehlversuche(self, anzahl, remote, xff=None, name="unbekannt"):
        for i in range(anzahl):
            extra = {"headers": {"x-forwarded-for": xff.format(i=i)}} if xff else {}
            versuch(self.client, f"{name}{i}", FALSCH, ip=remote, **extra)

    def test_gefaelschter_xff_von_nicht_vertrauter_adresse_aendert_die_gesperrte_ip_nicht(
        self,
    ):
        # Angreifer 203.0.113.9 verbindet sich direkt und gibt vor, jedes Mal ein anderer zu sein.
        self.fehlversuche(LIMIT, "203.0.113.9", xff="198.51.100.{i}")
        # Gesperrt ist seine echte Adresse, auch mit einem neuen gefälschten Eintrag und gültigem Konto.
        r = versuch(
            self.client,
            "dachs.m3",
            RICHTIG,
            ip="203.0.113.9",
            headers={"x-forwarded-for": "192.0.2.77"},
        )
        self.assertFalse(eingeloggt(r))
        # Ein unbeteiligter Nutzer von einer anderen Adresse ist nicht betroffen.
        self.assertTrue(
            eingeloggt(versuch(self.client, "dachs.m3", RICHTIG, ip="198.51.100.20"))
        )

    def test_gefaelschter_xff_gibt_dem_angreifer_keine_neuen_versuche(self):
        # Jede gefälschte Adresse wäre ein neuer Zähler; so lange die echte Adresse zählt, sperrt es.
        self.fehlversuche(LIMIT, "203.0.113.9", xff="10.9.9.{i}")
        self.assertFalse(
            eingeloggt(
                versuch(
                    self.client,
                    "fuchs.k7",
                    RICHTIG,
                    ip="203.0.113.9",
                    headers={"x-forwarded-for": "198.51.100.8"},
                )
            )
        )

    def test_gefaelschter_xff_stiehlt_keine_fremde_sperre(self):
        # Der Angreifer kann unbeteiligte Adressen nicht sperren, indem er sie im Header nennt.
        self.fehlversuche(LIMIT, "203.0.113.9", xff="198.51.100.50")
        self.assertTrue(
            eingeloggt(versuch(self.client, "dachs.m3", RICHTIG, ip="198.51.100.50"))
        )

    def test_vom_vertrauten_proxy_zaehlt_die_echte_client_ip(self):
        # Caddy haengt die Client-Adresse an; vorn eingeschmuggelte Eintraege zaehlen nicht.
        self.fehlversuche(LIMIT, PROXY, xff="1.2.3.{i}, 203.0.113.9")
        gesperrt = versuch(
            self.client,
            "dachs.m3",
            RICHTIG,
            ip=PROXY,
            headers={"x-forwarded-for": "5.5.5.5, 203.0.113.9"},
        )
        self.assertFalse(eingeloggt(gesperrt))
        andere = versuch(
            self.client,
            "dachs.m3",
            RICHTIG,
            ip=PROXY,
            headers={"x-forwarded-for": "198.51.100.20"},
        )
        self.assertTrue(
            eingeloggt(andere)
        )  # anderer Client hinter demselben Proxy ist frei


class OhneMiddlewareTest(TestCase):
    """Ohne ClientIpMiddleware (Entwicklung, Tests) zählt REMOTE_ADDR; der Header wird ignoriert."""

    def setUp(self):
        get_user_model().objects.create_user("fuchs.k7", password=RICHTIG)

    def test_header_wird_nicht_gelesen(self):
        for i in range(LIMIT):
            versuch(
                self.client,
                f"x{i}",
                FALSCH,
                ip="203.0.113.9",
                headers={"x-forwarded-for": f"1.1.1.{i}"},
            )
        r = versuch(
            self.client,
            "fuchs.k7",
            RICHTIG,
            ip="203.0.113.9",
            headers={"x-forwarded-for": "198.51.100.9"},
        )
        self.assertFalse(eingeloggt(r))
