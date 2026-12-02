import io
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.db.models import Sum
from django.test import override_settings
from django.urls import reverse

from . import services
from .models import Aenderung, Datenzeile, Import, Kanal
from .test_import import CSV, ImportTestBasis

ZWEI = (
    "Bestellnummer;Bestelldatum;Artikelnummer;Nettoumsatz\nB-9;05.03.2026;A-100;10,00\n"
)


def periodensumme(periode):
    return Datenzeile.objects.filter(import_lauf__periode=periode).aggregate(
        s=Sum("betrag")
    )["s"] or Decimal(0)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class Ruecknahme(ImportTestBasis):
    def setUp(self):
        self.erster = self.starte()
        services.uebernehme(self.erster)
        self.zweiter = self.starte(ZWEI)
        services.uebernehme(self.zweiter, modus=services.HINZUFUEGEN)

    def test_entfernt_genau_die_datensaetze_dieses_imports(self):
        self.assertEqual(periodensumme(self.periode), Decimal("1344.46"))
        anzahl = services.nimm_zurueck(self.zweiter, nutzer=self.nutzer)
        self.assertEqual(anzahl, 1)
        self.assertEqual(Datenzeile.objects.filter(import_lauf=self.zweiter).count(), 0)
        self.assertEqual(Datenzeile.objects.filter(import_lauf=self.erster).count(), 2)
        # Periode ist ohne diese Zeilen neu gerechnet
        self.assertEqual(periodensumme(self.periode), Decimal("1334.46"))
        self.zweiter.refresh_from_db()
        self.assertEqual(self.zweiter.status, Import.Status.ZURUECKGENOMMEN)
        self.assertIsNotNone(self.zweiter.zurueckgenommen_am)
        self.erster.refresh_from_db()
        self.assertEqual(self.erster.status, Import.Status.UEBERNOMMEN)

    def test_nur_bei_offener_periode(self):
        with (
            mock.patch.object(services, "_ist_offen", return_value=False),
            self.assertRaises(services.ImportFehler) as ctx,
        ):
            services.nimm_zurueck(self.zweiter, nutzer=self.nutzer)
        self.assertIn("abgeschlossen", str(ctx.exception))
        self.assertEqual(periodensumme(self.periode), Decimal("1344.46"))
        self.zweiter.refresh_from_db()
        self.assertEqual(self.zweiter.status, Import.Status.UEBERNOMMEN)
        self.assertFalse(Aenderung.objects.filter(modell="imports.import").exists())

    def test_abgeschlossene_periode_nimmt_keine_importe_an(self):
        with (
            mock.patch.object(services, "_ist_offen", return_value=False),
            self.assertRaises(services.ImportFehler),
        ):
            self.starte(ZWEI + "\n")
        neu = self.starte(CSV.replace("B-1", "B-7").replace("B-2", "B-8"))
        with (
            mock.patch.object(services, "_ist_offen", return_value=False),
            self.assertRaises(services.ImportFehler),
        ):
            services.uebernehme(neu, modus=services.HINZUFUEGEN)

    def test_ruecknahme_wird_protokolliert(self):
        services.nimm_zurueck(self.zweiter, nutzer=self.nutzer, grund="falsche Datei")
        eintrag = Aenderung.objects.get(modell="imports.import")
        self.assertEqual(eintrag.nutzer, self.nutzer)
        self.assertEqual(eintrag.nutzer_name, "u")
        self.assertEqual(eintrag.objekt_id, str(self.zweiter.pk))
        self.assertEqual(eintrag.alt, "uebernommen")
        self.assertIn("zurueckgenommen", eintrag.neu)
        self.assertIn("1 Datensätze entfernt", eintrag.neu)
        self.assertIn("falsche Datei", eintrag.neu)
        self.assertIsNotNone(eintrag.zeitpunkt)

    def test_nur_uebernommene_importe(self):
        vorschau = self.starte(ZWEI + "\n")
        with self.assertRaises(services.ImportFehler):
            services.nimm_zurueck(vorschau)
        services.nimm_zurueck(self.zweiter)
        with self.assertRaises(services.ImportFehler):
            services.nimm_zurueck(self.zweiter)

    def test_atomar_bei_fehler_im_protokoll(self):
        with (
            mock.patch.object(
                Aenderung.objects, "create", side_effect=RuntimeError("weg")
            ),
            self.assertRaises(RuntimeError),
        ):
            services.nimm_zurueck(self.zweiter, nutzer=self.nutzer)
        self.assertEqual(periodensumme(self.periode), Decimal("1344.46"))
        self.zweiter.refresh_from_db()
        self.assertEqual(self.zweiter.status, Import.Status.UEBERNOMMEN)

    def test_andere_periode_und_kanal_bleiben_unberuehrt(self):
        anderer = Kanal.objects.create(name="TB.One")
        imp = services.starte_import(
            io.BytesIO(ZWEI.replace("10,00", "20,00").encode()),
            "tb.csv",
            self.periode,
            anderer,
            self.nutzer,
            standard_basis="netto",
        )
        services.uebernehme(imp)
        services.nimm_zurueck(imp)
        self.assertEqual(periodensumme(self.periode), Decimal("1344.46"))
        self.assertEqual(Datenzeile.objects.filter(import_lauf=imp).count(), 0)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class RuecknahmeOberflaeche(ImportTestBasis):
    def setUp(self):
        self.client.force_login(self.nutzer)
        self.imp = self.starte()
        services.uebernehme(self.imp)

    def test_per_post_mit_grund(self):
        url = reverse("imports:zuruecknehmen", args=[self.imp.pk])
        r = self.client.post(url, {"grund": "Test"}, follow=True)
        self.assertContains(r, "Import zurückgenommen: 2 Datensätze entfernt")
        self.assertEqual(Datenzeile.objects.count(), 0)
        self.assertIn("Grund: Test", Aenderung.objects.get(modell="imports.import").neu)

    def test_nur_post(self):
        url = reverse("imports:zuruecknehmen", args=[self.imp.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(Datenzeile.objects.count(), 2)

    def test_login_pflicht(self):
        self.client.logout()
        url = reverse("imports:zuruecknehmen", args=[self.imp.pk])
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(Datenzeile.objects.count(), 2)

    def test_fehlermeldung_bei_abgeschlossener_periode(self):
        url = reverse("imports:zuruecknehmen", args=[self.imp.pk])
        with mock.patch.object(services, "_ist_offen", return_value=False):
            r = self.client.post(url, follow=True)
        self.assertContains(r, "abgeschlossen")
        self.assertEqual(Datenzeile.objects.count(), 2)

    def test_knopf_nur_bei_uebernommenem_import(self):
        r = self.client.get(reverse("imports:vorschau", args=[self.imp.pk]))
        self.assertContains(r, "Import zurücknehmen")
        vorschau = self.starte(ZWEI + "\n")
        r = self.client.get(reverse("imports:vorschau", args=[vorschau.pk]))
        self.assertNotContains(r, "Import zurücknehmen")
