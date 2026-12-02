import hashlib
import tempfile
from decimal import Decimal
from pathlib import Path

from django.test import override_settings
from django.urls import reverse

from . import services
from .models import Datenzeile, Kostenart
from .spalten import Vorlage, schlage_zuordnung_vor
from .tests_import import CSV, ImportTestBasis

GEMISCHT = (
    "Bestellnummer;Datum;Artikel;Kostenart;Betrag;Menge\n"
    "B-1;01.03.2026;A-100;;100,00;2\n"
    "B-2;02.03.2026;A-200;;50,50;1\n"
    "B-3;03.03.2026;;Provision;-12,25;\n"
    "B-4;04.03.2026;;Provision;-7,75;\n"
)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class Protokoll(ImportTestBasis):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Kostenart.objects.create(name="Provision")

    def test_je_import_wird_alles_gespeichert(self):
        kopf = CSV.splitlines()[0].split(";")
        vorlage = Vorlage.erstelle(
            "Avocado Store", kopf, schlage_zuordnung_vor(kopf), basis="netto"
        )
        imp = self.starte(vorlagen=[vorlage])
        imp.refresh_from_db()
        self.assertEqual(imp.nutzer, self.nutzer)
        self.assertIsNotNone(imp.erstellt)
        self.assertEqual(imp.datei_name, "export.csv")
        self.assertEqual(imp.datei_hash, hashlib.sha256(CSV.encode()).hexdigest())
        self.assertEqual(imp.quelle, "export.csv")
        self.assertEqual(imp.vorlage, "Avocado Store")
        self.assertEqual(
            (imp.zeilen_ok, imp.zeilen_warnung, imp.zeilen_fehler), (2, 0, 0)
        )

    def test_kontrollsummen_getrennt_nach_umsatz_und_kosten(self):
        imp = self.starte(GEMISCHT)
        k = imp.kontrollsummen
        self.assertEqual(Decimal(k["summe_umsatz_netto"]), Decimal("150.50"))
        self.assertEqual(Decimal(k["summe_kosten"]), Decimal("-20.00"))
        self.assertEqual(Decimal(k["summe_betrag"]), Decimal("130.50"))
        self.assertEqual(Decimal(k["summe_menge"]), Decimal(3))
        self.assertEqual(k["zeilen_gueltig"], 4)
        # Beträge als Strings, nie als JSON-Zahl
        self.assertTrue(
            all(isinstance(v, str) for n, v in k.items() if n.startswith("summe"))
        )

    def test_summen_stimmen_mit_quelldatei_und_datenzeilen_ueberein(self):
        imp = self.starte(GEMISCHT)
        self.assertEqual(services.stimme_ab(imp), [])
        services.uebernehme(imp)
        imp.refresh_from_db()
        self.assertEqual(services.stimme_ab(imp), [])
        kosten = sum(
            z.betrag for z in Datenzeile.objects.filter(kostenart__isnull=False)
        )
        self.assertEqual(kosten, Decimal("-20.00"))

    def test_abweichung_gegen_quelldatei_wird_gemeldet(self):
        imp = self.starte(GEMISCHT)
        Path(imp.datei_pfad).write_text(
            GEMISCHT.replace("100,00", "101,00"), encoding="utf-8"
        )
        abw = services.stimme_ab(imp)
        self.assertTrue(any("summe_umsatz_netto" in a for a in abw))

    def test_abweichung_gegen_datenzeilen_wird_gemeldet(self):
        imp = self.starte(GEMISCHT)
        services.uebernehme(imp)
        imp.refresh_from_db()
        z = Datenzeile.objects.filter(kostenart__isnull=True).first()
        z.betrag += Decimal("0.01")
        z.save()
        abw = services.stimme_ab(imp)
        self.assertTrue(any("übernommene Daten" in a for a in abw))

    def test_brutto_wird_getrennt_summiert(self):
        imp = self.starte(
            "Datum;Betrag;Basis\n01.03.2026;119,00;brutto\n01.03.2026;10,00;netto\n"
        )
        self.assertEqual(
            Decimal(imp.kontrollsummen["summe_umsatz_brutto"]), Decimal("119.00")
        )
        self.assertEqual(
            Decimal(imp.kontrollsummen["summe_umsatz_netto"]), Decimal("10.00")
        )


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class ProtokollOberflaeche(ImportTestBasis):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Kostenart.objects.create(name="Provision")

    def setUp(self):
        self.client.force_login(self.nutzer)

    def test_protokoll_ist_einsehbar(self):
        imp = self.starte()
        r = self.client.get(reverse("imports:protokoll"))
        self.assertContains(r, "export.csv")
        self.assertContains(r, imp.datei_hash[:10])
        self.assertContains(r, "u")  # Nutzername
        self.assertContains(r, "Vorschau")
        self.assertContains(r, reverse("imports:vorschau", args=[imp.pk]))

    def test_protokoll_braucht_login_und_ist_nur_lesend(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("imports:protokoll")).status_code, 302)
        self.client.force_login(self.nutzer)
        self.assertEqual(
            self.client.post(reverse("imports:protokoll")).status_code, 405
        )

    def test_leeres_protokoll(self):
        r = self.client.get(reverse("imports:protokoll"))
        self.assertContains(r, "Noch keine Importe")

    def test_vorschau_zeigt_kontrollsummen(self):
        imp = self.starte(GEMISCHT)
        r = self.client.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertContains(r, "150.50")
        self.assertContains(r, "-20.00")
