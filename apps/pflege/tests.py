from datetime import date

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.ads.models import Kampagnenzuordnung
from apps.imports.models import Aenderung, Artikelgruppe, Kanal

DATEN = {
    "plattform": "Google Ads",
    "konto": "123-456",
    "kampagne": "Herbst",
    "gueltig_ab": "2026-01-01",
}


class KampagnenPflegeTest(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("anna", password="x")
        self.client.force_login(self.user)
        self.kanal = Kanal.objects.create(name="TB.One")
        self.gruppe = Artikelgruppe.objects.create(name="Sneaker")
        self.liste = reverse("pflege:liste", args=["kampagnen"])
        self.neu = reverse("pflege:neu", args=["kampagnen"])

    def test_login_pflicht_fuer_alle_seiten(self) -> None:
        z = Kampagnenzuordnung.objects.create(
            **DATEN | {"gueltig_ab": date(2026, 1, 1)}, kanal=self.kanal
        )
        anonym = Client()
        for url in (
            reverse("pflege:uebersicht"),
            self.liste,
            self.neu,
            reverse("pflege:aendern", args=["kampagnen", z.pk]),
        ):
            with self.subTest(url=url):
                antwort = anonym.get(url)
                self.assertEqual(antwort.status_code, 302)
                self.assertIn(reverse("login"), antwort["Location"])
        self.assertEqual(anonym.post(self.neu, DATEN).status_code, 302)
        self.assertEqual(Kampagnenzuordnung.objects.count(), 1)

    def test_liste_und_formulare_zeigen_deutsche_texte(self) -> None:
        Kampagnenzuordnung.objects.create(
            **DATEN | {"gueltig_ab": date(2026, 1, 1)}, kanal=self.kanal
        )
        seite = self.client.get(self.liste).content.decode()
        for text in ("Kampagnenzuordnungen", "Gültig ab", "TB.One", "Ändern"):
            self.assertIn(text, seite)
        formular = self.client.get(self.neu).content.decode()
        for text in ("Gültig ab", "Kostentopf: Produktgruppe", "Speichern"):
            self.assertIn(text, formular)

    def test_neu_legt_an_und_protokolliert_mit_nutzer(self) -> None:
        antwort = self.client.post(self.neu, DATEN | {"kanal": self.kanal.pk})
        self.assertRedirects(antwort, self.liste)
        z = Kampagnenzuordnung.objects.get()
        self.assertEqual(z.kanal, self.kanal)
        eintrag = Aenderung.objects.filter(
            modell="ads.kampagnenzuordnung", aktion=Aenderung.Aktion.ANGELEGT
        )
        self.assertTrue(eintrag.exists())
        self.assertEqual({a.nutzer for a in eintrag}, {self.user})

    def test_aendern_protokolliert_alt_und_neu(self) -> None:
        z = Kampagnenzuordnung.objects.create(
            **DATEN | {"gueltig_ab": date(2026, 1, 1)}, kanal=self.kanal
        )
        url = reverse("pflege:aendern", args=["kampagnen", z.pk])
        antwort = self.client.post(url, DATEN | {"artikelgruppe": self.gruppe.pk})
        self.assertRedirects(antwort, self.liste)
        z.refresh_from_db()
        self.assertEqual(z.artikelgruppe, self.gruppe)
        self.assertIsNone(z.kanal)
        geaendert = {
            a.feld: (a.alt, a.neu)
            for a in Aenderung.objects.filter(
                modell="ads.kampagnenzuordnung", aktion=Aenderung.Aktion.GEAENDERT
            )
        }
        self.assertEqual(geaendert["kanal"], ("TB.One", ""))
        self.assertEqual(geaendert["artikelgruppe"], ("", "Sneaker"))

    def test_gueltig_ab_neue_zeile_laesst_die_alte_bestehen(self) -> None:
        Kampagnenzuordnung.objects.create(
            **DATEN | {"gueltig_ab": date(2026, 1, 1)}, kanal=self.kanal
        )
        self.client.post(
            self.neu,
            DATEN | {"gueltig_ab": "2026-07-01", "artikelgruppe": self.gruppe.pk},
        )
        self.assertEqual(Kampagnenzuordnung.objects.count(), 2)

    def test_genau_ein_topf_sonst_fehlermeldung_auf_deutsch(self) -> None:
        for extra in ({}, {"kanal": self.kanal.pk, "artikelgruppe": self.gruppe.pk}):
            with self.subTest(extra=list(extra)):
                antwort = self.client.post(self.neu, DATEN | extra)
                self.assertEqual(antwort.status_code, 200)
                self.assertContains(antwort, "Genau einen Kostentopf wählen")
        self.assertEqual(Kampagnenzuordnung.objects.count(), 0)

    def test_doppelter_eintrag_wird_deutsch_abgelehnt(self) -> None:
        Kampagnenzuordnung.objects.create(
            **DATEN | {"gueltig_ab": date(2026, 1, 1)}, kanal=self.kanal
        )
        antwort = self.client.post(self.neu, DATEN | {"kanal": self.kanal.pk})
        self.assertContains(antwort, "gibt es schon")
        self.assertEqual(Kampagnenzuordnung.objects.count(), 1)

    def test_pflichtfelder_deutsch(self) -> None:
        antwort = self.client.post(self.neu, {"kanal": self.kanal.pk})
        self.assertContains(antwort, "Bitte ausfüllen.")

    def test_aenderungen_nur_per_post_und_mit_csrf(self) -> None:
        z = Kampagnenzuordnung.objects.create(
            **DATEN | {"gueltig_ab": date(2026, 1, 1)}, kanal=self.kanal
        )
        url = reverse("pflege:aendern", args=["kampagnen", z.pk])
        self.client.get(url)
        self.client.get(self.neu)
        self.assertEqual(Kampagnenzuordnung.objects.count(), 1)
        for methode in ("put", "patch", "delete"):
            with self.subTest(methode=methode):
                self.assertEqual(getattr(self.client, methode)(url).status_code, 405)
        self.assertEqual(self.client.post(self.liste).status_code, 405)
        streng = Client(enforce_csrf_checks=True)
        streng.force_login(self.user)
        self.assertEqual(
            streng.post(url, DATEN | {"kanal": self.kanal.pk}).status_code, 403
        )
        z.refresh_from_db()
        self.assertEqual(z.kanal, self.kanal)

    def test_unbekannte_seite_und_unbekannter_eintrag_sind_404(self) -> None:
        self.assertEqual(self.client.get("/pflege/gibtesnicht/").status_code, 404)
        self.assertEqual(
            self.client.get(
                reverse("pflege:aendern", args=["kampagnen", 999])
            ).status_code,
            404,
        )
