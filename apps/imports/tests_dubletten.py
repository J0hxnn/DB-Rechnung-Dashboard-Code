import io
import tempfile
from decimal import Decimal
from pathlib import Path

from django.db.models import Sum
from django.test import override_settings
from django.urls import reverse

from . import services
from .models import Datenzeile, Import
from .tests_import import CSV, ImportTestBasis


def summe():
    return Datenzeile.objects.aggregate(s=Sum("betrag"))["s"] or Decimal(0)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class Dubletten(ImportTestBasis):
    def test_dieselbe_datei_zweimal_wird_nicht_doppelt_gezaehlt(self):
        erster = self.starte()
        services.uebernehme(erster)
        zweiter = self.starte()
        self.assertEqual(zweiter.datei_hash, erster.datei_hash)
        self.assertEqual(services.konflikte(zweiter)["doppelte_datei"], erster)
        with self.assertRaises(services.ImportFehler) as ctx:
            services.uebernehme(zweiter, modus=services.ERSETZEN)
        self.assertIn("bereits übernommen", str(ctx.exception))
        self.assertEqual(summe(), Decimal("1334.46"))
        self.assertEqual(Datenzeile.objects.count(), 2)

    def test_hinweis_in_der_vorschau_und_knopf_gesperrt(self):
        services.uebernehme(self.starte())
        zweiter = self.starte()
        self.client.force_login(self.nutzer)
        r = self.client.get(reverse("imports:vorschau", args=[zweiter.pk]))
        self.assertContains(r, "bereits übernommen")
        self.assertFalse(r.context["kann_uebernehmen"])

    def test_gleiche_datei_nach_ruecknahme_ist_wieder_erlaubt(self):
        erster = self.starte()
        services.uebernehme(erster)
        erster.refresh_from_db()
        services.nimm_zurueck(erster)
        self.assertEqual(summe(), Decimal(0))
        zweiter = self.starte()
        self.assertIsNone(services.konflikte(zweiter)["doppelte_datei"])
        self.assertEqual(services.uebernehme(zweiter), 2)

    def test_andere_datei_gleiche_periode_verlangt_entscheidung(self):
        erster = self.starte()
        services.uebernehme(erster)
        zweiter = self.starte(CSV + "\n")  # anderer Hash, gleiche Daten
        self.assertNotEqual(zweiter.datei_hash, erster.datei_hash)
        with self.assertRaises(services.ImportFehler) as ctx:
            services.uebernehme(zweiter)
        self.assertIn("ersetzen", str(ctx.exception))
        self.assertEqual(summe(), Decimal("1334.46"))

    def test_erneuter_import_ersetzt_statt_zu_addieren(self):
        erster = self.starte()
        services.uebernehme(erster)
        zweiter = self.starte(CSV + "\n")
        services.uebernehme(zweiter, modus=services.ERSETZEN)
        self.assertEqual(summe(), Decimal("1334.46"))  # Summe unverändert
        self.assertEqual(Datenzeile.objects.count(), 2)
        erster.refresh_from_db()
        self.assertEqual(erster.status, Import.Status.ZURUECKGENOMMEN)
        self.assertEqual(Datenzeile.objects.first().import_lauf, zweiter)

    def test_hinzufuegen_lehnt_vorhandenen_schluessel_ab(self):
        services.uebernehme(self.starte())
        zweiter = self.starte(CSV + "\n")
        with self.assertRaises(services.ImportFehler) as ctx:
            services.uebernehme(zweiter, modus=services.HINZUFUEGEN)
        self.assertIn("gleicher fachlicher Schlüssel", str(ctx.exception))
        self.assertEqual(Datenzeile.objects.count(), 2)
        self.assertEqual(summe(), Decimal("1334.46"))

    def test_hinzufuegen_neuer_saetze_ist_moeglich(self):
        services.uebernehme(self.starte())
        neu = self.starte(
            "Bestellnummer;Bestelldatum;Artikelnummer;Nettoumsatz\nB-9;05.03.2026;A-100;10,00\n"
        )
        services.uebernehme(neu, modus=services.HINZUFUEGEN)
        self.assertEqual(summe(), Decimal("1344.46"))

    def test_position_gehoert_zum_schluessel(self):
        kopf = "Bestellnummer;Position;Datum;Artikel;Betrag\n"
        services.uebernehme(self.starte(kopf + "B-1;1;01.03.2026;A-100;5,00\n"))
        zweite = self.starte(kopf + "B-1;2;01.03.2026;A-100;5,00\n")
        services.uebernehme(zweite, modus=services.HINZUFUEGEN)
        self.assertEqual(Datenzeile.objects.count(), 2)
        self.assertEqual({z.position for z in Datenzeile.objects.all()}, {"1", "2"})

    def test_anderer_kanal_oder_periode_ist_kein_konflikt(self):
        from .models import Kanal

        services.uebernehme(self.starte())
        anderer = Kanal.objects.create(name="TB.One")
        imp = services.starte_import(
            io.BytesIO((CSV + "\n").encode()),
            "x.csv",
            self.periode,
            anderer,
            self.nutzer,
            standard_basis="netto",
        )
        self.assertEqual(services.konflikte(imp)["bisherige"], [])
        self.assertEqual(services.uebernehme(imp), 2)

    def test_ersetzen_ist_atomar(self):
        from unittest import mock

        erster = self.starte()
        services.uebernehme(erster)
        zweiter = self.starte(CSV + "\n")
        with (
            mock.patch.object(
                Datenzeile.objects, "bulk_create", side_effect=RuntimeError("weg")
            ),
            self.assertRaises(RuntimeError),
        ):
            services.uebernehme(zweiter, modus=services.ERSETZEN)
        erster.refresh_from_db()
        self.assertEqual(erster.status, Import.Status.UEBERNOMMEN)
        self.assertEqual(summe(), Decimal("1334.46"))

    def test_modus_ueber_die_oberflaeche(self):
        services.uebernehme(self.starte())
        zweiter = self.starte(CSV + "\n")
        self.client.force_login(self.nutzer)
        url = reverse("imports:uebernehmen", args=[zweiter.pk])
        r = self.client.post(url, follow=True)
        self.assertContains(r, "ersetzen")
        self.assertEqual(summe(), Decimal("1334.46"))
        r = self.client.post(url, {"modus": "ersetzen"}, follow=True)
        self.assertContains(r, "Zeilen übernommen")
        self.assertEqual(summe(), Decimal("1334.46"))

    def test_fachlicher_schluessel_ist_definiert(self):
        self.assertEqual(
            services.SCHLUESSEL_FELDER,
            ("kanal", "bestellnummer", "position", "artikel", "kostenart"),
        )
