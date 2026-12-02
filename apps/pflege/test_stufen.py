from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.imports.models import Aenderung, Stufe


class StufePflegeTest(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("anna", password="x")
        self.client.force_login(self.user)
        self.liste = reverse("pflege:liste", args=["stufen"])
        self.neu = reverse("pflege:neu", args=["stufen"])

    def _anlegen(self) -> Stufe:
        self.client.post(
            self.neu, {"name": "DB I", "reihenfolge": 1, "bezugsobjekt": "artikel"}
        )
        return Stufe.objects.get()

    def test_login_pflicht(self) -> None:
        objekt = self._anlegen()
        anonym = Client()
        for url in (
            self.liste,
            self.neu,
            reverse("pflege:aendern", args=["stufen", objekt.pk]),
        ):
            with self.subTest(url=url):
                antwort = anonym.get(url)
                self.assertEqual(antwort.status_code, 302)
                self.assertIn(reverse("login"), antwort["Location"])
        self.assertEqual(
            anonym.post(
                self.neu, {"name": "DB I", "reihenfolge": 1, "bezugsobjekt": "artikel"}
            ).status_code,
            302,
        )
        self.assertEqual(Stufe.objects.count(), 1)

    def test_liste_und_formular_deutsch(self) -> None:
        self._anlegen()
        self.assertContains(self.client.get(self.liste), "DB-Stufen")
        self.assertContains(self.client.get(self.liste), "Ändern")
        self.assertContains(self.client.get(self.neu), "Speichern")

    def test_neu_legt_an_und_protokolliert_mit_nutzer(self) -> None:
        antwort = self.client.post(
            self.neu, {"name": "DB I", "reihenfolge": 1, "bezugsobjekt": "artikel"}
        )
        self.assertRedirects(antwort, self.liste)
        self.assertEqual(Stufe.objects.count(), 1)
        eintraege = Aenderung.objects.filter(
            modell="imports.stufe", aktion=Aenderung.Aktion.ANGELEGT
        )
        self.assertTrue(eintraege.exists())
        self.assertEqual({a.nutzer for a in eintraege}, {self.user})

    def test_aendern_protokolliert_alt_und_neu(self) -> None:
        objekt = self._anlegen()
        url = reverse("pflege:aendern", args=["stufen", objekt.pk])
        self.assertRedirects(
            self.client.post(
                url, {"name": "DB 1", "reihenfolge": 1, "bezugsobjekt": "artikel"}
            ),
            self.liste,
        )
        geaendert = {
            a.feld: (a.alt, a.neu)
            for a in Aenderung.objects.filter(
                modell="imports.stufe", aktion=Aenderung.Aktion.GEAENDERT
            )
        }
        self.assertEqual(geaendert["name"], ("DB I", "DB 1"))

    def test_pflichtfelder_und_doppelte_deutsch(self) -> None:
        self.assertContains(self.client.post(self.neu, {}), "Bitte ausfüllen.")
        self._anlegen()
        antwort = self.client.post(
            self.neu, {"name": "DB I", "reihenfolge": 2, "bezugsobjekt": "kanal"}
        )
        self.assertContains(antwort, "gibt es schon")
        self.assertEqual(Stufe.objects.count(), 1)

    def test_nur_post_und_csrf(self) -> None:
        objekt = self._anlegen()
        url = reverse("pflege:aendern", args=["stufen", objekt.pk])
        self.client.get(url)
        self.client.get(self.neu)
        self.assertEqual(Stufe.objects.count(), 1)
        for methode in ("put", "patch", "delete"):
            with self.subTest(methode=methode):
                self.assertEqual(getattr(self.client, methode)(url).status_code, 405)
        streng = Client(enforce_csrf_checks=True)
        streng.force_login(self.user)
        self.assertEqual(
            streng.post(
                url, {"name": "DB 1", "reihenfolge": 1, "bezugsobjekt": "artikel"}
            ).status_code,
            403,
        )
