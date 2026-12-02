"""Anbindung an den Monatsabschluss (T-069, apps/imports/abschluss.py)."""

import tempfile
from pathlib import Path
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from . import abschluss, services
from .models import Datenzeile, Import, Importzeile
from .test_import import ImportTestBasis

ZWEI = (
    "Bestellnummer;Bestelldatum;Artikelnummer;Nettoumsatz\nB-9;05.03.2026;A-100;10,00\n"
)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class AbschlussAnbindung(ImportTestBasis):
    def setUp(self):
        self.erster = self.starte()
        services.uebernehme(self.erster)

    def test_abgeschlossene_periode_nimmt_keinen_import_an(self):
        abschluss.abschliessen(self.periode, self.nutzer)
        with self.assertRaises(services.ImportFehler) as ctx:
            self.starte(ZWEI)
        self.assertIn("abgeschlossen", str(ctx.exception))
        self.assertEqual(Import.objects.count(), 1)

    def test_abgeschlossene_periode_erlaubt_keine_ruecknahme(self):
        abschluss.abschliessen(self.periode, self.nutzer)
        with self.assertRaises(services.ImportFehler):
            services.nimm_zurueck(self.erster, nutzer=self.nutzer)
        self.assertEqual(Datenzeile.objects.count(), 2)

    def test_wiederoeffnen_erlaubt_wieder(self):
        abschluss.abschliessen(self.periode, self.nutzer)
        abschluss.wiederoeffnen(self.periode, self.nutzer, "Korrektur")
        services.nimm_zurueck(self.erster, nutzer=self.nutzer)
        self.assertEqual(Datenzeile.objects.count(), 0)

    def test_signalsperre_wird_zu_importfehler_und_rollt_zurueck(self):
        """Selbst wenn die eigene Prüfung umgangen wird, sperren die Signale; kein Absturz."""
        abschluss.abschliessen(self.periode, self.nutzer)
        with (
            mock.patch.object(services, "_pruefe_offen"),
            self.assertRaises(services.ImportFehler) as ctx,
        ):
            services.nimm_zurueck(self.erster, nutzer=self.nutzer)
        self.assertIn("abgeschlossen", str(ctx.exception))
        self.assertEqual(Datenzeile.objects.count(), 2)
        self.erster.refresh_from_db()
        self.assertEqual(self.erster.status, Import.Status.UEBERNOMMEN)

    def test_upload_in_abgeschlossene_periode_zeigt_meldung_statt_fehler500(self):
        abschluss.abschliessen(self.periode, self.nutzer)
        self.client.force_login(self.nutzer)
        r = self.client.post(
            reverse("imports:hochladen"),
            {
                "datei": SimpleUploadedFile("neu.csv", ZWEI.encode()),
                "jahr": 2026,
                "monat": 3,
                "kanal": self.kanal.pk,
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "abgeschlossen")
        self.assertEqual(Import.objects.count(), 1)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class VorschauVerwerfen(ImportTestBasis):
    def test_verwerfen_raeumt_alles_weg(self):
        imp = self.starte()
        pfad = Path(imp.datei_pfad)
        self.assertTrue(pfad.exists())
        services.verwirf_vorschau(imp)
        self.assertFalse(Import.objects.filter(pk=imp.pk).exists())
        self.assertEqual(Importzeile.objects.count(), 0)
        self.assertFalse(pfad.exists())
        self.assertEqual(Datenzeile.objects.count(), 0)

    def test_nur_vorschau_wird_verworfen(self):
        imp = self.starte()
        services.uebernehme(imp)
        with self.assertRaises(services.ImportFehler):
            services.verwirf_vorschau(imp)
        self.assertEqual(Datenzeile.objects.count(), 2)

    def test_fehlende_datei_ist_kein_problem(self):
        imp = self.starte()
        Path(imp.datei_pfad).unlink()
        services.verwirf_vorschau(imp)
        self.assertFalse(Import.objects.filter(pk=imp.pk).exists())

    def test_offene_vorschau_blockiert_abschluss_verwerfen_gibt_frei(self):
        imp = self.starte()
        with self.assertRaises(abschluss.AbschlussFehler):
            abschluss.abschliessen(self.periode, self.nutzer)
        services.verwirf_vorschau(imp)
        abschluss.abschliessen(self.periode, self.nutzer)
        self.assertFalse(abschluss.ist_offen(self.periode))

    def test_ueber_die_oberflaeche(self):
        imp = self.starte()
        self.client.force_login(self.nutzer)
        url = reverse("imports:verwerfen", args=[imp.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        r = self.client.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertContains(r, "Vorschau verwerfen")
        r = self.client.post(url, follow=True)
        self.assertContains(r, "Vorschau verworfen")
        self.assertFalse(Import.objects.filter(pk=imp.pk).exists())

    def test_knopf_nicht_bei_uebernommenem_import(self):
        imp = self.starte()
        services.uebernehme(imp)
        self.client.force_login(self.nutzer)
        r = self.client.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertNotContains(r, "Vorschau verwerfen")

    def test_login_pflicht(self):
        imp = self.starte()
        r = self.client.post(reverse("imports:verwerfen", args=[imp.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Import.objects.filter(pk=imp.pk).exists())
