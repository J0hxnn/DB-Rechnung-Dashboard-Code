from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.imports.models import Aenderung, Artikel, Einstandspreis


class EinstandspreisPflegeTest(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("anna", password="x")
        self.client.force_login(self.user)
        self.artikel = Artikel.objects.create(artikelnummer="A-1", bezeichnung="Test")
        self.liste = reverse("pflege:liste", args=["einstandspreise"])
        self.neu = reverse("pflege:neu", args=["einstandspreise"])

    def _anlegen(self) -> Einstandspreis:
        self.client.post(
            self.neu,
            {
                "artikel": self.artikel.pk,
                "gueltig_ab": "2026-01-01",
                "preis": "12.5000",
            },
        )
        return Einstandspreis.objects.get()

    def test_login_pflicht(self) -> None:
        objekt = self._anlegen()
        anonym = Client()
        for url in (
            self.liste,
            self.neu,
            reverse("pflege:aendern", args=["einstandspreise", objekt.pk]),
        ):
            with self.subTest(url=url):
                antwort = anonym.get(url)
                self.assertEqual(antwort.status_code, 302)
                self.assertIn(reverse("login"), antwort["Location"])
        self.assertEqual(
            anonym.post(
                self.neu,
                {
                    "artikel": self.artikel.pk,
                    "gueltig_ab": "2026-01-01",
                    "preis": "12.5000",
                },
            ).status_code,
            302,
        )
        self.assertEqual(Einstandspreis.objects.count(), 1)

    def test_liste_und_formular_deutsch(self) -> None:
        self._anlegen()
        self.assertContains(self.client.get(self.liste), "Einstandspreise")
        self.assertContains(self.client.get(self.liste), "Ändern")
        self.assertContains(self.client.get(self.neu), "Speichern")

    def test_neu_legt_an_und_protokolliert_mit_nutzer(self) -> None:
        antwort = self.client.post(
            self.neu,
            {
                "artikel": self.artikel.pk,
                "gueltig_ab": "2026-01-01",
                "preis": "12.5000",
            },
        )
        self.assertRedirects(antwort, self.liste)
        self.assertEqual(Einstandspreis.objects.count(), 1)
        eintraege = Aenderung.objects.filter(
            modell="imports.einstandspreis", aktion=Aenderung.Aktion.ANGELEGT
        )
        self.assertTrue(eintraege.exists())
        self.assertEqual({a.nutzer for a in eintraege}, {self.user})

    def test_aendern_protokolliert_alt_und_neu(self) -> None:
        objekt = self._anlegen()
        url = reverse("pflege:aendern", args=["einstandspreise", objekt.pk])
        self.assertRedirects(
            self.client.post(
                url,
                {
                    "artikel": self.artikel.pk,
                    "gueltig_ab": "2026-01-01",
                    "preis": "13.5000",
                },
            ),
            self.liste,
        )
        geaendert = {
            a.feld: (a.alt, a.neu)
            for a in Aenderung.objects.filter(
                modell="imports.einstandspreis", aktion=Aenderung.Aktion.GEAENDERT
            )
        }
        self.assertEqual(geaendert["preis"], ("12.5000", "13.5000"))

    def test_pflichtfelder_und_doppelte_deutsch(self) -> None:
        self.assertContains(self.client.post(self.neu, {}), "Bitte ausfüllen.")
        self._anlegen()
        antwort = self.client.post(
            self.neu,
            {"artikel": self.artikel.pk, "gueltig_ab": "2026-01-01", "preis": "9.0000"},
        )
        self.assertContains(antwort, "gibt es schon")
        self.assertEqual(Einstandspreis.objects.count(), 1)

    def test_nur_post_und_csrf(self) -> None:
        objekt = self._anlegen()
        url = reverse("pflege:aendern", args=["einstandspreise", objekt.pk])
        self.client.get(url)
        self.client.get(self.neu)
        self.assertEqual(Einstandspreis.objects.count(), 1)
        for methode in ("put", "patch", "delete"):
            with self.subTest(methode=methode):
                self.assertEqual(getattr(self.client, methode)(url).status_code, 405)
        streng = Client(enforce_csrf_checks=True)
        streng.force_login(self.user)
        self.assertEqual(
            streng.post(
                url,
                {
                    "artikel": self.artikel.pk,
                    "gueltig_ab": "2026-01-01",
                    "preis": "13.5000",
                },
            ).status_code,
            403,
        )
