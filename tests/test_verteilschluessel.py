"""T-113: Verteilschlüssel je Kostentopf, gültig ab, mit Pflegeseite (Warnung bei DB1)."""

from datetime import date

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from apps.ads.models import Verteilschluessel
from apps.ads.schluessel import schluessel_fuer, schluessel_je_topf
from apps.imports.models import Aenderung, Artikelgruppe, Kanal
from calc.ads_verteilung import Schluessel, Topf


class ModellTest(TestCase):
    def setUp(self) -> None:
        self.kanal = Kanal.objects.create(name="TB.One")
        self.gruppe = Artikelgruppe.objects.create(name="Sneaker")

    def test_arten_und_db1_hinweis_im_namen(self) -> None:
        self.assertEqual(
            [a.value for a in Verteilschluessel.Art],
            ["nettoumsatz", "stueckzahl", "klicks", "db1"],
        )
        self.assertIn("verschleiert Verluste", Verteilschluessel.Art.DB1.label)

    def test_genau_ein_topf(self) -> None:
        with self.assertRaises(IntegrityError), transaction.atomic():
            Verteilschluessel.objects.create(
                gueltig_ab=date(2026, 1, 1), schluessel="klicks"
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Verteilschluessel.objects.create(
                kanal=self.kanal,
                artikelgruppe=self.gruppe,
                gueltig_ab=date(2026, 1, 1),
                schluessel="klicks",
            )

    def test_je_topf_und_datum_eindeutig(self) -> None:
        Verteilschluessel.objects.create(
            kanal=self.kanal, gueltig_ab=date(2026, 1, 1), schluessel="klicks"
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Verteilschluessel.objects.create(
                kanal=self.kanal, gueltig_ab=date(2026, 1, 1), schluessel="stueckzahl"
            )
        # anderer Topf mit gleichem Datum ist erlaubt
        Verteilschluessel.objects.create(
            artikelgruppe=self.gruppe,
            gueltig_ab=date(2026, 1, 1),
            schluessel="stueckzahl",
        )

    def test_topf_und_anzeige(self) -> None:
        v = Verteilschluessel.objects.create(
            kanal=self.kanal, gueltig_ab=date(2026, 1, 1), schluessel="db1"
        )
        self.assertEqual(v.topf, self.kanal)
        self.assertIn("verschleiert Verluste", v.schluessel_anzeige)
        w = Verteilschluessel.objects.create(
            artikelgruppe=self.gruppe, gueltig_ab=date(2026, 1, 1), schluessel="klicks"
        )
        self.assertEqual(w.schluessel_anzeige, "Klicks")


class GueltigkeitTest(TestCase):
    def setUp(self) -> None:
        self.kanal = Kanal.objects.create(name="TB.One")
        self.gruppe = Artikelgruppe.objects.create(name="Sneaker")
        Verteilschluessel.objects.create(
            kanal=self.kanal, gueltig_ab=date(2026, 3, 1), schluessel="stueckzahl"
        )
        Verteilschluessel.objects.create(
            kanal=self.kanal, gueltig_ab=date(2026, 6, 1), schluessel="klicks"
        )

    def test_standard_ohne_eintrag_ist_nettoumsatz(self) -> None:
        self.assertIs(
            schluessel_fuer(self.gruppe, date(2026, 7, 1)), Schluessel.NETTOUMSATZ
        )
        self.assertIs(
            schluessel_fuer(self.kanal, date(2026, 2, 28)), Schluessel.NETTOUMSATZ
        )

    def test_jungster_eintrag_bis_zum_datum_gilt(self) -> None:
        self.assertIs(
            schluessel_fuer(self.kanal, date(2026, 3, 1)), Schluessel.STUECKZAHL
        )
        self.assertIs(
            schluessel_fuer(self.kanal, date(2026, 5, 31)), Schluessel.STUECKZAHL
        )
        self.assertIs(schluessel_fuer(self.kanal, date(2026, 6, 1)), Schluessel.KLICKS)

    def test_alte_monate_bleiben_nach_einer_aenderung(self) -> None:
        Verteilschluessel.objects.create(
            kanal=self.kanal, gueltig_ab=date(2026, 9, 1), schluessel="db1"
        )
        self.assertIs(schluessel_fuer(self.kanal, date(2026, 8, 31)), Schluessel.KLICKS)
        self.assertIs(schluessel_fuer(self.kanal, date(2026, 9, 1)), Schluessel.DB1)

    def test_je_topf_fuer_den_rechenkern(self) -> None:
        Verteilschluessel.objects.create(
            artikelgruppe=self.gruppe, gueltig_ab=date(2026, 1, 1), schluessel="klicks"
        )
        m = schluessel_je_topf(date(2026, 7, 1))
        self.assertEqual(m[Topf("kanal", "TB.One")], Schluessel.KLICKS)
        self.assertEqual(m[Topf("gruppe", "Sneaker")], Schluessel.KLICKS)
        self.assertEqual(len(m), 2)

    def test_je_topf_ohne_eintraege_ist_leer(self) -> None:
        self.assertEqual(schluessel_je_topf(date(2020, 1, 1)), {})


class PflegeseiteTest(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("anna", password="x")
        self.client.force_login(self.user)
        self.kanal = Kanal.objects.create(name="TB.One")
        self.gruppe = Artikelgruppe.objects.create(name="Sneaker")
        self.liste = reverse("pflege:liste", args=["verteilschluessel"])
        self.neu = reverse("pflege:neu", args=["verteilschluessel"])

    def test_login_pflicht(self) -> None:
        anonym = Client()
        self.assertEqual(anonym.get(self.liste).status_code, 302)
        self.assertEqual(anonym.post(self.neu, {}).status_code, 302)

    def test_seite_steht_in_der_uebersicht(self) -> None:
        self.assertContains(
            self.client.get(reverse("pflege:uebersicht")), "Verteilschlüssel"
        )

    def test_neu_legt_an_und_protokolliert(self) -> None:
        r = self.client.post(
            self.neu,
            {
                "kanal": self.kanal.pk,
                "schluessel": "stueckzahl",
                "gueltig_ab": "2026-01-01",
            },
        )
        self.assertEqual(r.status_code, 302)
        v = Verteilschluessel.objects.get()
        self.assertEqual(v.schluessel, "stueckzahl")
        felder = {
            a.feld: a for a in Aenderung.objects.filter(modell="ads.verteilschluessel")
        }
        self.assertEqual(felder["schluessel"].neu, "stueckzahl")
        self.assertEqual(felder["schluessel"].nutzer_name, "anna")

    def test_liste_zeigt_topf_und_schluessel(self) -> None:
        Verteilschluessel.objects.create(
            kanal=self.kanal, gueltig_ab=date(2026, 1, 1), schluessel="klicks"
        )
        text = self.client.get(self.liste).content.decode()
        for erwartet in ("Verteilschlüssel", "TB.One", "Klicks", "Gültig ab"):
            self.assertIn(erwartet, text)

    def test_genau_ein_topf(self) -> None:
        r = self.client.post(
            self.neu, {"schluessel": "klicks", "gueltig_ab": "2026-01-01"}
        )
        self.assertContains(r, "Genau einen Kostentopf")
        self.assertEqual(Verteilschluessel.objects.count(), 0)
        r = self.client.post(
            self.neu,
            {
                "kanal": self.kanal.pk,
                "artikelgruppe": self.gruppe.pk,
                "schluessel": "klicks",
                "gueltig_ab": "2026-01-01",
            },
        )
        self.assertContains(r, "Genau einen Kostentopf")

    def test_db1_zeigt_den_warnhinweis_im_formular(self) -> None:
        text = self.client.get(self.neu).content.decode()
        self.assertIn("verschleiert Verluste", text)

    def test_db1_nur_mit_bestaetigung(self) -> None:
        daten = {
            "kanal": self.kanal.pk,
            "schluessel": "db1",
            "gueltig_ab": "2026-01-01",
        }
        r = self.client.post(self.neu, daten)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "verschleiert Verluste")
        self.assertEqual(Verteilschluessel.objects.count(), 0)
        r = self.client.post(self.neu, daten | {"db1_bestaetigt": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Verteilschluessel.objects.get().schluessel, "db1")

    def test_andere_schluessel_brauchen_keine_bestaetigung(self) -> None:
        for art in ("nettoumsatz", "stueckzahl", "klicks"):
            with self.subTest(art=art):
                r = self.client.post(
                    self.neu,
                    {
                        "artikelgruppe": self.gruppe.pk,
                        "schluessel": art,
                        "gueltig_ab": f"2026-0{('nettoumsatz', 'stueckzahl', 'klicks').index(art) + 1}-01",
                    },
                )
                self.assertEqual(r.status_code, 302)

    def test_liste_markiert_db1_mit_warnung(self) -> None:
        Verteilschluessel.objects.create(
            kanal=self.kanal, gueltig_ab=date(2026, 1, 1), schluessel="db1"
        )
        self.assertContains(self.client.get(self.liste), "verschleiert Verluste")

    def test_aendern_laesst_gueltig_ab_neue_zeile_zu(self) -> None:
        Verteilschluessel.objects.create(
            kanal=self.kanal, gueltig_ab=date(2026, 1, 1), schluessel="klicks"
        )
        r = self.client.post(
            self.neu,
            {
                "kanal": self.kanal.pk,
                "schluessel": "stueckzahl",
                "gueltig_ab": "2026-07-01",
            },
        )
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Verteilschluessel.objects.count(), 2)

    def test_doppelt_je_topf_und_datum_wird_deutsch_abgelehnt(self) -> None:
        Verteilschluessel.objects.create(
            kanal=self.kanal, gueltig_ab=date(2026, 1, 1), schluessel="klicks"
        )
        r = self.client.post(
            self.neu,
            {
                "kanal": self.kanal.pk,
                "schluessel": "stueckzahl",
                "gueltig_ab": "2026-01-01",
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Verteilschluessel.objects.count(), 1)
