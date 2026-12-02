from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.imports.models import Aenderung, Gebuehrenregel, Kanal


class GebuehrenregelPflegeTest(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("anna", password="x")
        self.client.force_login(self.user)
        self.kanal = Kanal.objects.create(name="TB.One")
        self.liste = reverse("pflege:liste", args=["gebuehrenregeln"])
        self.neu = reverse("pflege:neu", args=["gebuehrenregeln"])

    def _anlegen(self) -> Gebuehrenregel:
        self.client.post(
            self.neu,
            {
                "kanal": self.kanal.pk,
                "art": "provision",
                "satz": "0.1500",
                "pauschale": "0.00",
                "gueltig_ab": "2026-01-01",
            },
        )
        return Gebuehrenregel.objects.get()

    def test_login_pflicht(self) -> None:
        objekt = self._anlegen()
        anonym = Client()
        for url in (
            self.liste,
            self.neu,
            reverse("pflege:aendern", args=["gebuehrenregeln", objekt.pk]),
        ):
            with self.subTest(url=url):
                antwort = anonym.get(url)
                self.assertEqual(antwort.status_code, 302)
                self.assertIn(reverse("login"), antwort["Location"])
        self.assertEqual(
            anonym.post(
                self.neu,
                {
                    "kanal": self.kanal.pk,
                    "art": "provision",
                    "satz": "0.1500",
                    "pauschale": "0.00",
                    "gueltig_ab": "2026-01-01",
                },
            ).status_code,
            302,
        )
        self.assertEqual(Gebuehrenregel.objects.count(), 1)

    def test_liste_und_formular_deutsch(self) -> None:
        self._anlegen()
        self.assertContains(self.client.get(self.liste), "Gebührenregeln")
        self.assertContains(self.client.get(self.liste), "Ändern")
        self.assertContains(self.client.get(self.neu), "Speichern")

    def test_neu_legt_an_und_protokolliert_mit_nutzer(self) -> None:
        antwort = self.client.post(
            self.neu,
            {
                "kanal": self.kanal.pk,
                "art": "provision",
                "satz": "0.1500",
                "pauschale": "0.00",
                "gueltig_ab": "2026-01-01",
            },
        )
        self.assertRedirects(antwort, self.liste)
        self.assertEqual(Gebuehrenregel.objects.count(), 1)
        eintraege = Aenderung.objects.filter(
            modell="imports.gebuehrenregel", aktion=Aenderung.Aktion.ANGELEGT
        )
        self.assertTrue(eintraege.exists())
        self.assertEqual({a.nutzer for a in eintraege}, {self.user})

    def test_aendern_protokolliert_alt_und_neu(self) -> None:
        objekt = self._anlegen()
        url = reverse("pflege:aendern", args=["gebuehrenregeln", objekt.pk])
        self.assertRedirects(
            self.client.post(
                url,
                {
                    "kanal": self.kanal.pk,
                    "art": "provision",
                    "satz": "0.1600",
                    "pauschale": "0.00",
                    "gueltig_ab": "2026-01-01",
                },
            ),
            self.liste,
        )
        geaendert = {
            a.feld: (a.alt, a.neu)
            for a in Aenderung.objects.filter(
                modell="imports.gebuehrenregel", aktion=Aenderung.Aktion.GEAENDERT
            )
        }
        self.assertEqual(geaendert["satz"], ("0.1500", "0.1600"))

    def test_pflichtfelder_und_doppelte_deutsch(self) -> None:
        self.assertContains(self.client.post(self.neu, {}), "Bitte ausfüllen.")
        self._anlegen()
        antwort = self.client.post(
            self.neu,
            {
                "kanal": self.kanal.pk,
                "art": "provision",
                "satz": "0.2000",
                "pauschale": "0.00",
                "gueltig_ab": "2026-01-01",
            },
        )
        self.assertContains(antwort, "gibt es schon")
        self.assertEqual(Gebuehrenregel.objects.count(), 1)

    def test_nur_post_und_csrf(self) -> None:
        objekt = self._anlegen()
        url = reverse("pflege:aendern", args=["gebuehrenregeln", objekt.pk])
        self.client.get(url)
        self.client.get(self.neu)
        self.assertEqual(Gebuehrenregel.objects.count(), 1)
        for methode in ("put", "patch", "delete"):
            with self.subTest(methode=methode):
                self.assertEqual(getattr(self.client, methode)(url).status_code, 405)
        streng = Client(enforce_csrf_checks=True)
        streng.force_login(self.user)
        self.assertEqual(
            streng.post(
                url,
                {
                    "kanal": self.kanal.pk,
                    "art": "provision",
                    "satz": "0.1600",
                    "pauschale": "0.00",
                    "gueltig_ab": "2026-01-01",
                },
            ).status_code,
            403,
        )
