import io
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.imports import abschluss, services
from apps.imports.models import Import, Kanal, Periode

from .importieren import periode_fuer, starte_ads_import
from .models import AdsKostensatz, FirmenebenenBuchung
from .periodisierung import (
    abgeschlossene_monate,
    kosten_der_periode,
    monat_von,
    summe_kosten,
)

KOPF = "Datum;Plattform;Kampagne;Kosten\n"
UEBER_MONATSGRENZE = (
    KOPF
    + "30.10.2026;G;K;1,00\n"
    + "31.10.2026;G;K;2,00\n"
    + "01.11.2026;G;K;4,00\n"
    + "30.11.2026;G;K;8,00\n"
    + "01.12.2026;G;K;16,00\n"
)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class Basis(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.nutzer = get_user_model().objects.create_user("u", password="x")
        cls.kanal = Kanal.objects.create(name="Avocado Store")

    def starte(self, text=UEBER_MONATSGRENZE, name="ads.csv"):
        return starte_ads_import(
            io.BytesIO(text.encode()), name, self.kanal, self.nutzer, "netto"
        )

    def uebernimm(self, text=UEBER_MONATSGRENZE, name="ads.csv"):
        imp = self.starte(text, name)
        services.uebernehme(imp)
        imp.refresh_from_db()
        return imp

    def monat(self, jahr, monat):
        return periode_fuer(date(jahr, monat, 1))


class Periodisierung(Basis):
    def test_kosten_zaehlen_im_monat_des_kostendatums(self):
        self.uebernimm()
        self.assertEqual(summe_kosten(self.monat(2026, 10)), Decimal("3.00"))
        self.assertEqual(summe_kosten(self.monat(2026, 11)), Decimal("12.00"))
        self.assertEqual(summe_kosten(self.monat(2026, 12)), Decimal("16.00"))

    def test_summe_der_monate_ist_summe_der_datei(self):
        imp = self.uebernimm()
        monate = sum(summe_kosten(self.monat(2026, m)) for m in (10, 11, 12))
        self.assertEqual(monate, Decimal(imp.kontrollsummen["summe_kosten"]))
        self.assertEqual(monate, Decimal("31.00"))

    def test_import_periode_ist_nur_der_anker(self):
        imp = self.uebernimm()
        self.assertEqual(
            (imp.periode.jahr, imp.periode.monat), (2026, 12)
        )  # letzter Tag
        self.assertEqual(kosten_der_periode(self.monat(2026, 10)).count(), 2)

    def test_monatsgrenzen_und_schaltjahr(self):
        self.uebernimm(
            KOPF
            + "29.02.2028;G;K;1,00\n"
            + "01.03.2028;G;K;2,00\n"
            + "31.01.2028;G;K;4,00\n"
        )
        self.assertEqual(summe_kosten(self.monat(2028, 1)), Decimal("4.00"))
        self.assertEqual(summe_kosten(self.monat(2028, 2)), Decimal("1.00"))
        self.assertEqual(summe_kosten(self.monat(2028, 3)), Decimal("2.00"))

    def test_zurueckgenommene_und_vorschau_zaehlen_nicht(self):
        imp = self.uebernimm()
        self.starte(UEBER_MONATSGRENZE.replace("30.10.2026", "29.10.2026"), "zwei.csv")
        self.assertEqual(summe_kosten(self.monat(2026, 10)), Decimal("3.00"))
        services.nimm_zurueck(imp, nutzer=self.nutzer)
        self.assertEqual(summe_kosten(self.monat(2026, 10)), Decimal(0))

    def test_monat_von(self):
        self.assertEqual(monat_von(date(2026, 10, 31)), (2026, 10))

    def test_zwei_importe_verschiedener_monate_summieren_je_monat(self):
        self.uebernimm(KOPF + "05.10.2026;G;K;1,00\n")
        self.uebernimm(KOPF + "06.10.2026;G;K;2,00\n", "zwei.csv")
        self.assertEqual(summe_kosten(self.monat(2026, 10)), Decimal("3.00"))


class AbgeschlosseneMonate(Basis):
    def schliesse(self, jahr, monat):
        p = self.monat(jahr, monat)
        # Ads ohne Zuordnung verhindern den Abschluss (T-115); hier bewusst auf Firmenebene gebucht,
        # wie es ein Nutzer vor dem Abschluss täte.
        for plattform, konto, kampagne in (
            AdsKostensatz.objects.filter(datum__gte=p.beginn, datum__lte=p.ende)
            .values_list("plattform", "konto", "kampagne")
            .distinct()
        ):
            FirmenebenenBuchung.objects.get_or_create(
                periode=p,
                plattform=plattform,
                konto=konto,
                kampagne=kampagne,
                defaults={"begruendung": "Test"},
            )
        abschluss.abschliessen(p, self.nutzer)
        return p

    def schliesse_mit_firmenebene(self, jahr, monat):
        """Schließt einen Monat, in dem schon Ads liegen: Nicht zugeordnete Ads blockieren den
        Abschluss (T-115), deshalb werden sie bewusst auf Firmenebene gebucht."""
        p = self.monat(jahr, monat)
        kampagnen = set(
            kosten_der_periode(p).values_list("plattform", "konto", "kampagne")
        )
        for plattform, konto, kampagne in sorted(kampagnen):
            FirmenebenenBuchung.objects.create(
                periode=p,
                plattform=plattform,
                konto=konto,
                kampagne=kampagne,
                begruendung="Test: bewusst auf Firmenebene",
            )
        abschluss.abschliessen(p, self.nutzer)
        return p

    def test_nachimport_in_abgeschlossenen_monat_wird_abgelehnt_mit_hinweis(self):
        self.schliesse(2026, 10)
        with self.assertRaises(services.ImportFehler) as ctx:
            self.starte(KOPF + "15.10.2026;G;K;1,00\n")
        text = str(ctx.exception)
        self.assertIn("2026-10", text)
        self.assertIn("wieder geöffnet", text)
        self.assertEqual(Import.objects.count(), 0)
        self.assertEqual(AdsKostensatz.objects.count(), 0)

    def test_gemischte_datei_wird_komplett_abgelehnt(self):
        self.schliesse(2026, 10)
        with self.assertRaises(services.ImportFehler):
            self.starte()
        self.assertEqual(Import.objects.count(), 0)

    def test_hochgeladene_datei_wird_bei_ablehnung_entfernt(self):
        from django.conf import settings

        self.schliesse(2026, 10)
        verzeichnis = Path(settings.IMPORT_UPLOAD_DIR)
        vorher = set(verzeichnis.glob("*.csv")) if verzeichnis.exists() else set()
        with self.assertRaises(services.ImportFehler):
            self.starte(KOPF + "15.10.2026;G;K;1,00\n")
        nachher = set(verzeichnis.glob("*.csv")) if verzeichnis.exists() else set()
        self.assertEqual(nachher, vorher)

    def test_offene_monate_gehen_weiter_obwohl_ein_anderer_geschlossen_ist(self):
        self.schliesse(2026, 10)
        imp = self.uebernimm(KOPF + "05.11.2026;G;K;1,00\n")
        self.assertEqual(imp.status, Import.Status.UEBERNOMMEN)

    def test_nach_wiederoeffnen_ist_der_nachimport_moeglich(self):
        p = self.schliesse(2026, 10)
        abschluss.wiederoeffnen(p, self.nutzer, "Nachlieferung der Plattform")
        imp = self.uebernimm(KOPF + "15.10.2026;G;K;1,00\n")
        self.assertEqual(imp.status, Import.Status.UEBERNOMMEN)
        self.assertEqual(summe_kosten(p), Decimal("1.00"))

    def test_abschluss_nach_vorschau_sperrt_die_uebernahme(self):
        imp = self.starte(UEBER_MONATSGRENZE)  # Anker Dezember, Oktober noch offen
        self.schliesse(2026, 10)
        konflikte = services.konflikte(imp)
        self.assertEqual(
            [str(p) for p in konflikte["abgeschlossene_monate"]], ["2026-10"]
        )
        with self.assertRaises(services.ImportFehler) as ctx:
            services.uebernehme(imp)
        self.assertIn("2026-10", str(ctx.exception))
        self.assertEqual(AdsKostensatz.objects.count(), 0)

    def test_vorschau_zeigt_hinweis_und_sperrt_den_knopf(self):
        imp = self.starte(UEBER_MONATSGRENZE)
        self.schliesse(2026, 10)
        self.client.force_login(self.nutzer)
        r = self.client.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertContains(r, "abgeschlossene Monate")
        self.assertContains(r, "2026-10")
        self.assertFalse(r.context["kann_uebernehmen"])
        self.assertContains(r, f'href="{reverse("perioden")}"')

    def test_vorschau_ohne_abgeschlossene_monate_hat_keinen_hinweis(self):
        imp = self.starte()
        self.client.force_login(self.nutzer)
        r = self.client.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertNotContains(r, "abgeschlossene Monate")
        self.assertTrue(r.context["kann_uebernehmen"])

    def test_ruecknahme_blockiert_wenn_ein_monat_der_kostendaten_geschlossen_ist(self):
        imp = self.uebernimm()  # Oktober bis Dezember, Anker Dezember
        self.schliesse_mit_firmenebene(2026, 10)
        with self.assertRaises(services.ImportFehler) as ctx:
            services.nimm_zurueck(imp, nutzer=self.nutzer)
        self.assertIn("2026-10", str(ctx.exception))
        self.assertEqual(AdsKostensatz.objects.count(), 5)
        imp.refresh_from_db()
        self.assertEqual(imp.status, Import.Status.UEBERNOMMEN)

    def test_ersetzen_blockiert_wenn_alter_import_geschlossenen_monat_hat(self):
        self.uebernimm()
        self.schliesse_mit_firmenebene(2026, 10)
        neu = self.starte(KOPF + "01.11.2026;G;K;4,00\n", "neu.csv")
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(neu, modus=services.ERSETZEN)
        self.assertEqual(AdsKostensatz.objects.count(), 5)

    def test_abgeschlossene_monate_hilfsfunktion(self):
        self.schliesse(2026, 10)
        self.monat(2026, 11)  # offen, nie abgeschlossen
        liste = abgeschlossene_monate(
            [date(2026, 10, 3), date(2026, 11, 3), date(2027, 1, 1)]
        )
        self.assertEqual([str(p) for p in liste], ["2026-10"])
        self.assertEqual(abgeschlossene_monate([]), [])
        self.assertFalse(Periode.objects.filter(jahr=2027, monat=1).exists())

    def test_upload_ueber_die_oberflaeche_zeigt_hinweis_statt_fehler(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        self.schliesse(2026, 10)
        self.client.force_login(self.nutzer)
        r = self.client.post(
            reverse("ads:hochladen"),
            {
                "datei": SimpleUploadedFile(
                    "a.csv", (KOPF + "15.10.2026;G;K;1,00\n").encode()
                ),
                "kanal": self.kanal.pk,
                "kosten_basis": "netto",
                "monat": "2026-10",
                "vorlage": "generisch",
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "wieder geöffnet")
        self.assertContains(
            r, f'href="{reverse("perioden")}"'
        )  # Link zum Monatsabschluss
        self.assertEqual(Import.objects.count(), 0)
