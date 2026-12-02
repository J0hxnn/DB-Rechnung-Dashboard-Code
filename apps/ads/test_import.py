import io
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import Workbook

from apps.imports import services
from apps.imports.models import Artikel, Datenzeile, Import, Importzeile, Kanal
from apps.imports.services import ImportFehler

from .importieren import starte_ads_import
from .models import AdsKostensatz, ItemZuordnung
from .pruefung import pruefe_ads_tabelle
from .spalten import schlage_ads_zuordnung_vor

BERICHT = (
    "Datum;Plattform;Konto;Kampagne;Item-ID;Klicks;Impressionen;Conversion-Wert;Kosten\n"
    "01.11.2026;Google Ads;123-456;Herbst;I-1;120;4.500;300,00;12,34\n"
    "02.11.2026;Google Ads;123-456;Herbst;I-2;80;3.000;;7,66\n"
    "03.11.2026;Meta Ads;999;Reichweite;;10;900;;5,00\n"
)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class AdsBasis(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.nutzer = get_user_model().objects.create_user("u", password="x")
        cls.kanal = Kanal.objects.create(name="Avocado Store")
        for nr, item in (("A-1", "I-1"), ("A-2", "I-2")):
            artikel = Artikel.objects.create(artikelnummer=nr, bezeichnung=nr)
            ItemZuordnung.objects.create(
                plattform="Google Ads", item_id=item, artikel=artikel
            )

    def starte(self, text=BERICHT, name="ads.csv", basis="netto", satz=None, **kw):
        return starte_ads_import(
            io.BytesIO(text.encode()), name, self.kanal, self.nutzer, basis, satz, **kw
        )


class Zuordnung(TestCase):
    def test_vorschlag_deutsch_und_englisch(self):
        z = schlage_ads_zuordnung_vor(
            [
                "Date",
                "Platform",
                "Account",
                "Campaign",
                "Product ID",
                "Clicks",
                "Impressions",
                "Conversion value",
                "Spend",
            ]
        )
        self.assertEqual(
            z,
            {
                "datum": "Date",
                "plattform": "Platform",
                "konto": "Account",
                "kampagne": "Campaign",
                "item_id": "Product ID",
                "klicks": "Clicks",
                "impressionen": "Impressions",
                "conversion_wert": "Conversion value",
                "kosten": "Spend",
            },
        )

    def test_bestellprofil_bleibt_unveraendert(self):
        from apps.imports.spalten import schlage_zuordnung_vor

        self.assertEqual(
            schlage_zuordnung_vor(["Bestellnummer", "Datum"])["bestellnummer"],
            "Bestellnummer",
        )


class Pruefung(TestCase):
    def pruefe(self, tabelle, basis="netto", satz=None):
        return pruefe_ads_tabelle(
            tabelle, schlage_ads_zuordnung_vor(tabelle[0]), basis, satz
        )

    def test_gueltig(self):
        e = self.pruefe(
            [
                ["Datum", "Plattform", "Kampagne", "Kosten"],
                ["01.11.2026", "G", "K", "1,50"],
            ]
        )
        self.assertFalse(e.blockiert)
        w = e.zeilen[0]["werte"]
        self.assertEqual(
            (w["kosten"], w["klicks"], w["impressionen"], w["konto"], w["item_id"]),
            (Decimal("1.50"), 0, 0, "", ""),
        )
        self.assertEqual(w["datum"], date(2026, 11, 1))

    def test_pflichtspalten(self):
        for fehlt in ("Datum", "Plattform", "Kampagne", "Kosten"):
            kopf = [
                k for k in ["Datum", "Plattform", "Kampagne", "Kosten"] if k != fehlt
            ]
            e = self.pruefe([kopf, ["x"] * 3])
            self.assertTrue(e.blockiert, fehlt)
            self.assertIn("Pflichtspalte", e.meldungen[0].text)

    def test_basis_muss_festgelegt_sein(self):
        tab = [
            ["Datum", "Plattform", "Kampagne", "Kosten"],
            ["01.11.2026", "G", "K", "1"],
        ]
        self.assertTrue(self.pruefe(tab, basis=None).blockiert)
        self.assertIn(
            "netto oder brutto", self.pruefe(tab, basis=None).meldungen[0].text
        )
        self.assertIn("Steuersatz", self.pruefe(tab, basis="brutto").meldungen[0].text)

    def test_brutto_wird_auf_netto_umgerechnet(self):
        tab = [
            ["Datum", "Plattform", "Kampagne", "Kosten"],
            ["01.11.2026", "G", "K", "119,00"],
        ]
        e = self.pruefe(tab, "brutto", Decimal("0.19"))
        self.assertEqual(e.zeilen[0]["werte"]["kosten"], Decimal("100.00"))
        self.assertEqual(e.zeilen[0]["werte"]["kosten_datei"], Decimal("119.00"))

    def test_fehlermeldungen_mit_zeile_spalte_wert(self):
        tab = [
            ["Datum", "Plattform", "Kampagne", "Klicks", "Kosten"],
            ["32.11.2026", "G", "K", "viele", "abc"],
            ["01.11.2026", "", "K", "-3", "1"],
        ]
        texte = [m.text for m in self.pruefe(tab).meldungen]
        self.assertTrue(
            any("Zeile 2" in t and "Datum" in t and "32.11.2026" in t for t in texte)
        )
        self.assertTrue(
            any("Zeile 2" in t and "Klicks" in t and "viele" in t for t in texte)
        )
        self.assertTrue(
            any("Zeile 2" in t and "Kosten" in t and "abc" in t for t in texte)
        )
        self.assertTrue(
            any(
                "Zeile 3" in t and "Plattform" in t and "Pflichtfeld" in t
                for t in texte
            )
        )
        self.assertTrue(
            any("Zeile 3" in t and "Klicks" in t and "-3" in t for t in texte)
        )

    def test_negative_kosten_und_dublette_sind_warnungen(self):
        tab = [
            ["Datum", "Plattform", "Kampagne", "Kosten"],
            ["01.11.2026", "G", "K", "-2,00"],
            ["01.11.2026", "G", "K", "3,00"],
        ]
        e = self.pruefe(tab)
        self.assertFalse(e.blockiert)
        kategorien = [m.kategorie for m in e.meldungen]
        self.assertEqual(kategorien.count("dublette"), 1)
        self.assertIn("Negative Kosten", e.meldungen[0].ursache)

    def test_mehr_als_zwei_nachkommastellen_warnen(self):
        tab = [
            ["Datum", "Plattform", "Kampagne", "Kosten"],
            ["01.11.2026", "G", "K", "1,0050"],
        ]
        e = self.pruefe(tab)
        self.assertEqual(e.zeilen[0]["werte"]["kosten"], Decimal("1.01"))
        self.assertIn("gerundet", e.meldungen[0].ursache)

    def test_excel_zellen_float_und_id(self):
        tab = [
            ["Datum", "Plattform", "Kampagne", "Item", "Klicks", "Kosten"],
            [45966, "G", "K", 12345.0, 7.0, 0.1],
        ]
        e = self.pruefe(tab)
        w = e.zeilen[0]["werte"]
        self.assertEqual(
            (w["item_id"], w["klicks"], w["kosten"]), ("12345", 7, Decimal("0.10"))
        )
        self.assertEqual(w["datum"], date(2025, 11, 5))

    def test_leerzeile(self):
        tab = [["Datum", "Plattform", "Kampagne", "Kosten"], [None, None, None, None]]
        self.assertEqual(self.pruefe(tab).zeilen[0]["status"], "leer")


class AdsImport(AdsBasis):
    def test_vorschau_ohne_produktivdaten(self):
        imp = self.starte()
        self.assertEqual(imp.status, Import.Status.VORSCHAU)
        self.assertEqual(AdsKostensatz.objects.count(), 0)
        self.assertEqual(Datenzeile.objects.count(), 0)
        self.assertEqual(imp.vorschau_zeilen.count(), 3)
        self.assertEqual((imp.zeilen_ok, imp.zeilen_fehler), (3, 0))
        self.assertEqual(imp.zuordnung["art"], "ads")
        self.assertEqual(imp.periode.monat, 11)

    def test_kontrollsumme_kosten_gleich_datei(self):
        imp = self.starte()
        k = imp.kontrollsummen
        self.assertEqual(Decimal(k["summe_kosten"]), Decimal("25.00"))
        self.assertEqual(Decimal(k["summe_kosten_datei"]), Decimal("25.00"))
        self.assertEqual(k["summe_klicks"], 210)
        self.assertEqual(k["summe_impressionen"], 8400)
        self.assertEqual(services.stimme_ab(imp), [])
        services.uebernehme(imp)
        imp.refresh_from_db()
        self.assertEqual(services.stimme_ab(imp), [])
        self.assertEqual(
            sum(s.kosten_netto for s in AdsKostensatz.objects.all()), Decimal("25.00")
        )

    def test_abstimmung_findet_abweichung_gegen_datei_und_db(self):
        imp = self.starte()
        services.uebernehme(imp)
        imp.refresh_from_db()
        satz = AdsKostensatz.objects.first()
        satz.kosten_netto += Decimal("0.01")
        satz.save()
        self.assertTrue(any("übernommene Daten" in a for a in services.stimme_ab(imp)))
        satz.kosten_netto -= Decimal("0.01")
        satz.save()
        Path(imp.datei_pfad).write_text(
            BERICHT.replace("12,34", "12,35"), encoding="utf-8"
        )
        self.assertTrue(any("Quelldatei" in a for a in services.stimme_ab(imp)))

    def test_uebernehmen_schreibt_exakt(self):
        imp = self.starte()
        self.assertEqual(services.uebernehme(imp), 3)
        satz = AdsKostensatz.objects.get(zeile_nr=2)
        self.assertEqual(
            (satz.datum, satz.plattform, satz.konto, satz.kampagne, satz.item_id),
            (date(2026, 11, 1), "Google Ads", "123-456", "Herbst", "I-1"),
        )
        self.assertEqual((satz.klicks, satz.impressionen), (120, 4500))
        self.assertEqual(satz.conversion_wert, Decimal("300.00"))
        self.assertEqual(satz.kosten_netto, Decimal("12.34"))
        self.assertIsNone(AdsKostensatz.objects.get(zeile_nr=3).conversion_wert)
        self.assertEqual(AdsKostensatz.objects.get(zeile_nr=4).item_id, "")
        imp.refresh_from_db()
        self.assertEqual(imp.status, Import.Status.UEBERNOMMEN)

    def test_fehler_sperren_die_uebernahme(self):
        imp = self.starte(BERICHT + "04.11.2026;G;1;K;;1;1;;abc\n")
        self.assertEqual(imp.zeilen_fehler, 1)
        with self.assertRaises(ImportFehler):
            services.uebernehme(imp)
        self.assertEqual(AdsKostensatz.objects.count(), 0)

    def test_fehlende_pflichtspalte_blockiert(self):
        imp = self.starte("Datum;Kampagne;Kosten\n01.11.2026;K;1\n")
        self.assertGreaterEqual(imp.zeilen_fehler, 1)
        with self.assertRaises(ImportFehler):
            services.uebernehme(imp)

    def test_ohne_basis_blockiert(self):
        imp = self.starte(basis=None)
        self.assertGreaterEqual(imp.zeilen_fehler, 1)

    def test_brutto_import(self):
        imp = self.starte(
            "Datum;Plattform;Kampagne;Kosten\n01.11.2026;G;K;119,00\n",
            basis="brutto",
            satz=Decimal("0.19"),
        )
        self.assertEqual(Decimal(imp.kontrollsummen["summe_kosten"]), Decimal("100.00"))
        self.assertEqual(
            Decimal(imp.kontrollsummen["summe_kosten_datei"]), Decimal("119.00")
        )
        services.uebernehme(imp)
        self.assertEqual(AdsKostensatz.objects.get().kosten_netto, Decimal("100.00"))
        imp.refresh_from_db()
        self.assertEqual(services.stimme_ab(imp), [])

    def test_xlsx(self):
        wb = Workbook()
        ws = wb.active
        ws.append(["Date", "Platform", "Campaign", "Spend"])
        ws.append([date(2026, 11, 5), "Google", "K", 4.5])
        puffer = io.BytesIO()
        wb.save(puffer)
        imp = starte_ads_import(
            io.BytesIO(puffer.getvalue()), "a.xlsx", self.kanal, self.nutzer, "netto"
        )
        self.assertEqual((imp.zeilen_ok, imp.zeilen_fehler), (1, 0))
        self.assertEqual(Decimal(imp.kontrollsummen["summe_kosten"]), Decimal("4.50"))

    def test_umlaute_windows_kodierung(self):
        text = "Datum;Plattform;Kampagne;Kosten\n01.11.2026;Güte;Größe €;1,00\n"
        imp = starte_ads_import(
            io.BytesIO(text.encode("cp1252")), "a.csv", self.kanal, self.nutzer, "netto"
        )
        services.uebernehme(imp)
        self.assertEqual(AdsKostensatz.objects.get().kampagne, "Größe €")


class Dubletten(AdsBasis):
    def test_dieselbe_datei_nicht_zweimal(self):
        erster = self.starte()
        services.uebernehme(erster)
        zweiter = self.starte()
        with self.assertRaises(ImportFehler) as ctx:
            services.uebernehme(zweiter, modus=services.ERSETZEN)
        self.assertIn("bereits übernommen", str(ctx.exception))
        self.assertEqual(AdsKostensatz.objects.count(), 3)

    def test_ueberlappende_datei_verlangt_entscheidung(self):
        erster = self.starte()
        services.uebernehme(erster)
        zweiter = self.starte(
            BERICHT + "04.11.2026;Meta Ads;999;Reichweite;;1;1;;1,00\n"
        )
        self.assertEqual(services.konflikte(zweiter)["bisherige"], [erster])
        with self.assertRaises(ImportFehler) as ctx:
            services.uebernehme(zweiter)
        self.assertIn("ersetzen", str(ctx.exception))
        with self.assertRaises(ImportFehler):
            services.uebernehme(zweiter, modus=services.HINZUFUEGEN)
        self.assertEqual(AdsKostensatz.objects.count(), 3)

    def test_ersetzen_aendert_keine_summe(self):
        erster = self.starte()
        services.uebernehme(erster)
        zweiter = self.starte(BERICHT + "\n")
        services.uebernehme(zweiter, modus=services.ERSETZEN)
        self.assertEqual(AdsKostensatz.objects.count(), 3)
        self.assertEqual(
            sum(s.kosten_netto for s in AdsKostensatz.objects.all()), Decimal("25.00")
        )
        erster.refresh_from_db()
        self.assertEqual(erster.status, Import.Status.ZURUECKGENOMMEN)

    def test_neue_tage_koennen_ohne_ersetzen_importiert_werden(self):
        services.uebernehme(self.starte())
        neu = self.starte(
            "Datum;Plattform;Kampagne;Kosten\n10.11.2026;Meta Ads;Reichweite;2,00\n"
        )
        self.assertEqual(services.konflikte(neu)["bisherige"], [])
        services.uebernehme(neu)
        self.assertEqual(AdsKostensatz.objects.count(), 4)

    def test_rucknahme_entfernt_genau_diesen_import(self):
        erster = self.starte()
        services.uebernehme(erster)
        neu = self.starte(
            "Datum;Plattform;Kampagne;Kosten\n10.11.2026;Meta Ads;Reichweite;2,00\n"
        )
        services.uebernehme(neu)
        self.assertEqual(services.nimm_zurueck(neu, nutzer=self.nutzer), 1)
        self.assertEqual(AdsKostensatz.objects.count(), 3)
        erster.refresh_from_db()
        self.assertEqual(erster.status, Import.Status.UEBERNOMMEN)

    def test_vorschau_verwerfen(self):
        imp = self.starte()
        services.verwirf_vorschau(imp)
        self.assertEqual(Importzeile.objects.count(), 0)
        self.assertFalse(Import.objects.filter(pk=imp.pk).exists())


class Oberflaeche(AdsBasis):
    def setUp(self):
        self.client.force_login(self.nutzer)

    def post(self, **extra):
        daten = {
            "datei": SimpleUploadedFile("ads.csv", BERICHT.encode()),
            "kanal": self.kanal.pk,
            "kosten_basis": "netto",
            "monat": "2026-11",
            "vorlage": "generisch",
            **extra,
        }
        return self.client.post(reverse("ads:hochladen"), daten)

    def test_login_pflicht_und_methoden(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("ads:hochladen")).status_code, 302)
        self.client.force_login(self.nutzer)
        self.assertEqual(self.client.get(reverse("ads:hochladen")).status_code, 200)
        self.assertEqual(self.client.put(reverse("ads:hochladen")).status_code, 405)

    def test_upload_fuehrt_zur_vorschau(self):
        r = self.post()
        imp = Import.objects.get()
        self.assertRedirects(r, reverse("imports:vorschau", args=[imp.pk]))
        self.assertEqual(AdsKostensatz.objects.count(), 0)

    def test_vorschau_zeigt_ads_spalten_und_summen(self):
        self.post()
        imp = Import.objects.get()
        r = self.client.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertContains(r, "Kampagne")
        self.assertContains(r, "Herbst")
        self.assertContains(r, "Kosten netto")
        self.assertContains(r, "Kosten laut Datei")
        self.assertContains(r, "25.00")
        self.assertNotContains(r, "Umsatz netto")
        r = self.client.get(
            reverse("imports:vorschau", args=[imp.pk]),
            {"sort": "betrag", "richtung": "ab"},
        )
        self.assertEqual(r.context["seite"][0].zeile_nr, 2)

    def test_uebernehmen_ueber_die_oberflaeche(self):
        self.post()
        imp = Import.objects.get()
        r = self.client.post(reverse("imports:uebernehmen", args=[imp.pk]), follow=True)
        self.assertContains(r, "3 Zeilen übernommen")
        self.assertEqual(AdsKostensatz.objects.count(), 3)

    def test_brutto_ohne_steuersatz_wird_abgelehnt(self):
        r = self.post(kosten_basis="brutto")
        self.assertContains(r, "USt-Satz")
        self.assertEqual(Import.objects.count(), 0)

    def test_brutto_mit_prozent_satz(self):
        self.post(kosten_basis="brutto", steuersatz_prozent="19")
        imp = Import.objects.get()
        self.assertEqual(imp.zuordnung["steuersatz"], "0.19")
        self.assertEqual(
            Decimal(imp.kontrollsummen["summe_kosten_datei"]), Decimal("25.00")
        )

    def test_abgelehnte_datei(self):
        r = self.post(datei=SimpleUploadedFile("a.exe", b"MZ"))
        self.assertContains(r, "Erlaubt sind nur")

    def test_bestellimport_bleibt_unveraendert(self):
        r = self.client.get(reverse("imports:hochladen"))
        self.assertEqual(r.status_code, 200)

    def test_protokoll_zeigt_ads_import(self):
        self.post()
        r = self.client.get(reverse("imports:protokoll"))
        self.assertContains(r, "ads.csv")
        self.assertContains(r, "25.00")
