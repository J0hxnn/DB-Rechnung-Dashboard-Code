"""Vorlagen-Schnittstelle und Kalendermonat bei jedem Ads-Upload (T-128)."""

import io
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.imports import services
from apps.imports.models import Import, Importzeile, Kanal

from .forms import AdsImportForm
from .importieren import starte_ads_import
from .models import AdsKostensatz
from .periodenregel import (
    dateiwarnungen,
    erster_tag,
    letzter_tag,
    zeitraum_im_dateinamen,
)
from .vorlagen import VORLAGEN, Vorlage, erkenne_vorlage

# Eine Test-Vorlage: Kommentarzeile, Leerzeile, dann Kopf "Anzeige;Betrag;SKUs"; Zeilen ohne Betrag
# werden ignoriert und gezählt; die Zeilennummern der Datei bleiben erhalten.


def _erkenne(tabelle):
    return any(
        [str(z).strip() for z in zeile][:3] == ["Anzeige", "Betrag", "SKUs"]
        for zeile in tabelle[:5]
    )


def _normalisiere(tabelle, datum):
    start = next(
        i
        for i, zeile in enumerate(tabelle)
        if [str(z).strip() for z in zeile][:3] == ["Anzeige", "Betrag", "SKUs"]
    )
    kopf = [
        "datum",
        "plattform",
        "kampagne",
        "item_id",
        "sku_liste",
        "kosten",
    ]
    ergebnis = [kopf]
    nummern = [start + 1]
    ohne = 0
    for i, zeile in enumerate(tabelle[start + 1 :], start=start + 1):
        anzeige, betrag, skus = (list(zeile) + [None] * 3)[:3]
        if str(betrag or "").strip() == "":
            ohne += 1
            continue
        ergebnis.append(
            [datum.isoformat(), "Testmarkt", "Standard", anzeige, skus, betrag]
        )
        nummern.append(i + 1)
    return ergebnis, {
        "zeilen_ohne_kosten": ohne,
        "zeilennummern": nummern,
        "info": {"hinweis": "nur Anzeige"},
    }


TESTVORLAGE = Vorlage(
    "testmarkt", "Testmarkt", "Testmarkt Export", _erkenne, _normalisiere
)
TESTDATEI = (
    "# Kommentarzeile\n"
    "\n"
    "Anzeige;Betrag;SKUs\n"
    'A-1;"11,04 €";"S1, S2 ,S2"\n'
    "A-2;;S3\n"
    'A-3;"2,96 €";S4\n'
)


class Periodenregel(SimpleTestCase):
    def test_erster_und_letzter_tag(self):
        self.assertEqual(erster_tag("2026-11"), date(2026, 11, 1))
        self.assertEqual(letzter_tag(date(2026, 11, 1)), date(2026, 11, 30))
        self.assertEqual(letzter_tag(date(2028, 2, 1)), date(2028, 2, 29))

    def test_ungueltiger_monat(self):
        for roh in ("", "2026-13", "26-11", "2026-1", "november", None, "1999-01"):
            with self.subTest(roh=roh), self.assertRaises(ValueError):
                erster_tag(roh)

    def test_zeitraum_im_dateinamen(self):
        self.assertEqual(
            zeitraum_im_dateinamen(
                "ay_sp_products-overviewaggregated_2026-10-27_2026-11-26_2026.xlsx"
            ),
            (date(2026, 10, 27), date(2026, 11, 26)),
        )
        self.assertIsNone(zeitraum_im_dateinamen("Otto_Ads20261202_artikel.csv"))
        self.assertIsNone(zeitraum_im_dateinamen("x_2026-02-30_2026-03-01.csv"))
        self.assertIsNone(zeitraum_im_dateinamen("x_2026-03-05_2026-03-01.csv"))
        self.assertIsNone(zeitraum_im_dateinamen(""))

    def test_warnung_wenn_zeitraum_vom_monat_abweicht(self):
        w = dateiwarnungen("ay_2026-10-27_2026-11-26.xlsx", date(2026, 11, 1))
        self.assertEqual(len(w), 1)
        self.assertIn("27.10.2026 bis 26.11.2026", w[0])
        self.assertIn("2026-11", w[0])

    def test_keine_warnung_bei_genau_dem_kalendermonat_oder_ohne_zeitraum(self):
        self.assertEqual(
            dateiwarnungen("x_2026-11-01_2026-11-30.csv", date(2026, 11, 1)), []
        )
        self.assertEqual(
            dateiwarnungen("x_2028-02-01_2028-02-29.csv", date(2028, 2, 1)), []
        )
        self.assertEqual(dateiwarnungen("export.csv", date(2026, 11, 1)), [])
        self.assertEqual(dateiwarnungen("x_2026-10-27_2026-11-26.csv", None), [])

    def test_warnung_wenn_der_monat_ein_anderer_ist(self):
        self.assertEqual(
            len(dateiwarnungen("x_2026-10-01_2026-10-31.csv", date(2026, 11, 1))), 1
        )


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class Basis(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.nutzer = get_user_model().objects.create_user("u", password="x")
        cls.kanal = Kanal.objects.create(name="Otto")

    def starte(self, text, name="export.csv", **kw):
        kw.setdefault("monat", date(2026, 11, 1))
        return starte_ads_import(
            io.BytesIO(text.encode()), name, self.kanal, self.nutzer, "netto", **kw
        )


class VorlageAnwenden(Basis):
    def setUp(self):
        patcher = mock.patch.dict(VORLAGEN, {"testmarkt": TESTVORLAGE})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_registry_erkennt_vorlagen(self):
        self.assertIs(erkenne_vorlage([["Anzeige", "Betrag", "SKUs"]]), TESTVORLAGE)
        self.assertIsNone(
            erkenne_vorlage([["Datum", "Plattform", "Kampagne", "Kosten"]])
        )

    def test_registry_enthaelt_nur_vorlagen(self):
        self.assertTrue(all(isinstance(v, Vorlage) for v in VORLAGEN.values()))
        self.assertTrue(all(k == v.schluessel for k, v in VORLAGEN.items()))

    def test_auto_erkennt_normalisiert_und_nutzt_den_monat(self):
        imp = self.starte(TESTDATEI)
        self.assertEqual(imp.vorlage, "Testmarkt")
        self.assertEqual(imp.zuordnung["vorlage"], "testmarkt")
        self.assertEqual(imp.zuordnung["monat"], "2026-11-01")
        self.assertEqual((imp.zeilen_ok, imp.zeilen_fehler), (2, 0))
        werte = imp.vorschau_zeilen.get(zeile_nr=4).rohwerte["werte"]
        self.assertEqual(werte["datum"], "2026-11-01")
        self.assertEqual(werte["plattform"], "Testmarkt")
        self.assertEqual(werte["kosten"], "11.04")
        self.assertEqual(werte["sku_liste"], "S1, S2")  # bereinigt, ohne Doppelte

    def test_meldungen_nennen_die_zeile_der_datei(self):
        imp = self.starte(TESTDATEI.replace('"2,96 €"', "abc"))
        fehler = imp.vorschau_zeilen.get(status="fehler")
        self.assertEqual(
            fehler.zeile_nr, 6
        )  # Zeile 6 der Datei, nicht Zeile 3 der Tabelle
        self.assertIn("Zeile 6", fehler.meldungen[0]["text"])
        self.assertEqual(fehler.rohwerte["zellen"]["kosten"], "abc")

    def test_ignorierte_zeilen_werden_gezaehlt_und_gemeldet(self):
        imp = self.starte(TESTDATEI)
        self.assertEqual(imp.kontrollsummen["zeilen_ohne_kosten"], 1)
        self.assertEqual(imp.kontrollsummen["zeilen_leer"], 0)
        datei = imp.vorschau_zeilen.get(zeile_nr=0)
        self.assertEqual(datei.status, "warnung")
        self.assertIn("1 Zeilen ohne Kosten ignoriert", datei.meldungen[0]["text"])

    def test_kontrollsumme_und_abstimmung_mit_vorlage(self):
        imp = self.starte(TESTDATEI)
        self.assertEqual(Decimal(imp.kontrollsummen["summe_kosten"]), Decimal("14.00"))
        self.assertEqual(
            Decimal(imp.kontrollsummen["summe_kosten_datei"]), Decimal("14.00")
        )
        self.assertEqual(services.stimme_ab(imp), [])
        services.uebernehme(imp)
        imp.refresh_from_db()
        self.assertEqual(services.stimme_ab(imp), [])
        self.assertEqual(AdsKostensatz.objects.count(), 2)
        self.assertEqual(
            {s.datum for s in AdsKostensatz.objects.all()}, {date(2026, 11, 1)}
        )

    def test_dateizeile_wird_nicht_uebernommen_und_zaehlt_als_warnung(self):
        imp = self.starte(TESTDATEI)
        self.assertEqual(imp.zeilen_warnung, 1)
        self.assertEqual(services.uebernehme(imp), 2)

    def test_neu_pruefen_behaelt_vorlage_und_zeilennummern(self):
        imp = self.starte(TESTDATEI)
        services.neu_pruefen(imp)
        imp.refresh_from_db()
        self.assertEqual(imp.zuordnung["vorlage"], "testmarkt")
        self.assertEqual(
            sorted(imp.vorschau_zeilen.values_list("zeile_nr", flat=True)), [0, 4, 6]
        )

    def test_generisch_erzwingt_das_generische_format(self):
        imp = self.starte(
            "Datum;Plattform;Kampagne;Kosten\n01.11.2026;G;K;1,00\n",
            vorlage="generisch",
        )
        self.assertEqual((imp.vorlage, imp.zuordnung["vorlage"]), ("", ""))
        self.assertEqual(imp.zeilen_ok, 1)

    def test_unbekannte_vorlage_und_fehlender_monat(self):
        with self.assertRaisesRegex(services.ImportFehler, "gibt es nicht"):
            self.starte(TESTDATEI, vorlage="quatsch")
        with self.assertRaisesRegex(services.ImportFehler, "Kalendermonat"):
            self.starte(TESTDATEI, monat=None)
        self.assertEqual(Import.objects.count(), 0)

    def test_hochgeladene_datei_wird_bei_fehler_entfernt(self):
        from django.conf import settings

        verzeichnis = Path(settings.IMPORT_UPLOAD_DIR)
        vorher = set(verzeichnis.glob("*.csv")) if verzeichnis.exists() else set()
        with self.assertRaises(services.ImportFehler):
            self.starte(TESTDATEI, monat=None)
        nachher = set(verzeichnis.glob("*.csv")) if verzeichnis.exists() else set()
        self.assertEqual(nachher, vorher)


class MonatImmer(Basis):
    def test_datum_ausserhalb_des_monats_ist_eine_warnung(self):
        imp = self.starte(
            "Datum;Plattform;Kampagne;Kosten\n01.11.2026;G;K;1,00\n05.10.2026;G;K;2,00\n",
            vorlage="generisch",
        )
        warn = imp.vorschau_zeilen.get(zeile_nr=3)
        self.assertEqual(warn.status, "warnung")
        self.assertIn(
            "nicht im angegebenen Kalendermonat 2026-11", warn.meldungen[0]["text"]
        )
        self.assertEqual(imp.vorschau_zeilen.get(zeile_nr=2).status, "ok")

    def test_dateiname_mit_abweichendem_zeitraum_warnt(self):
        imp = self.starte(
            "Datum;Plattform;Kampagne;Kosten\n01.11.2026;G;K;1,00\n",
            name="ay_2026-10-27_2026-11-26.csv",
            vorlage="generisch",
        )
        datei = imp.vorschau_zeilen.get(zeile_nr=0)
        self.assertEqual(datei.status, "warnung")
        self.assertIn("27.10.2026 bis 26.11.2026", datei.meldungen[0]["text"])
        self.assertFalse(imp.zeilen_fehler)
        self.assertEqual(services.uebernehme(imp), 1)  # Warnung, kein Fehler

    def test_dateiname_mit_passendem_zeitraum_warnt_nicht(self):
        imp = self.starte(
            "Datum;Plattform;Kampagne;Kosten\n01.11.2026;G;K;1,00\n",
            name="x_2026-11-01_2026-11-30.csv",
            vorlage="generisch",
        )
        self.assertFalse(imp.vorschau_zeilen.filter(zeile_nr=0).exists())

    def test_ohne_monat_gibt_es_keine_monatswarnung(self):
        imp = self.starte(
            "Datum;Plattform;Kampagne;Kosten\n05.10.2026;G;K;2,00\n",
            vorlage="generisch",
            monat=None,
        )
        self.assertEqual(imp.zeilen_ok, 1)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class Formular(Basis):
    def daten(self, **extra):
        return {
            "kanal": self.kanal.pk,
            "kosten_basis": "netto",
            "monat": "2026-11",
            "vorlage": "generisch",
            **extra,
        }

    def datei(
        self,
        text="Datum;Plattform;Kampagne;Kosten\n01.11.2026;G;K;1,00\n",
        name="a.csv",
    ):
        return {"datei": SimpleUploadedFile(name, text.encode())}

    def test_monat_ist_pflicht_und_wird_geprueft(self):
        for roh in ("", "2026-13", "november"):
            with self.subTest(roh=roh):
                f = AdsImportForm(self.daten(monat=roh), self.datei())
                self.assertFalse(f.is_valid())
                self.assertIn("monat", f.errors)
        f = AdsImportForm(self.daten(), self.datei())
        self.assertTrue(f.is_valid(), f.errors)
        self.assertEqual(f.monat_tag(), date(2026, 11, 1))

    def test_vorlagenliste_enthaelt_auto_generisch_und_registrierte(self):
        werte = [k for k, _ in AdsImportForm().fields["vorlage"].choices]
        self.assertEqual(werte[:2], ["auto", "generisch"])
        self.assertTrue(set(VORLAGEN) <= set(werte))

    def test_unbekannte_vorlage_wird_abgelehnt(self):
        f = AdsImportForm(self.daten(vorlage="quatsch"), self.datei())
        self.assertFalse(f.is_valid())

    def test_seite_zeigt_felder_und_nimmt_den_upload_an(self):
        self.client.force_login(self.nutzer)
        r = self.client.get(reverse("ads:hochladen"))
        self.assertContains(r, "Kalendermonat der Kosten")
        self.assertContains(r, "Automatisch erkennen")
        r = self.client.post(reverse("ads:hochladen"), {**self.daten(), **self.datei()})
        imp = Import.objects.get()
        self.assertRedirects(r, reverse("imports:vorschau", args=[imp.pk]))
        self.assertEqual(imp.zuordnung["monat"], "2026-11-01")

    def test_upload_ohne_monat_wird_abgelehnt(self):
        self.client.force_login(self.nutzer)
        r = self.client.post(
            reverse("ads:hochladen"), {**self.daten(monat=""), **self.datei()}
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Import.objects.count(), 0)

    def test_vorschau_zeigt_dateiwarnung_oben(self):
        self.client.force_login(self.nutzer)
        self.client.post(
            reverse("ads:hochladen"),
            {**self.daten(), **self.datei(name="ay_2026-10-27_2026-11-26.csv")},
        )
        imp = Import.objects.get()
        r = self.client.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertContains(r, "weicht vom angegebenen Kalendermonat")
        self.assertEqual(
            Importzeile.objects.filter(import_lauf=imp, zeile_nr=0).count(), 1
        )


class ItemMitSkuListe(Basis):
    """Eine Item-ID mit SKU-Liste in der Datei gilt als zugeordnet (Verteilung auf die SKUs: T-127)."""

    KOPF = "Datum;Plattform;Kampagne;Item-ID;SKU-Liste;Kosten\n"

    def test_ohne_zuordnung_aber_mit_skuliste_kein_fehler(self):
        imp = self.starte(
            self.KOPF + '01.11.2026;Otto;K;S0PGG0JB;"S1, S2";1,00\n',
            vorlage="generisch",
        )
        self.assertEqual((imp.zeilen_ok, imp.zeilen_fehler), (1, 0))
        self.assertEqual(
            imp.vorschau_zeilen.get().rohwerte["werte"]["sku_liste"], "S1, S2"
        )

    def test_ohne_zuordnung_und_ohne_skuliste_gibt_es_einen_hinweis(self):
        imp = self.starte(
            self.KOPF + "01.11.2026;Otto;K;S0PGG0JB;;1,00\n", vorlage="generisch"
        )
        self.assertEqual((imp.zeilen_fehler, imp.zeilen_warnung), (0, 1))
        self.assertIn("jetzt zuordnen", imp.vorschau_zeilen.get().meldungen[0]["text"])

    def test_skus_semikolon_und_leere_teile(self):
        imp = self.starte(
            self.KOPF + '01.11.2026;Otto;K;X;"a; b,, a ,";1,00\n', vorlage="generisch"
        )
        self.assertEqual(
            imp.vorschau_zeilen.get().rohwerte["werte"]["sku_liste"], "a, b"
        )
