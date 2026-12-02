"""T-126: Importvorlage About You Sponsored Products (synthetische Daten, keine Musterdatei)."""

import datetime as dt
import io
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest import TestCase

import openpyxl
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase as DjangoTestCase
from django.test import override_settings

from apps.imports import services
from apps.imports.models import Kanal
from apps.imports.pruefung import FEHLER
from apps.imports.services import ImportFehler

from .importieren import starte_ads_import, stimme_ab_ads
from .models import AdsKostensatz, ItemZuordnung
from .pruefung import kontrollsummen_ads, pruefe_ads_tabelle
from .spalten import schlage_ads_zuordnung_vor
from .vorlagen import VORLAGEN
from .vorlagen.about_you_sp import SCHLUESSEL, VORLAGE, VorlagenFehler

D = Decimal
DATUM = dt.date(2026, 11, 30)
KOPF = [
    "Product ID", "Brand", "Product Group", "Product Category", "Gender", "Ad Spend",
    "Gross Media Value", "Over-delivery", "Average CPC", "Ad Impressions (Onsite)",
    "Ad Clicks Total", "Add to Basket (Onsite)", "Add to Wishlist (Onsite)", "Ad CTR (Onsite)",
    "Ad CR", "Items sold", "Direct Items Sold", "Ad GMV", "Direct Ad GMV", "ROAS (%)",
    "ROAS (€)", "Direct ROAS (%)", "Direct ROAS (€)", "ACOS (%)", "Ad eCPM",
    "Cost per item sold", "Ad CPM", "RPM",
]  # fmt: skip


def zeile(
    pid=None, spend=None, impr=None, klicks=None, gmv=None, roas=None, marke=None
):
    z: list = [None] * len(KOPF)
    z[KOPF.index("Product ID")] = pid
    z[KOPF.index("Brand")] = marke
    z[KOPF.index("Ad Spend")] = spend
    z[KOPF.index("Ad Impressions (Onsite)")] = impr
    z[KOPF.index("Ad Clicks Total")] = klicks
    z[KOPF.index("Ad GMV")] = gmv
    z[KOPF.index("ROAS (€)")] = roas
    return z


def tabelle(*zeilen):
    return [list(KOPF), *zeilen]


class N:
    """Ergebnis der Vorlage: Tabelle und info; `i` ist das Info-Wörterbuch für die Anzeige."""

    def __init__(self, ergebnis):
        self.tabelle, self.info = ergebnis
        self.i = self.info["info"]


def normalisiere(*zeilen, datum=DATUM):
    return N(VORLAGE.normalisiere(tabelle(*zeilen), datum))


class ErkennenTest(TestCase):
    def test_vorlage_ist_registriert(self):
        self.assertIs(VORLAGEN[SCHLUESSEL], VORLAGE)
        self.assertEqual(VORLAGE.name, "About You Sponsored Products")

    def test_erkennt_den_kopf(self):
        self.assertTrue(VORLAGE.erkenne(tabelle()))

    def test_erkennt_mit_leerzeichen_und_gross_klein(self):
        kopf = [f" {k.upper()} " for k in KOPF]
        self.assertTrue(VORLAGE.erkenne([kopf]))

    def test_erkennt_fremde_dateien_nicht(self):
        for kopf in (
            ["Datum", "Plattform", "Kampagne", "Kosten"],
            ["Product ID", "Impressions"],
            [],
        ):
            with self.subTest(kopf=kopf):
                self.assertFalse(VORLAGE.erkenne([kopf] if kopf else []))


class NormalisierenTest(TestCase):
    def test_gueltige_zeile_im_generischen_format(self):
        n = normalisiere(zeile(1001, 12.5, 500, 40, 80.0, 6.4))
        self.assertEqual(
            n.tabelle[0],
            ["datum", "plattform", "konto", "kampagne", "item_id", "sku", "sku_liste",
             "klicks", "impressionen", "conversion_wert", "plattform_umsatz",
             "plattform_roas", "kosten"],
        )  # fmt: skip
        self.assertEqual(
            n.tabelle[1],
            [
                DATUM.isoformat(),
                "About You",
                "",
                "About You Sponsored Products",
                "1001",
                "",  # sku: nicht im Export
                "",  # sku_liste: nicht im Export
                40,
                500,
                "",  # conversion_wert: leer
                80.0,  # plattform_umsatz = Ad GMV
                "6.4000",  # plattform_roas = ROAS (€) als Faktor
                12.5,
            ],
        )

    def test_zeilennummern_bleiben_wie_in_der_quelldatei(self):
        n = normalisiere(zeile(1, 1.0), zeile(), zeile(2), zeile(3, 2.0))
        self.assertEqual(len(n.tabelle), 5)  # Kopf + 4 Zeilen, nichts entfernt

    def test_leere_zeilen_werden_ignoriert_und_gezaehlt(self):
        n = normalisiere(zeile(1, 1.0), zeile(), zeile(), zeile(None, None, 0, 0))
        self.assertEqual(
            n.info["zeilen_leer"], 2
        )  # 0 ist ein Wert: die letzte Zeile ist nicht leer
        self.assertEqual(n.info["zeilen_ohne_kosten"], 1)
        self.assertTrue(all(c == "" for c in n.tabelle[2]))

    def test_zeilen_ohne_spend_werden_ignoriert_und_gezaehlt(self):
        n = normalisiere(
            zeile(1, 1.0),
            zeile(2, None, 5),
            zeile(3, 0, 5),
            zeile(4, 0.0, 5),
            zeile(5, "", 5),
        )
        self.assertEqual(n.info["zeilen_ohne_kosten"], 4)
        self.assertEqual(n.info["zeilen_leer"], 0)
        self.assertEqual(n.i["zeilen_mit_spend"], 1)
        for i in range(2, 6):
            self.assertTrue(all(c == "" for c in n.tabelle[i]))

    def test_zeile_nur_mit_beschreibenden_spalten_ist_leer(self):
        # Product ID, Marke usw. allein sind keine Werbedaten: 291 der 511 Zeilen im Muster.
        n = normalisiere(zeile(7, None, marke="X"))
        self.assertEqual((n.info["zeilen_leer"], n.info["zeilen_ohne_kosten"]), (1, 0))

    def test_zeile_mit_kennzahlen_aber_ohne_spend_ist_ohne_spend(self):
        n = normalisiere(zeile(7, None, impr=10, marke="X"))
        self.assertEqual((n.info["zeilen_leer"], n.info["zeilen_ohne_kosten"]), (0, 1))

    def test_zaehlung_geht_auf(self):
        n = normalisiere(zeile(1, 1.0), zeile(), zeile(2), zeile(3, 5))
        i = n.i
        self.assertEqual(
            i["zeilen_gesamt"],
            i["zeilen_mit_spend"]
            + n.info["zeilen_leer"]
            + n.info["zeilen_ohne_kosten"],
        )
        self.assertEqual(i["zeilen_gesamt"], 4)

    def test_kontrollsumme_der_datei_ist_die_summe_aller_spend_werte(self):
        n = normalisiere(zeile(1, 0.1), zeile(2, 0.2), zeile(3, 12), zeile(4, None))
        self.assertEqual(
            D(n.i["summe_spend_datei"]), D("12.3")
        )  # exakt, kein Float-Rest

    def test_product_id_als_text_oder_gleitkomma(self):
        n = normalisiere(zeile(1001.0, 1.0), zeile("1002", 1.0), zeile(" 1003 ", 1.0))
        self.assertEqual([r[4] for r in n.tabelle[1:]], ["1001", "1002", "1003"])

    def test_spend_ohne_product_id_wird_weitergegeben_und_gezaehlt(self):
        n = normalisiere(zeile(None, 3.5, klicks=4))
        self.assertEqual(n.tabelle[1][4], "")
        self.assertEqual(n.i["zeilen_ohne_produkt_id"], 1)
        self.assertEqual(n.i["zeilen_mit_spend"], 1)

    def test_roas_und_ad_gmv_stehen_als_info_je_zeile(self):
        n = normalisiere(zeile(1, 10.0, gmv=50.0, roas=5.0), zeile(2, 4.0))
        self.assertEqual(n.i["zeilen_info"]["2"], {"ad_gmv": "50.0", "roas_eur": "5.0"})
        self.assertEqual(n.i["zeilen_info"]["3"], {"ad_gmv": "", "roas_eur": ""})

    def test_ad_gmv_ist_plattform_umsatz_und_nicht_conversion_wert(self):
        n = normalisiere(zeile(1, 10.0, gmv=50.0))
        self.assertEqual(n.tabelle[1][9], "")  # conversion_wert
        self.assertEqual(n.tabelle[1][10], 50.0)  # plattform_umsatz

    def test_roas_euro_ist_plattform_roas_als_faktor_mit_vier_nachkommastellen(self):
        for roh, erwartet in ((6.4, "6.4000"), (16.2198, "16.2198"), (2, "2.0000")):
            with self.subTest(roh=roh):
                n = normalisiere(zeile(1, 10.0, roas=roh))
                self.assertEqual(n.tabelle[1][11], erwartet)

    def test_fehlender_roas_bleibt_leer(self):
        self.assertEqual(normalisiere(zeile(1, 10.0)).tabelle[1][11], "")

    def test_zeilennummern_ohne_verschiebung(self):
        n = normalisiere(zeile(1, 1.0), zeile(), zeile(2))
        self.assertEqual(n.info["zeilennummern"], [1, 2, 3, 4])
        self.assertEqual(len(n.info["zeilennummern"]), len(n.tabelle))

    def test_info_ist_json_tauglich(self):
        import json

        n = normalisiere(zeile(1, 1.5, gmv=3.0, roas=2.0), zeile())
        json.dumps(
            n.info
        )  # keine Decimal-Werte, damit es im Import gespeichert werden kann

    def test_datum_kommt_vom_aufrufer(self):
        n = normalisiere(zeile(1, 1.0), datum=dt.date(2026, 12, 1))
        self.assertEqual(n.tabelle[1][0], "2026-12-01")

    def test_pflichtspalte_fehlt(self):
        t = [[k for k in KOPF if k != "Ad Spend"], [1] * 27]
        with self.assertRaises(VorlagenFehler) as ctx:
            VORLAGE.normalisiere(t, DATUM)
        self.assertIn("Ad Spend", str(ctx.exception))

    def test_optionale_spalten_duerfen_fehlen(self):
        kopf = ["Product ID", "Ad Spend", "Ad Impressions (Onsite)"]
        n = N(VORLAGE.normalisiere([kopf, [1, 2.0, 30]], DATUM))
        self.assertEqual(n.tabelle[1][7:12], ["", 30, "", "", ""])

    def test_kurze_zeilen_werden_aufgefuellt(self):
        n = N(VORLAGE.normalisiere([KOPF, [1, None, None, None, None, 2.5]], DATUM))
        self.assertEqual(n.i["zeilen_mit_spend"], 1)

    def test_nicht_numerischer_spend_wird_nicht_still_ignoriert(self):
        n = normalisiere(zeile(1, "abc"))
        self.assertEqual(
            n.tabelle[1][12], "abc"
        )  # die Prüfung des Imports meldet den Fehler
        self.assertEqual(n.i["zeilen_mit_spend"], 1)

    def test_nur_kopf(self):
        n = N(VORLAGE.normalisiere([KOPF], DATUM))
        self.assertEqual((len(n.tabelle), n.i["zeilen_gesamt"]), (1, 0))

    def test_leere_tabelle(self):
        with self.assertRaises(VorlagenFehler):
            VORLAGE.normalisiere([], DATUM)


class MitDemGenerischenImportTest(TestCase):
    """Die normalisierte Tabelle läuft ohne Änderung durch die Prüfung von T-110."""

    def pruefe(self, *zeilen, basis="netto"):
        n = normalisiere(*zeilen)
        felder = schlage_ads_zuordnung_vor(n.tabelle[0])
        return n, pruefe_ads_tabelle(n.tabelle, felder, basis, None)

    def test_alle_pflichtfelder_werden_erkannt_und_es_gibt_keine_fehler(self):
        _n, erg = self.pruefe(
            zeile(1001, 12.5, 500, 40, 80.0, 6.4), zeile(1002, 3.0, 10, 2)
        )
        self.assertFalse(erg.blockiert)
        self.assertEqual([z["status"] for z in erg.zeilen], ["ok", "ok"])
        w = erg.zeilen[0]["werte"]
        self.assertEqual(
            (w["plattform"], w["kampagne"], w["item_id"]),
            ("About You", "About You Sponsored Products", "1001"),
        )
        self.assertEqual(w["datum"], DATUM)  # aus dem ISO-Text gelesen
        self.assertEqual(
            (w["kosten"], w["klicks"], w["impressionen"]), (D("12.50"), 40, 500)
        )
        self.assertNotIn("conversion_wert", w)  # kein eigener Conversion-Wert im Export
        self.assertEqual(
            (w["plattform_umsatz"], w["plattform_roas"]), (D("80.0"), D("6.4000"))
        )

    def test_ignorierte_zeilen_stehen_als_leerzeilen_mit_gleicher_zeilennummer(self):
        _n, erg = self.pruefe(zeile(1, 1.0), zeile(2), zeile(), zeile(4, 2.0))
        self.assertEqual(
            [(z["zeile"], z["status"]) for z in erg.zeilen],
            [(2, "ok"), (3, "leer"), (4, "leer"), (5, "ok")],
        )

    def test_kontrollsumme_stimmt_mit_der_datei_ueberein(self):
        n, erg = self.pruefe(
            zeile(1, 0.1, 5, 1),
            zeile(2, 0.2, 6, 2),
            zeile(3),
            zeile(),
            zeile(4, 12, 7, 3),
        )
        gueltig = [
            z["werte"] for z in erg.zeilen if z["status"] not in ("leer", "fehler")
        ]
        summen = kontrollsummen_ads(gueltig)
        self.assertEqual(D(summen["summe_kosten"]), D(n.i["summe_spend_datei"]))
        self.assertEqual(D(summen["summe_kosten_datei"]), D(n.i["summe_spend_datei"]))
        self.assertEqual(summen["zeilen_gueltig"], n.i["zeilen_mit_spend"])
        self.assertEqual(summen["summe_klicks"], 6)

    def test_nicht_numerischer_spend_wird_von_der_pruefung_gemeldet(self):
        _n, erg = self.pruefe(zeile(1, "abc"))
        self.assertEqual(erg.zeilen[0]["status"], FEHLER)

    def test_ohne_basis_blockiert_die_pruefung(self):
        n = normalisiere(zeile(1, 1.0))
        erg = pruefe_ads_tabelle(
            n.tabelle, schlage_ads_zuordnung_vor(n.tabelle[0]), None, None
        )
        self.assertTrue(erg.blockiert)


class XlsxTest(TestCase):
    """Gleiche Spalten wie die echte Datei, als synthetische Mappe aus dem Test erzeugt."""

    def test_ende_zu_ende_aus_der_xlsx(self):
        with tempfile.TemporaryDirectory() as tmp:
            pfad = Path(tmp) / "ay_sp_products-overviewaggregated_synthetisch.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            assert ws is not None
            ws.append(KOPF)
            ws.append(zeile(1001, 12.5, 500, 40, 80.0, 6.4, marke="Marke"))
            ws.append(zeile(1002))
            ws.append(zeile(1003, 0, 10, 0))
            ws.append([None] * len(KOPF))
            ws.append(zeile(1004, 3, 20, 2, 9, 3.0))
            wb.save(pfad)
            gelesen = services.lese_tabelle(pfad, "xlsx")
        self.assertTrue(VORLAGE.erkenne(gelesen))
        n = N(VORLAGE.normalisiere(gelesen, DATUM))
        erg = pruefe_ads_tabelle(
            n.tabelle, schlage_ads_zuordnung_vor(n.tabelle[0]), "netto", None
        )
        status = [z["status"] for z in erg.zeilen]
        self.assertEqual(status.count("ok"), 2)
        self.assertEqual(
            n.info["zeilen_ohne_kosten"], 1
        )  # 1003: Kennzahlen, aber Spend 0
        self.assertEqual(
            n.info["zeilen_leer"], 2
        )  # 1002 (nur Product ID) und die Leerzeile
        self.assertEqual(D(n.i["summe_spend_datei"]), D("15.5"))


class DurchDieImportstreckeTest(DjangoTestCase):
    """About You durch die echte Ads-Importstrecke (T-110, T-128), synthetische Mappe."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._upload = override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
        cls._upload.enable()

    @classmethod
    def tearDownClass(cls):
        cls._upload.disable()
        super().tearDownClass()

    def setUp(self):
        self.nutzer = get_user_model().objects.create_user("anna", password="x")
        self.kanal = Kanal.objects.create(name="About You")

    def datei(self, *zeilen, name="ay_sp_products-overviewaggregated_test.xlsx"):
        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.append(KOPF)
        for z in zeilen:
            ws.append(z)
        puffer = io.BytesIO()
        wb.save(puffer)
        return SimpleUploadedFile(name, puffer.getvalue())

    def starte(self, *zeilen, **kw):
        return starte_ads_import(
            self.datei(*zeilen), "ay.xlsx", self.kanal, self.nutzer, "netto",
            monat=dt.date(2026, 11, 1), **kw
        )  # fmt: skip

    ZEILEN = (
        zeile(1001, 12.5, 500, 40, 80.0, 6.4, marke="M"),
        zeile(1002, None, None, None, None, None, marke="M"),  # keine Kennzahlen: leer
        zeile(1003, 0, 10, 0),  # Kennzahlen, aber Spend 0
        zeile(1004, 3, 20, 2, 9, 3.0),
    )

    def test_vorlage_wird_automatisch_erkannt(self):
        imp = self.starte(*self.ZEILEN)
        self.assertEqual(imp.zuordnung["vorlage"], SCHLUESSEL)
        self.assertEqual(imp.vorlage, VORLAGE.name)
        self.assertEqual(imp.zuordnung["monat"], "2026-11-01")

    def test_vorschau_zaehlt_ignorierte_zeilen_und_kontrollsumme_stimmt(self):
        imp = self.starte(*self.ZEILEN)
        k = imp.kontrollsummen
        self.assertEqual(
            (k["zeilen_leer"], k["zeilen_ohne_kosten"], k["zeilen_gueltig"]), (1, 1, 2)
        )
        self.assertEqual(D(k["summe_kosten"]), D("15.5"))  # 12,5 + 3
        self.assertEqual(D(k["summe_kosten_datei"]), D("15.5"))
        self.assertEqual((k["summe_klicks"], k["summe_impressionen"]), (42, 520))
        self.assertEqual(
            (k["erster_tag"], k["letzter_tag"]), ("2026-11-01", "2026-11-01")
        )

    def test_kontrollsumme_stimmt_unabhaengig_von_der_zuordnung(self):
        # Ohne jede Item-Zuordnung (kein SKU-Mapping) zählen trotzdem alle Kosten.
        imp = self.starte(*self.ZEILEN)
        self.assertEqual(ItemZuordnung.objects.count(), 0)
        self.assertEqual(D(imp.kontrollsummen["summe_kosten"]), D("15.5"))

    def test_zeilennummern_der_vorschau_sind_die_dateizeilen(self):
        imp = self.starte(*self.ZEILEN)
        nummern = list(imp.vorschau_zeilen.values_list("zeile_nr", flat=True))
        self.assertEqual(
            [n for n in nummern if n], [2, 3, 4, 5]
        )  # Zeile 0 ist der Kopf

    def test_uebernahme_schreibt_kostensaetze_je_product_id(self):
        imp = self.starte(*self.ZEILEN)
        services.uebernehme(imp)
        saetze = {s.item_id: s for s in AdsKostensatz.objects.filter(import_lauf=imp)}
        self.assertEqual(sorted(saetze), ["1001", "1004"])
        s = saetze["1001"]
        self.assertEqual(
            (s.datum, s.plattform, s.kampagne, s.konto),
            (dt.date(2026, 11, 1), "About You", "About You Sponsored Products", ""),
        )
        self.assertEqual(
            (s.kosten_netto, s.klicks, s.impressionen), (D("12.50"), 40, 500)
        )
        self.assertIsNone(
            s.conversion_wert
        )  # Ad GMV ist Info der Plattform, kein Conversion-Wert
        self.assertEqual(s.plattform_umsatz, D("80"))
        self.assertEqual(s.plattform_roas, D("6.4"))

    def test_abstimmung_gegen_die_quelldatei_ist_sauber(self):
        imp = self.starte(*self.ZEILEN)
        services.uebernehme(imp)
        self.assertEqual(stimme_ab_ads(imp), [])

    def test_dieselbe_datei_zweimal_ist_eine_dublette(self):
        services.uebernehme(self.starte(*self.ZEILEN))
        with self.assertRaises(ImportFehler):
            services.uebernehme(self.starte(*self.ZEILEN))
        self.assertEqual(AdsKostensatz.objects.count(), 2)  # nichts doppelt

    def test_anderer_monat_anderes_datum(self):
        imp = starte_ads_import(
            self.datei(*self.ZEILEN), "ay.xlsx", self.kanal, self.nutzer, "netto",
            monat=dt.date(2026, 12, 1),
        )  # fmt: skip
        self.assertEqual(imp.kontrollsummen["erster_tag"], "2026-12-01")
