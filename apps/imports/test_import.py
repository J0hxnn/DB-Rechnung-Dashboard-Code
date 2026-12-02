import io
import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from . import services
from .models import Artikel, Datenzeile, Import, Importzeile, Kanal, Periode

BERLIN = ZoneInfo("Europe/Berlin")
CSV = (
    "Bestellnummer;Bestelldatum;Artikelnummer;Nettoumsatz;Anzahl\n"
    "B-1;01.03.2026;A-100;1.234,56;2\n"
    "B-2;02.03.2026;A-200;99,90;1\n"
)
CSV_FEHLER = CSV + "B-3;03.03.2026;A-100;zwölf;1\n"


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class ImportTestBasis(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.nutzer = get_user_model().objects.create_user("u", password="x")
        cls.kanal = Kanal.objects.create(name="Avocado Store")
        cls.periode = Periode.objects.create(
            jahr=2026, monat=3, beginn="2026-03-01", ende="2026-03-31"
        )
        Artikel.objects.create(artikelnummer="A-100", bezeichnung="Eins")
        Artikel.objects.create(artikelnummer="A-200", bezeichnung="Zwei")

    def starte(self, text=CSV, name="export.csv", **kwargs):
        kwargs.setdefault("standard_basis", "netto")
        return services.starte_import(
            io.BytesIO(text.encode()),
            name,
            self.periode,
            self.kanal,
            self.nutzer,
            **kwargs,
        )


class StufeEins(ImportTestBasis):
    def test_hochladen_aendert_keine_produktivdaten(self):
        vorher = Datenzeile.objects.count()
        imp = self.starte()
        self.assertEqual(Datenzeile.objects.count(), vorher)
        self.assertEqual(imp.status, Import.Status.VORSCHAU)
        self.assertEqual(imp.vorschau_zeilen.count(), 2)

    def test_vorschau_zaehlt_und_summiert_exakt(self):
        imp = self.starte()
        self.assertEqual(
            (imp.zeilen_ok, imp.zeilen_warnung, imp.zeilen_fehler), (2, 0, 0)
        )
        self.assertEqual(
            Decimal(imp.kontrollsummen["summe_betrag"]), Decimal("1334.46")
        )
        self.assertEqual(len(imp.datei_hash), 64)
        self.assertEqual(imp.nutzer, self.nutzer)

    def test_betraege_stehen_als_string(self):
        z = self.starte().vorschau_zeilen.first()
        self.assertEqual(z.rohwerte["werte"]["betrag"], "1234.56")

    def test_fehlerzeilen_in_der_vorschau_mit_status(self):
        imp = self.starte(CSV_FEHLER)
        self.assertEqual(imp.zeilen_fehler, 1)
        z = imp.vorschau_zeilen.get(zeile_nr=4)
        self.assertEqual(z.status, Importzeile.Status.FEHLER)
        self.assertIn("zwölf", z.meldungen[0]["text"])

    def test_fehlende_pflichtspalte_ist_sichtbarer_fehler(self):
        imp = self.starte("Bestellnummer;Anzahl\nB-1;2\n")
        self.assertGreaterEqual(imp.zeilen_fehler, 1)
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(imp)

    def test_unbekannter_kanal_in_der_datei(self):
        imp = self.starte(
            "Datum;Betrag;Kanal;Artikel\n01.03.2026;1;Neuer Kanal;A-100\n"
        )
        self.assertEqual(imp.zeilen_fehler, 1)
        services.lege_stammdaten_an(imp)
        imp.refresh_from_db()
        self.assertEqual(imp.zeilen_fehler, 0)
        self.assertTrue(Kanal.objects.filter(name="Neuer Kanal").exists())


class StufeZwei(ImportTestBasis):
    def test_uebernehmen_schreibt_exakt(self):
        imp = self.starte()
        self.assertEqual(services.uebernehme(imp), 2)
        imp.refresh_from_db()
        self.assertEqual(imp.status, Import.Status.UEBERNOMMEN)
        z = Datenzeile.objects.get(zeile_nr=2)
        self.assertEqual(z.betrag, Decimal("1234.56"))
        self.assertEqual(z.menge, Decimal(2))
        self.assertEqual(z.basis, "netto")
        self.assertEqual(z.artikel.artikelnummer, "A-100")
        self.assertEqual(z.kanal, self.kanal)
        self.assertEqual(z.belegzeit, datetime(2026, 3, 1, 0, 0, tzinfo=BERLIN))

    def test_fehler_sperren_die_uebernahme(self):
        imp = self.starte(CSV_FEHLER)
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(imp)
        self.assertEqual(Datenzeile.objects.count(), 0)

    def test_bei_technischem_fehler_wird_nichts_uebernommen(self):
        imp = self.starte()
        echt = Datenzeile.objects.bulk_create

        def schreibt_dann_bricht_ab(objs, *a, **k):
            echt(objs[:1])
            raise RuntimeError("Datenbank weg")

        with (
            mock.patch.object(
                Datenzeile.objects, "bulk_create", side_effect=schreibt_dann_bricht_ab
            ),
            self.assertRaises(RuntimeError),
        ):
            services.uebernehme(imp)
        self.assertEqual(Datenzeile.objects.count(), 0)
        imp.refresh_from_db()
        self.assertEqual(imp.status, Import.Status.VORSCHAU)

    def test_zweite_uebernahme_wird_abgelehnt(self):
        imp = self.starte()
        services.uebernehme(imp)
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(imp)
        self.assertEqual(Datenzeile.objects.count(), 2)

    def test_leerzeilen_werden_nicht_uebernommen(self):
        imp = self.starte(CSV + ";;;;\n")
        self.assertEqual(imp.zeilen_warnung, 1)
        self.assertEqual(services.uebernehme(imp), 2)

    def test_basis_aus_datei(self):
        imp = self.starte("Datum;Betrag;Basis\n01.03.2026;10;Brutto\n")
        services.uebernehme(imp)
        self.assertEqual(Datenzeile.objects.get().basis, "brutto")


class Oberflaeche(ImportTestBasis):
    def setUp(self):
        self.client.force_login(self.nutzer)

    def test_login_ist_pflicht(self):
        self.client.logout()
        r = self.client.get(reverse("imports:hochladen"))
        self.assertEqual(r.status_code, 302)

    def test_upload_fuehrt_zur_vorschau_ohne_produktivdaten(self):
        r = self.client.post(
            reverse("imports:hochladen"),
            {
                "datei": SimpleUploadedFile("export.csv", CSV.encode()),
                "jahr": 2026,
                "monat": 3,
                "kanal": self.kanal.pk,
            },
        )
        imp = Import.objects.get()
        self.assertRedirects(r, reverse("imports:vorschau", args=[imp.pk]))
        self.assertEqual(Datenzeile.objects.count(), 0)

    def test_upload_abgelehnte_datei(self):
        r = self.client.post(
            reverse("imports:hochladen"),
            {
                "datei": SimpleUploadedFile("a.exe", b"MZ"),
                "jahr": 2026,
                "monat": 3,
                "kanal": self.kanal.pk,
            },
        )
        self.assertContains(r, "Erlaubt sind nur")
        self.assertEqual(Import.objects.count(), 0)

    def test_vorschau_zeigt_alle_zeilen_filter_und_sortierung(self):
        imp = self.starte(CSV_FEHLER)
        url = reverse("imports:vorschau", args=[imp.pk])
        r = self.client.get(url)
        self.assertEqual(len(r.context["seite"]), 3)
        self.assertContains(r, "zwölf")
        r = self.client.get(url, {"status": "fehler"})
        self.assertEqual([z.zeile_nr for z in r.context["seite"]], [4])
        r = self.client.get(url, {"status": "ok", "sort": "betrag", "richtung": "ab"})
        self.assertEqual([z.zeile_nr for z in r.context["seite"]], [2, 3])
        r = self.client.get(url, {"sort": "status", "richtung": "ab"})
        self.assertEqual(r.context["seite"][0].zeile_nr, 4)

    def test_uebernehmen_gesperrt_bei_fehlern(self):
        imp = self.starte(CSV_FEHLER)
        r = self.client.post(reverse("imports:uebernehmen", args=[imp.pk]), follow=True)
        self.assertContains(r, "gesperrt")
        self.assertEqual(Datenzeile.objects.count(), 0)

    def test_uebernehmen_per_post(self):
        imp = self.starte()
        r = self.client.post(reverse("imports:uebernehmen", args=[imp.pk]), follow=True)
        self.assertContains(r, "2 Zeilen übernommen")
        self.assertEqual(Datenzeile.objects.count(), 2)

    def test_uebernehmen_nur_per_post(self):
        imp = self.starte()
        r = self.client.get(reverse("imports:uebernehmen", args=[imp.pk]))
        self.assertEqual(r.status_code, 405)

    def test_fehlerliste_download(self):
        imp = self.starte(CSV_FEHLER)
        r = self.client.get(reverse("imports:fehlerliste", args=[imp.pk]))
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(len(list(wb["Meldungen"].iter_rows())) - 1, 1)


class BasisUndZeit(ImportTestBasis):
    def test_ohne_basis_kein_stiller_standard(self):
        imp = self.starte(standard_basis=None)
        self.assertGreaterEqual(imp.zeilen_fehler, 1)
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(imp)
        self.assertEqual(Datenzeile.objects.count(), 0)

    def test_basis_aus_vorlage_der_quelle(self):
        from .spalten import Vorlage, schlage_zuordnung_vor

        kopf = CSV.splitlines()[0].split(";")
        vorlage = Vorlage.erstelle(
            "Avocado Store", kopf, schlage_zuordnung_vor(kopf), basis="brutto"
        )
        imp = self.starte(standard_basis=None, vorlagen=[vorlage])
        self.assertEqual(imp.zeilen_fehler, 0)
        services.uebernehme(imp)
        self.assertEqual({z.basis for z in Datenzeile.objects.all()}, {"brutto"})

    def test_datum_ohne_uhrzeit_ist_mitternacht_berlin(self):
        imp = self.starte("Datum;Betrag\n15.07.2026;1\n15.01.2026;1\n")
        services.uebernehme(imp)
        sommer = Datenzeile.objects.get(zeile_nr=2).belegzeit
        winter = Datenzeile.objects.get(zeile_nr=3).belegzeit
        self.assertEqual(sommer.utcoffset().total_seconds(), 0)  # gespeichert in UTC
        self.assertEqual(sommer, datetime(2026, 7, 15, 0, 0, tzinfo=BERLIN))
        self.assertEqual(winter, datetime(2026, 1, 15, 0, 0, tzinfo=BERLIN))
        self.assertEqual(sommer.astimezone(BERLIN).hour, 0)
        self.assertEqual(winter.astimezone(BERLIN).hour, 0)


class GespeicherteZuordnung(ImportTestBasis):
    def test_zuordnung_und_basis_werden_gespeichert(self):
        imp = self.starte()
        imp.refresh_from_db()
        self.assertEqual(imp.zuordnung["felder"]["betrag"], "Nettoumsatz")
        self.assertEqual(imp.zuordnung["basis"], "netto")

    def test_geaenderte_zuordnung_wirkt_beim_neu_pruefen(self):
        imp = self.starte(
            "A;B\n01.03.2026;5\n", zuordnung={"belegzeit": "A", "betrag": "B"}
        )
        self.assertEqual(imp.zeilen_fehler, 0)
        services.neu_pruefen(imp, zuordnung={"belegzeit": "B", "betrag": "A"})
        imp.refresh_from_db()
        self.assertGreaterEqual(imp.zeilen_fehler, 1)
        self.assertEqual(imp.zuordnung["felder"]["betrag"], "A")
        services.neu_pruefen(imp)  # gespeicherte Zuordnung bleibt
        imp.refresh_from_db()
        self.assertGreaterEqual(imp.zeilen_fehler, 1)


class Csrf(ImportTestBasis):
    """Zustandsändernde Views: POST nur mit CSRF-Token und eigenem Origin (T-036)."""

    def setUp(self):
        self.c = Client(enforce_csrf_checks=True)
        self.c.force_login(self.nutzer)
        # Token-Cookie über eine GET-Seite holen
        self.c.get(reverse("imports:hochladen"))
        self.token = self.c.cookies["csrftoken"].value

    def upload_daten(self, **extra):
        return {
            "datei": SimpleUploadedFile("export.csv", CSV.encode()),
            "jahr": 2026,
            "monat": 3,
            "kanal": self.kanal.pk,
            **extra,
        }

    def test_upload_ohne_token_403(self):
        r = self.c.post(reverse("imports:hochladen"), self.upload_daten())
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Import.objects.count(), 0)

    def test_upload_mit_token_ok(self):
        r = self.c.post(
            reverse("imports:hochladen"),
            self.upload_daten(csrfmiddlewaretoken=self.token),
        )
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Import.objects.count(), 1)

    def test_upload_fremder_origin_trotz_token_403(self):
        r = self.c.post(
            reverse("imports:hochladen"),
            self.upload_daten(csrfmiddlewaretoken=self.token),
            headers={"origin": "https://fremd.example"},
        )
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Import.objects.count(), 0)

    def test_uebernehmen_ohne_token_403(self):
        imp = self.starte()
        r = self.c.post(reverse("imports:uebernehmen", args=[imp.pk]))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Datenzeile.objects.count(), 0)

    def test_uebernehmen_fremder_origin_trotz_token_403(self):
        imp = self.starte()
        r = self.c.post(
            reverse("imports:uebernehmen", args=[imp.pk]),
            {"csrfmiddlewaretoken": self.token},
            headers={"origin": "https://fremd.example"},
        )
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Datenzeile.objects.count(), 0)

    def test_uebernehmen_mit_token_ok(self):
        imp = self.starte()
        r = self.c.post(
            reverse("imports:uebernehmen", args=[imp.pk]),
            {"csrfmiddlewaretoken": self.token},
        )
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Datenzeile.objects.count(), 2)

    def test_get_aendert_nichts(self):
        imp = self.starte()
        self.assertEqual(
            self.c.get(reverse("imports:uebernehmen", args=[imp.pk])).status_code, 405
        )
        self.c.get(reverse("imports:hochladen"))
        self.c.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertEqual(Datenzeile.objects.count(), 0)
        self.assertEqual(Import.objects.count(), 1)

    def test_andere_methoden_abgelehnt(self):
        imp = self.starte()
        for url in (
            reverse("imports:vorschau", args=[imp.pk]),
            reverse("imports:fehlerliste", args=[imp.pk]),
        ):
            self.assertEqual(
                self.c.post(url, {"csrfmiddlewaretoken": self.token}).status_code, 405
            )
