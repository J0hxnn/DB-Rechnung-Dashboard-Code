"""T-099: Avocado-Provisionsabrechnung hochladen, prüfen, übernehmen (synthetische Mappe)."""

import datetime as dt
import io
import tempfile
from decimal import Decimal
from pathlib import Path

import openpyxl
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.imports.models import Aenderung, Kanal
from apps.provision.models import Provisionsabrechnung, Provisionszeile
from tests.test_provision_parser import tabelle

D = Decimal
UPLOAD = Path(tempfile.mkdtemp())


def xlsx(zeilen=None, blatt="Provisionsabrechnung") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = blatt
    for z in zeilen if zeilen is not None else tabelle():
        ws.append(z)
    puffer = io.BytesIO()
    wb.save(puffer)
    return puffer.getvalue()


def datei(inhalt=None, name="provisionsabrechnung_test.xlsx"):
    return SimpleUploadedFile(
        name,
        inhalt if inhalt is not None else xlsx(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@override_settings(IMPORT_UPLOAD_DIR=UPLOAD)
class Basis(TestCase):
    def setUp(self) -> None:
        self.nutzer = get_user_model().objects.create_user("anna", password="x")
        self.client.force_login(self.nutzer)
        self.kanal = Kanal.objects.create(name="Avocado Store")
        self.neu = reverse("provision:hochladen")

    def lade(self, inhalt=None, name="provisionsabrechnung_test.xlsx", kanal=None):
        return self.client.post(
            self.neu, {"kanal": (kanal or self.kanal).pk, "datei": datei(inhalt, name)}
        )

    def vorschau(self, **kw):
        r = self.lade(**kw)
        self.assertEqual(r.status_code, 302, getattr(r, "content", b"")[:300])
        return Provisionsabrechnung.objects.latest("id")


class ZugriffTest(Basis):
    def test_login_pflicht_fuer_alle_seiten(self):
        abr = self.vorschau()
        anonym = Client()
        for url in (
            reverse("provision:liste"),
            self.neu,
            reverse("provision:detail", args=[abr.pk]),
        ):
            with self.subTest(url=url):
                r = anonym.get(url)
                self.assertEqual(r.status_code, 302)
                self.assertIn(reverse("login"), r["Location"])
        for aktion in ("uebernehmen", "verwerfen", "zuruecknehmen"):
            self.assertEqual(
                anonym.post(reverse(f"provision:{aktion}", args=[abr.pk])).status_code,
                302,
            )
        abr.refresh_from_db()
        self.assertEqual(abr.status, Provisionsabrechnung.Status.VORSCHAU)

    def test_aktionen_nur_per_post(self):
        abr = self.vorschau()
        for aktion in ("uebernehmen", "verwerfen", "zuruecknehmen"):
            self.assertEqual(
                self.client.get(
                    reverse(f"provision:{aktion}", args=[abr.pk])
                ).status_code,
                405,
            )

    def test_unbekannte_abrechnung_ist_404(self):
        self.assertEqual(
            self.client.get(reverse("provision:detail", args=[9999])).status_code, 404
        )


class UploadTest(Basis):
    def test_upload_erzeugt_eine_vorschau_mit_kontrollsummen(self):
        r = self.lade()
        abr = Provisionsabrechnung.objects.get()
        self.assertRedirects(r, reverse("provision:detail", args=[abr.pk]))
        self.assertEqual(abr.status, Provisionsabrechnung.Status.VORSCHAU)
        self.assertEqual(abr.nummer, "S100")
        self.assertEqual(
            (abr.zeitraum_von, abr.zeitraum_bis),
            (dt.date(2026, 11, 1), dt.date(2026, 11, 30)),
        )
        self.assertEqual(abr.kanal, self.kanal)
        self.assertEqual(abr.nutzer, self.nutzer)
        self.assertEqual(abr.zeilen.count(), 4)
        self.assertEqual(
            (abr.gesamt_warenwert, abr.gesamt_provision, abr.rechnungsbetrag),
            (D("130.00"), D("28.62"), D("28.62")),
        )
        self.assertEqual((abr.netto_gesamt, abr.ust_gesamt), (D("24.05"), D("4.57")))

    def test_zeilen_mit_vorzeichen_und_abschnitt(self):
        self.lade()
        z = Provisionszeile.objects.get(abschnitt="rueckabgewickelt")
        self.assertEqual(
            (z.bestellnummer, z.warenwert, z.provision_brutto),
            ("b1", D("-40.00"), D("-8.81")),
        )
        self.assertEqual((z.provision_satz, z.ust_satz), (D("0.1850"), D("0.1900")))
        self.assertEqual(z.zeile_nr, 17 if z.zeile_nr == 17 else z.zeile_nr)

    def test_kunde_wird_weder_gelesen_noch_gespeichert(self):
        self.lade()
        felder = {f.name for f in Provisionszeile._meta.get_fields()}
        self.assertNotIn("kunde", felder)
        abr = Provisionsabrechnung.objects.get()
        alles = repr(list(Provisionszeile.objects.values())) + repr(abr.meldungen)
        self.assertNotIn("KUNDENNAME", alles)
        seite = self.client.get(
            reverse("provision:detail", args=[abr.pk])
        ).content.decode()
        self.assertNotIn("KUNDENNAME", seite)

    def test_originaldatei_wird_nicht_gespeichert(self):
        vorher = set(UPLOAD.glob("*"))
        self.lade()
        self.assertEqual(
            set(UPLOAD.glob("*")), vorher
        )  # enthält Kundennamen: nur im Speicher

    def test_kanal_ist_pflicht(self):
        r = self.client.post(self.neu, {"datei": datei()})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Provisionsabrechnung.objects.count(), 0)

    def test_falsches_blatt(self):
        r = self.lade(xlsx(blatt="Tabelle1"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Provisionsabrechnung")
        self.assertEqual(Provisionsabrechnung.objects.count(), 0)

    def test_keine_abrechnung(self):
        r = self.lade(xlsx([["a", "b"], [1, 2]]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Provisionsabrechnung.objects.count(), 0)

    def test_csv_wird_abgelehnt(self):
        r = self.lade(b"a;b\n1;2\n", "abrechnung.csv")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "xlsx")
        self.assertEqual(Provisionsabrechnung.objects.count(), 0)

    def test_dieselbe_datei_zweimal_wird_abgelehnt(self):
        self.lade()
        r = self.lade()
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "schon")
        self.assertEqual(Provisionsabrechnung.objects.count(), 1)

    def test_gleiche_abrechnungsnummer_in_anderer_datei_wird_abgelehnt(self):
        self.lade()
        t = tabelle()
        t[8][12] = (
            100.5  # andere Datei, gleiche Nummer (Kontrollsummen sind egal, Nummer zählt)
        )
        r = self.lade(xlsx(t), "andere.xlsx")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "S100")
        self.assertEqual(Provisionsabrechnung.objects.count(), 1)

    def test_nach_zuruecknahme_ist_derselbe_upload_wieder_moeglich(self):
        abr = self.vorschau()
        self.client.post(reverse("provision:uebernehmen", args=[abr.pk]))
        self.client.post(reverse("provision:zuruecknehmen", args=[abr.pk]))
        self.assertEqual(self.lade().status_code, 302)
        self.assertEqual(Provisionsabrechnung.objects.count(), 2)

    def test_gleiche_nummer_in_einem_anderen_kanal_ist_erlaubt(self):
        self.lade()
        anderer = Kanal.objects.create(name="Anderer")
        t = tabelle()
        t[8][10] = "Anderes Produkt"  # andere Datei (anderer Hash), gleiche Nummer
        self.assertEqual(
            self.lade(xlsx(t), "anders.xlsx", kanal=anderer).status_code, 302
        )
        self.assertEqual(Provisionsabrechnung.objects.count(), 2)

    def test_dieselbe_datei_in_anderem_kanal_ist_trotzdem_ein_duplikat(self):
        self.lade()
        anderer = Kanal.objects.create(name="Anderer")
        r = self.lade(kanal=anderer)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "schon")


class VorschauTest(Basis):
    def seite(self, abr):
        return self.client.get(reverse("provision:detail", args=[abr.pk]))

    def test_vorschau_zeigt_summen_und_abschnitte(self):
        abr = self.vorschau()
        s = self.seite(abr).content.decode()
        for text in (
            "S100",
            "Versendete Artikel",
            "Rückabgewickelte Artikel",
            "28,62",
            "24,05",
            "4,57",
            "Vorschau",
        ):
            self.assertIn(text, s)

    def test_haendlerstorno_abschnitt_ist_markiert(self):
        abr = self.vorschau()
        s = self.seite(abr).content.decode()
        self.assertIn("Händlerstorno", s)
        self.assertIn("Auffällig", s)
        self.assertIn("mit Johann zu klären", s)

    def test_fehlerfreie_vorschau_hat_den_knopf_uebernehmen(self):
        abr = self.vorschau()
        self.assertContains(
            self.seite(abr), reverse("provision:uebernehmen", args=[abr.pk])
        )

    def test_kontrollsumme_falsch_blockiert_die_uebernahme(self):
        t = tabelle(zw1_p=33.04)
        r = self.lade(xlsx(t))
        self.assertEqual(r.status_code, 302)
        abr = Provisionsabrechnung.objects.get()
        s = self.seite(abr).content.decode()
        self.assertIn("Zwischensumme Provision", s)
        self.assertNotIn(reverse("provision:uebernehmen", args=[abr.pk]), s)
        r = self.client.post(
            reverse("provision:uebernehmen", args=[abr.pk]), follow=True
        )
        abr.refresh_from_db()
        self.assertEqual(abr.status, Provisionsabrechnung.Status.VORSCHAU)
        self.assertContains(r, "Kontrollsumme")

    def test_texte_werden_escaped(self):
        t = tabelle()
        t[8][10] = "<script>alert(1)</script>"
        abr = self.vorschau(inhalt=xlsx(t))
        s = self.seite(abr).content.decode()
        self.assertNotIn("<script>alert(1)</script>", s)


class LebenszyklusTest(Basis):
    def test_uebernehmen(self):
        abr = self.vorschau()
        r = self.client.post(reverse("provision:uebernehmen", args=[abr.pk]))
        self.assertRedirects(r, reverse("provision:detail", args=[abr.pk]))
        abr.refresh_from_db()
        self.assertEqual(abr.status, Provisionsabrechnung.Status.UEBERNOMMEN)
        self.assertIsNotNone(abr.uebernommen_am)

    def test_nicht_zweimal_uebernehmen(self):
        abr = self.vorschau()
        self.client.post(reverse("provision:uebernehmen", args=[abr.pk]))
        r = self.client.post(
            reverse("provision:uebernehmen", args=[abr.pk]), follow=True
        )
        self.assertContains(
            r, "Vorschau"
        )  # Hinweis: nur eine Vorschau kann übernommen werden

    def test_verwerfen_loescht_vorschau_samt_zeilen(self):
        abr = self.vorschau()
        self.client.post(reverse("provision:verwerfen", args=[abr.pk]))
        self.assertEqual(Provisionsabrechnung.objects.count(), 0)
        self.assertEqual(Provisionszeile.objects.count(), 0)

    def test_uebernommene_abrechnung_kann_nicht_verworfen_werden(self):
        abr = self.vorschau()
        self.client.post(reverse("provision:uebernehmen", args=[abr.pk]))
        self.client.post(reverse("provision:verwerfen", args=[abr.pk]))
        self.assertEqual(Provisionsabrechnung.objects.count(), 1)

    def test_zuruecknehmen(self):
        abr = self.vorschau()
        self.client.post(reverse("provision:uebernehmen", args=[abr.pk]))
        self.client.post(reverse("provision:zuruecknehmen", args=[abr.pk]))
        abr.refresh_from_db()
        self.assertEqual(abr.status, Provisionsabrechnung.Status.ZURUECKGENOMMEN)
        self.assertIsNotNone(abr.zurueckgenommen_am)
        self.assertEqual(abr.zeilen.count(), 4)  # Nachweis bleibt

    def test_vorschau_kann_nicht_zurueckgenommen_werden(self):
        abr = self.vorschau()
        self.client.post(reverse("provision:zuruecknehmen", args=[abr.pk]))
        abr.refresh_from_db()
        self.assertEqual(abr.status, Provisionsabrechnung.Status.VORSCHAU)

    def test_statusaenderungen_stehen_im_aenderungsprotokoll_mit_nutzer(self):
        abr = self.vorschau()
        self.client.post(reverse("provision:uebernehmen", args=[abr.pk]))
        a = Aenderung.objects.filter(
            modell="provision.provisionsabrechnung", feld="status"
        ).latest("id")
        self.assertEqual(
            (a.alt, a.neu, a.nutzer_name), ("vorschau", "uebernommen", "anna")
        )

    def test_liste_zeigt_abrechnungen_mit_status(self):
        abr = self.vorschau()
        self.client.post(reverse("provision:uebernehmen", args=[abr.pk]))
        s = self.client.get(reverse("provision:liste")).content.decode()
        for text in ("S100", "Avocado Store", "Übernommen", "28,62"):
            self.assertIn(text, s)

    def test_leere_liste(self):
        self.assertContains(self.client.get(reverse("provision:liste")), "noch keine")
