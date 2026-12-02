from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.imports.models import Aenderung, Kostenart, Stufe


class KostenartPflegeTest(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("anna", password="x")
        self.client.force_login(self.user)
        self.stufe = Stufe.objects.create(
            name="DB I", reihenfolge=1, bezugsobjekt="artikel"
        )
        self.liste = reverse("pflege:liste", args=["kostenarten"])
        self.neu = reverse("pflege:neu", args=["kostenarten"])

    def _anlegen(self) -> Kostenart:
        self.client.post(
            self.neu,
            {
                "name": "Versand",
                "stufe": self.stufe.pk,
                "begruendung": "fällt je Bestellung an",
            },
        )
        return Kostenart.objects.get()

    def test_login_pflicht(self) -> None:
        objekt = self._anlegen()
        anonym = Client()
        for url in (
            self.liste,
            self.neu,
            reverse("pflege:aendern", args=["kostenarten", objekt.pk]),
        ):
            with self.subTest(url=url):
                antwort = anonym.get(url)
                self.assertEqual(antwort.status_code, 302)
                self.assertIn(reverse("login"), antwort["Location"])
        self.assertEqual(
            anonym.post(
                self.neu,
                {
                    "name": "Versand",
                    "stufe": self.stufe.pk,
                    "begruendung": "fällt je Bestellung an",
                },
            ).status_code,
            302,
        )
        self.assertEqual(Kostenart.objects.count(), 1)

    def test_liste_und_formular_deutsch(self) -> None:
        self._anlegen()
        self.assertContains(self.client.get(self.liste), "Kostenarten")
        self.assertContains(self.client.get(self.liste), "Ändern")
        self.assertContains(self.client.get(self.neu), "Speichern")

    def test_neu_legt_an_und_protokolliert_mit_nutzer(self) -> None:
        antwort = self.client.post(
            self.neu,
            {
                "name": "Versand",
                "stufe": self.stufe.pk,
                "begruendung": "fällt je Bestellung an",
            },
        )
        self.assertRedirects(antwort, self.liste)
        self.assertEqual(Kostenart.objects.count(), 1)
        eintraege = Aenderung.objects.filter(
            modell="imports.kostenart", aktion=Aenderung.Aktion.ANGELEGT
        )
        self.assertTrue(eintraege.exists())
        self.assertEqual({a.nutzer for a in eintraege}, {self.user})

    def test_aendern_protokolliert_alt_und_neu(self) -> None:
        objekt = self._anlegen()
        url = reverse("pflege:aendern", args=["kostenarten", objekt.pk])
        self.assertRedirects(
            self.client.post(
                url,
                {
                    "name": "Versand",
                    "stufe": self.stufe.pk,
                    "begruendung": "fällt je Paket an",
                },
            ),
            self.liste,
        )
        geaendert = {
            a.feld: (a.alt, a.neu)
            for a in Aenderung.objects.filter(
                modell="imports.kostenart", aktion=Aenderung.Aktion.GEAENDERT
            )
        }
        self.assertEqual(
            geaendert["begruendung"], ("fällt je Bestellung an", "fällt je Paket an")
        )

    def test_pflichtfelder_und_doppelte_deutsch(self) -> None:
        self.assertContains(self.client.post(self.neu, {}), "Bitte ausfüllen.")
        self._anlegen()
        antwort = self.client.post(
            self.neu, {"name": "Versand", "stufe": self.stufe.pk, "begruendung": ""}
        )
        self.assertContains(antwort, "gibt es schon")
        self.assertEqual(Kostenart.objects.count(), 1)

    def test_nur_post_und_csrf(self) -> None:
        objekt = self._anlegen()
        url = reverse("pflege:aendern", args=["kostenarten", objekt.pk])
        self.client.get(url)
        self.client.get(self.neu)
        self.assertEqual(Kostenart.objects.count(), 1)
        for methode in ("put", "patch", "delete"):
            with self.subTest(methode=methode):
                self.assertEqual(getattr(self.client, methode)(url).status_code, 405)
        streng = Client(enforce_csrf_checks=True)
        streng.force_login(self.user)
        self.assertEqual(
            streng.post(
                url,
                {
                    "name": "Versand",
                    "stufe": self.stufe.pk,
                    "begruendung": "fällt je Paket an",
                },
            ).status_code,
            403,
        )
