import itertools
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.imports import abschluss
from apps.imports.models import Aenderung, Import, Kanal, Periode
from tests.xss_nutzlasten import NUTZLASTEN, pruefe_escaped

from .abstimmung import abschlusspruefung, ads_abstimmung
from .firmenebene import (
    FirmenebeneFehler,
    buche_auf_firmenebene,
    hebe_auf,
    offene_kampagnen,
)
from .models import AdsKostensatz, FirmenebenenBuchung

ZEILE = itertools.count(1)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class Basis(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.nutzer = get_user_model().objects.create_user("anna", password="x")
        cls.kanal = Kanal.objects.create(name="Avocado Store")
        cls.periode = Periode.objects.create(
            jahr=2026, monat=11, beginn=date(2026, 11, 1), ende=date(2026, 11, 30)
        )
        cls.lauf = Import.objects.create(
            periode=cls.periode,
            kanal=cls.kanal,
            quelle="t",
            status=Import.Status.UEBERNOMMEN,
        )

    def satz(self, kampagne="Reichweite", kosten="10.00", tag=3, plattform="Meta Ads"):
        return AdsKostensatz.objects.create(
            datum=date(2026, 11, tag),
            plattform=plattform,
            konto="999",
            kampagne=kampagne,
            klicks=1,
            impressionen=1,
            kosten_netto=Decimal(kosten),
            import_lauf=self.lauf,
            zeile_nr=next(ZEILE),
        )


class Logik(Basis):
    def test_offene_kampagnen_gruppiert_und_nach_kosten_sortiert(self):
        self.satz("A", "5.00")
        self.satz("B", "7.00")
        self.satz("B", "1.50", tag=4)
        offen = offene_kampagnen(self.periode)
        self.assertEqual(
            [(o.kampagne, o.saetze, o.kosten) for o in offen],
            [("B", 2, Decimal("8.50")), ("A", 1, Decimal("5.00"))],
        )

    def test_buchen_macht_den_monat_abschlussfaehig(self):
        self.satz()
        self.assertTrue(abschlusspruefung(self.periode))
        b = buche_auf_firmenebene(
            self.periode,
            "Meta Ads",
            "999",
            "Reichweite",
            "  Markenwerbung  ",
            self.nutzer,
        )
        self.assertEqual(b.begruendung, "Markenwerbung")
        self.assertEqual((b.nutzer, b.nutzer_name), (self.nutzer, "anna"))
        self.assertIsNotNone(b.zeitpunkt)
        self.assertEqual(abschlusspruefung(self.periode), [])
        self.assertEqual(ads_abstimmung(self.periode).abschlussfaehig, True)
        self.assertEqual(offene_kampagnen(self.periode), [])

    def test_ohne_begruendung_nicht_moeglich(self):
        self.satz()
        for text in ("", "   ", None):
            with self.assertRaisesRegex(FirmenebeneFehler, "Begründung"):
                buche_auf_firmenebene(
                    self.periode, "Meta Ads", "999", "Reichweite", text, self.nutzer
                )
        with self.assertRaisesRegex(FirmenebeneFehler, "länger"):
            buche_auf_firmenebene(
                self.periode, "Meta Ads", "999", "Reichweite", "x" * 2001, self.nutzer
            )
        self.assertEqual(FirmenebenenBuchung.objects.count(), 0)

    def test_nur_kampagnen_mit_nicht_zugeordneten_kosten(self):
        self.satz()
        with self.assertRaisesRegex(FirmenebeneFehler, "keine nicht zugeordneten"):
            buche_auf_firmenebene(
                self.periode, "Meta Ads", "999", "Gibt es nicht", "x", self.nutzer
            )

    def test_doppelt_buchen_nicht_moeglich(self):
        self.satz()
        buche_auf_firmenebene(
            self.periode, "Meta Ads", "999", "Reichweite", "x", self.nutzer
        )
        with self.assertRaises(FirmenebeneFehler):
            buche_auf_firmenebene(
                self.periode, "Meta Ads", "999", "Reichweite", "y", self.nutzer
            )
        self.assertEqual(FirmenebenenBuchung.objects.count(), 1)

    def test_abgeschlossene_periode_nimmt_keine_buchung_an(self):
        self.satz()
        b = buche_auf_firmenebene(
            self.periode, "Meta Ads", "999", "Reichweite", "x", self.nutzer
        )
        abschluss.abschliessen(self.periode, self.nutzer)
        with self.assertRaisesRegex(FirmenebeneFehler, "abgeschlossen"):
            hebe_auf(b)
        self.assertEqual(FirmenebenenBuchung.objects.count(), 1)
        self.satz(
            "Neu", tag=9
        )  # nachträglich (nur Test): Buchung in geschlossener Periode
        with self.assertRaisesRegex(FirmenebeneFehler, "abgeschlossen"):
            buche_auf_firmenebene(
                self.periode, "Meta Ads", "999", "Neu", "x", self.nutzer
            )

    def test_aufheben(self):
        self.satz()
        b = buche_auf_firmenebene(
            self.periode, "Meta Ads", "999", "Reichweite", "x", self.nutzer
        )
        hebe_auf(b)
        self.assertEqual(FirmenebenenBuchung.objects.count(), 0)
        self.assertEqual(len(offene_kampagnen(self.periode)), 1)

    def test_aenderungsprotokoll(self):
        self.satz()
        b = buche_auf_firmenebene(
            self.periode, "Meta Ads", "999", "Reichweite", "Markenwerbung", self.nutzer
        )
        pk = b.pk
        hebe_auf(b)  # danach hat das Objekt keine pk mehr
        eintraege = Aenderung.objects.filter(
            modell="ads.firmenebenenbuchung", objekt_id=str(pk)
        )
        self.assertTrue(
            eintraege.filter(
                aktion="angelegt", feld="begruendung", neu="Markenwerbung"
            ).exists()
        )
        self.assertTrue(eintraege.filter(aktion="geloescht").exists())


class Oberflaeche(Basis):
    def setUp(self):
        self.client.force_login(self.nutzer)
        self.satz()

    def post_buchen(self, **extra):
        daten = {
            "periode": "2026-11",
            "plattform": "Meta Ads",
            "konto": "999",
            "kampagne": "Reichweite",
            "begruendung": "Markenwerbung",
            **extra,
        }
        return self.client.post(reverse("ads:firmenebene_buchen"), daten, follow=True)

    def test_seite_listet_die_nicht_zugeordneten_kampagnen(self):
        r = self.client.get(reverse("ads:firmenebene"), {"periode": "2026-11"})
        self.assertContains(r, "Reichweite")
        self.assertContains(r, "10.00")
        self.assertContains(r, "Auf Firmenebene buchen")
        self.assertContains(r, f'href="{reverse("perioden")}"')

    def test_buchen_ueber_die_oberflaeche_dann_abschluss_moeglich(self):
        r = self.post_buchen()
        self.assertContains(r, "auf Firmenebene gebucht")
        self.assertContains(r, "Markenwerbung")
        self.assertContains(r, "anna")
        self.assertEqual(FirmenebenenBuchung.objects.count(), 1)
        abschluss.abschliessen(self.periode, self.nutzer)
        self.assertFalse(abschluss.ist_offen(self.periode))

    def test_ohne_begruendung_meldung_und_keine_buchung(self):
        r = self.post_buchen(begruendung=" ")
        self.assertContains(r, "braucht eine Begründung")
        self.assertEqual(FirmenebenenBuchung.objects.count(), 0)

    def test_aufheben_ueber_die_oberflaeche(self):
        self.post_buchen()
        b = FirmenebenenBuchung.objects.get()
        r = self.client.post(
            reverse("ads:firmenebene_aufheben", args=[b.pk]), follow=True
        )
        self.assertContains(r, "aufgehoben")
        self.assertEqual(FirmenebenenBuchung.objects.count(), 0)

    def test_login_und_methoden(self):
        self.client.logout()
        for name, args in (
            ("ads:firmenebene", []),
            ("ads:firmenebene_buchen", []),
            ("ads:firmenebene_aufheben", [1]),
        ):
            self.assertEqual(
                self.client.get(reverse(name, args=args)).status_code, 302, name
            )
            self.assertEqual(
                self.client.post(reverse(name, args=args)).status_code, 302, name
            )
        self.client.force_login(self.nutzer)
        self.assertEqual(
            self.client.get(reverse("ads:firmenebene_buchen")).status_code, 405
        )
        self.assertEqual(
            self.client.get(reverse("ads:firmenebene_aufheben", args=[1])).status_code,
            405,
        )
        self.assertEqual(self.client.post(reverse("ads:firmenebene")).status_code, 405)

    def test_ohne_periode(self):
        AdsKostensatz.objects.all().delete()
        Import.objects.all().delete()
        Periode.objects.all().delete()
        r = self.client.get(reverse("ads:firmenebene"))
        self.assertContains(r, "Noch keine Periode")
        r = self.client.post(
            reverse("ads:firmenebene_buchen"), {"begruendung": "x"}, follow=True
        )
        self.assertContains(r, "noch keine Periode")

    def test_abgeschlossene_periode_zeigt_hinweis_ohne_formular(self):
        self.post_buchen()
        abschluss.abschliessen(self.periode, self.nutzer)
        r = self.client.get(reverse("ads:firmenebene"), {"periode": "2026-11"})
        self.assertContains(r, "ist abgeschlossen")
        self.assertNotContains(r, "Aufheben")

    def test_nutzlasten_werden_escaped(self):
        for text in NUTZLASTEN:
            self.satz(kampagne=text, kosten="1.00")
        r = self.client.get(reverse("ads:firmenebene"), {"periode": "2026-11"})
        pruefe_escaped(r.content.decode())
        r = self.post_buchen(kampagne=NUTZLASTEN[0], begruendung=NUTZLASTEN[1])
        pruefe_escaped(r.content.decode())

    def test_csrf_wird_erzwungen(self):
        from django.test import Client

        c = Client(enforce_csrf_checks=True)
        c.force_login(self.nutzer)
        r = c.post(
            reverse("ads:firmenebene_buchen"),
            {
                "periode": "2026-11",
                "plattform": "Meta Ads",
                "konto": "999",
                "kampagne": "Reichweite",
                "begruendung": "x",
            },
        )
        self.assertEqual(r.status_code, 403)
        self.assertEqual(FirmenebenenBuchung.objects.count(), 0)
