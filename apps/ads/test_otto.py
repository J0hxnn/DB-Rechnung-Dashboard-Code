"""Otto Product Ads (T-125): synthetische Mini-Dateien, nie das echte Muster."""

import io
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.imports import services
from apps.imports.formate import lese_csv_text
from apps.imports.models import Artikel, Import, Kanal

from .importieren import starte_ads_import
from .itemzuordnung import sku_liste
from .models import AdsKostensatz, ItemSkus
from .vorlagen import VORLAGEN, erkenne_vorlage
from .vorlagen import otto_product_ads as otto

KOPFZEILE = (
    "Kampagnentyp & -name;Artikelnummer;SKU;Detailreport;Aktuelles Gebotsintervall;Ausgaben;CPC;"
    "Empfohlenes Gebotsintervall;Impressionen;Klicks;CTR;Add2Wishlist;Add2Basket;"
    "Abgeschickte Warenkörbe;Verkäufe;Umsatz;Neukunden;ROAS;KUR;CPO;CVR"
)


def zeile(
    kampagne, artikel, skus, ausgaben="", impressionen="", klicks="", umsatz="", roas=""
):
    """Eine Otto-Zeile mit 21 Spalten (nur die genutzten gefüllt)."""
    zellen = [""] * 21
    zellen[0], zellen[1], zellen[2] = kampagne, artikel, skus
    zellen[5], zellen[8], zellen[9], zellen[15], zellen[17] = (
        ausgaben,
        impressionen,
        klicks,
        umsatz,
        roas,
    )
    return ";".join(f'"{z}"' if ("," in z or "&" in z) else z for z in zellen)


MUSTER = "\n".join(
    [
        "# Bitte beachten Sie: der Export der Daten auf dieser Seite beinhaltet maximal 30.000 Zeilen.",
        "",
        KOPFZEILE,
        zeile("AAS_Top Seller", "OT-1", "SK-1, SK-2, SK-3", "11,04 €", "8424", "28"),
        zeile(
            "AAS_Top Seller",
            "OT-2",
            "SK-4, SK-5",
            "5,82 €",
            "4579",
            "16",
            "73,80 €",
            "1621,98 %",
        ),
        zeile("AAS_Launch", "OT-1", "SK-1, SK-2, SK-3", "3,79 €", "3429", "13"),
        zeile("AAS_Launch", "OT-3", "SK-6", ""),
        zeile("AAS_Launch", "OT-4", "SK-7", "0,00 €"),
        "",
    ]
)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class Basis(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.nutzer = get_user_model().objects.create_user("u", password="x")
        cls.kanal = Kanal.objects.create(name="Otto")

    def starte(self, text=MUSTER, name="Otto_Ads_artikel.csv", **kw):
        kw.setdefault("monat", date(2026, 11, 1))
        return starte_ads_import(
            io.BytesIO(text.encode("utf-8-sig")),
            name,
            self.kanal,
            self.nutzer,
            "netto",
            **kw,
        )


class Erkennen(SimpleTestCase):
    def tabelle(self, text=MUSTER):
        return lese_csv_text(text)

    def test_vorlage_ist_registriert_und_wird_erkannt(self):
        self.assertIn("otto_product_ads", VORLAGEN)
        self.assertIs(erkenne_vorlage(self.tabelle()), otto.VORLAGE)

    def test_andere_dateien_werden_nicht_erkannt(self):
        self.assertIsNone(
            erkenne_vorlage([["Datum", "Plattform", "Kampagne", "Kosten"]])
        )
        self.assertIsNone(erkenne_vorlage([["Artikelnummer", "Menge"]]))
        self.assertIsNone(erkenne_vorlage([]))

    def test_kopf_ohne_kommentarzeile_wird_auch_erkannt(self):
        self.assertTrue(otto.erkenne([KOPFZEILE.split(";")]))

    def test_semikolon_trotz_kommentarzeile(self):
        t = self.tabelle()
        self.assertEqual(t[0][0][:6], "# Bitt")
        self.assertEqual(t[1], [])
        self.assertEqual(len(t[2]), 21)


class Normalisieren(SimpleTestCase):
    def normalisiert(self, text=MUSTER, tag=date(2026, 11, 1)):
        return otto.normalisiere_otto(lese_csv_text(text), tag)

    def test_kopf_und_zeilen_im_generischen_format(self):
        tabelle, _ = self.normalisiert()
        self.assertEqual(tabelle[0], otto.KOPF)
        self.assertEqual(len(tabelle), 4)  # Kopf + 3 Zeilen mit Ausgaben
        erste = dict(zip(tabelle[0], tabelle[1], strict=True))
        self.assertEqual(
            (erste["datum"], erste["plattform"], erste["konto"]),
            ("2026-11-01", "Otto", ""),
        )
        self.assertEqual(erste["kampagne"], "AAS_Top Seller")
        self.assertEqual(erste["item_id"], "OT-1")
        self.assertEqual(erste["sku_liste"], "SK-1, SK-2, SK-3")
        self.assertEqual((erste["impressionen"], erste["klicks"]), ("8424", "28"))
        self.assertEqual(erste["kosten"], "11,04 €")

    def test_zeilen_ohne_ausgaben_werden_ignoriert_und_gezaehlt(self):
        _, info = self.normalisiert()
        self.assertEqual(info["zeilen_ohne_kosten"], 2)  # leer und 0,00 €
        self.assertEqual(info["zeilen_leer"], 0)
        self.assertEqual(info["info"], {"zeilen_gesamt": 5, "zeilen_mit_ausgaben": 3})

    def test_leerzeilen_im_datenteil_werden_gezaehlt(self):
        text = MUSTER.replace(zeile("AAS_Launch", "OT-3", "SK-6", ""), "")
        tabelle, info = self.normalisiert(text)
        self.assertEqual((info["zeilen_leer"], info["zeilen_ohne_kosten"]), (1, 1))
        self.assertEqual(len(tabelle), 4)

    def test_zeilennummern_zeigen_die_zeile_der_datei(self):
        _, info = self.normalisiert()
        self.assertEqual(info["zeilennummern"], [3, 4, 5, 6])  # Kopf in Zeile 3

    def test_umsatz_und_roas_als_info(self):
        tabelle, _ = self.normalisiert()
        zweite = dict(zip(tabelle[0], tabelle[2], strict=True))
        self.assertEqual(zweite["plattform_umsatz"], "73,80 €")
        self.assertEqual(zweite["plattform_roas"], "16.2198")  # 1621,98 % als Faktor

    def test_roas_faktor(self):
        self.assertEqual(otto._roas_faktor("441,92 %"), "4.4192")
        self.assertEqual(otto._roas_faktor("1.234,50 %"), "12.3450")
        self.assertEqual(otto._roas_faktor(""), "")
        self.assertEqual(otto._roas_faktor("abc %"), "abc %")
        self.assertEqual(otto._roas_faktor("3,5"), "3,5")

    def test_keine_warnung_unter_30000_zeilen(self):
        self.assertEqual(self.normalisiert()[1]["warnungen"], [])

    def test_ab_30000_zeilen_warnung_export_evtl_abgeschnitten(self):
        kopf = KOPFZEILE.split(";")
        zeilen = [["# Kommentar"], [], kopf] + [
            ["K", f"A{i}", "S", "", "", "1,00 €"] + [""] * 15 for i in range(30000)
        ]
        _, info = otto.normalisiere_otto(zeilen, date(2026, 11, 1))
        self.assertEqual(len(info["warnungen"]), 1)
        self.assertIn("Export evtl. abgeschnitten", info["warnungen"][0])
        zeilen.pop()
        _, info = otto.normalisiere_otto(zeilen, date(2026, 11, 1))
        self.assertEqual(info["warnungen"], [])  # 29.999 Zeilen

    def test_ungueltige_ausgaben_werden_nicht_stillschweigend_ignoriert(self):
        text = MUSTER.replace("11,04 €", "viel")
        tabelle, info = self.normalisiert(text)
        self.assertEqual(info["zeilen_ohne_kosten"], 2)
        self.assertEqual(
            tabelle[1][-1], "viel"
        )  # kommt in die Prüfung und wird dort gemeldet

    def test_fehlender_kopf(self):
        with self.assertRaises(ValueError):
            otto.normalisiere_otto([["a", "b"]], date(2026, 11, 1))

    def test_spalten_in_anderer_reihenfolge(self):
        kopf = ["Ausgaben", "Artikelnummer", "Kampagnentyp & -name", "SKU", "Klicks"]
        t = [kopf, ["2,00 €", "OT-9", "Kamp", "S1,S2", "4"]]
        tabelle, _ = otto.normalisiere_otto(t, date(2026, 11, 1))
        zeile = dict(zip(tabelle[0], tabelle[1], strict=True))
        self.assertEqual(
            (zeile["kosten"], zeile["item_id"], zeile["kampagne"], zeile["klicks"]),
            ("2,00 €", "OT-9", "Kamp", "4"),
        )


class Importieren(Basis):
    def test_auto_erkannt_und_geprueft(self):
        imp = self.starte()
        self.assertEqual(imp.vorlage, "Otto Product Ads")
        self.assertEqual(imp.zuordnung["vorlage"], "otto_product_ads")
        self.assertEqual(imp.zeilen_fehler, 0)
        # Kommentar-/Leerzeile übersprungen, „x,xx €“ als Decimal
        self.assertEqual(Decimal(imp.kontrollsummen["summe_kosten"]), Decimal("20.65"))

    def test_kontrollsumme_ausgaben_gleich_datei(self):
        imp = self.starte()
        k = imp.kontrollsummen
        self.assertEqual(
            Decimal(k["summe_kosten_datei"]), Decimal("20.65")
        )  # 11,04 + 5,82 + 3,79
        self.assertEqual(k["zeilen_ohne_kosten"], 2)
        self.assertEqual(k["summe_klicks"], 57)
        self.assertEqual(k["summe_impressionen"], 16432)
        self.assertEqual(services.stimme_ab(imp), [])

    def test_ignorierte_zeilen_stehen_als_hinweis_in_der_vorschau(self):
        imp = self.starte()
        datei = imp.vorschau_zeilen.get(zeile_nr=0)
        self.assertIn("2 Zeilen ohne Kosten ignoriert", datei.meldungen[0]["text"])

    def test_warnung_export_evtl_abgeschnitten_in_der_vorschau(self):
        with mock.patch.object(otto, "MAX_ZEILEN", 5):
            imp = self.starte()
        texte = " ".join(
            m["text"] for m in imp.vorschau_zeilen.get(zeile_nr=0).meldungen
        )
        self.assertIn("Export evtl. abgeschnitten", texte)
        self.assertEqual(imp.zeilen_fehler, 0)
        self.assertEqual(services.uebernehme(imp), 3)  # Warnung blockiert nicht

    def test_artikelnummer_mit_mehreren_kampagnen_ist_keine_dublette(self):
        imp = self.starte()
        dubletten = [
            z
            for z in imp.vorschau_zeilen.all()
            for m in z.meldungen
            if m["kategorie"] == "dublette"
        ]
        self.assertEqual(dubletten, [])  # OT-1 steht in zwei Kampagnen

    def test_gleiche_kampagne_und_artikel_zweimal_ist_eine_dublette(self):
        text = MUSTER.replace(
            zeile("AAS_Launch", "OT-3", "SK-6", ""),
            zeile("AAS_Top Seller", "OT-1", "SK-1", "1,00 €"),
        )
        imp = self.starte(text)
        kategorien = [
            m["kategorie"] for z in imp.vorschau_zeilen.all() for m in z.meldungen
        ]
        self.assertIn("dublette", kategorien)

    def test_item_mit_sku_liste_ist_zugeordnet_ohne_hinweis(self):
        imp = self.starte()
        kategorien = [
            m["kategorie"] for z in imp.vorschau_zeilen.all() for m in z.meldungen
        ]
        self.assertNotIn("stammdaten", kategorien)

    def test_uebernahme_speichert_kosten_info_felder_und_sku_listen(self):
        imp = self.starte()
        self.assertEqual(services.uebernehme(imp), 3)
        saetze = {(s.kampagne, s.item_id): s for s in AdsKostensatz.objects.all()}
        s = saetze[("AAS_Top Seller", "OT-2")]
        self.assertEqual(
            (s.plattform, s.konto, s.datum, s.kosten_netto, s.klicks, s.impressionen),
            ("Otto", "", date(2026, 11, 1), Decimal("5.82"), 16, 4579),
        )
        self.assertEqual(
            (s.plattform_umsatz, s.plattform_roas),
            (Decimal("73.80"), Decimal("16.2198")),
        )
        self.assertIsNone(saetze[("AAS_Top Seller", "OT-1")].plattform_umsatz)
        self.assertEqual(sum(x.kosten_netto for x in saetze.values()), Decimal("20.65"))
        imp.refresh_from_db()
        self.assertEqual(services.stimme_ab(imp), [])

    def test_item_skus_und_leser(self):
        services.uebernehme(self.starte())
        self.assertEqual(
            ItemSkus.objects.count(), 2
        )  # OT-1 und OT-2 (nur Zeilen mit Ausgaben)
        eintrag = ItemSkus.objects.get(marktplatz_id="OT-1")
        self.assertEqual(
            (eintrag.plattform, eintrag.skus), ("Otto", ["SK-1", "SK-2", "SK-3"])
        )
        self.assertEqual(sku_liste("Otto", "OT-1"), ["SK-1", "SK-2", "SK-3"])
        self.assertEqual(sku_liste("Otto", "OT-2"), ["SK-4", "SK-5"])
        self.assertEqual(sku_liste("Otto", "OT-9"), [])
        self.assertEqual(sku_liste("About You", "OT-1"), [])

    def test_vorschau_schreibt_keine_sku_listen(self):
        self.starte()
        self.assertEqual(ItemSkus.objects.count(), 0)
        self.assertEqual(AdsKostensatz.objects.count(), 0)

    def test_neue_nennung_ueberschreibt_die_liste_eintrag_bleibt_einmalig(self):
        services.uebernehme(self.starte())
        neu = (
            MUSTER.replace("SK-1, SK-2, SK-3", "SK-1, SK-3, SK-9")
            .replace("11,04", "12,04")
            .replace("3,79", "4,79")
        )
        imp = self.starte(neu, monat=date(2026, 12, 1))
        services.uebernehme(imp)
        self.assertEqual(ItemSkus.objects.filter(marktplatz_id="OT-1").count(), 1)
        self.assertEqual(sku_liste("Otto", "OT-1"), ["SK-1", "SK-3", "SK-9"])

    def test_ruecknahme_laesst_die_sku_liste_stehen(self):
        imp = self.starte()
        services.uebernehme(imp)
        imp.refresh_from_db()
        services.nimm_zurueck(imp, nutzer=self.nutzer)
        self.assertEqual(AdsKostensatz.objects.count(), 0)
        self.assertEqual(sku_liste("Otto", "OT-1"), ["SK-1", "SK-2", "SK-3"])

    def test_sku_liste_wird_dedupliziert_und_sortiert(self):
        text = MUSTER.replace("SK-1, SK-2, SK-3", "SK-3, SK-1 ,SK-1").replace(
            "11,04", "12,04"
        )
        services.uebernehme(self.starte(text))
        self.assertEqual(sku_liste("Otto", "OT-1"), ["SK-1", "SK-3"])

    def test_monat_wird_das_kostendatum(self):
        services.uebernehme(self.starte(monat=date(2026, 10, 1)))
        self.assertEqual(
            {s.datum for s in AdsKostensatz.objects.all()}, {date(2026, 10, 1)}
        )

    def test_ohne_monat_klare_meldung(self):
        with self.assertRaisesRegex(services.ImportFehler, "Kalendermonat"):
            self.starte(monat=None)

    def test_bei_uebernahme_ohne_ausgaben_nichts_zu_importieren(self):
        text = "\n".join(MUSTER.splitlines()[:3])
        imp = self.starte(text)
        self.assertEqual(imp.kontrollsummen["zeilen_gueltig"], 0)
        self.assertEqual(services.uebernehme(imp), 0)

    def test_fehlerhafte_zahlen_werden_mit_dateizeile_gemeldet(self):
        imp = self.starte(MUSTER.replace("8424", "viele"))
        fehler = imp.vorschau_zeilen.get(status="fehler")
        self.assertEqual(
            fehler.zeile_nr, 4
        )  # Zeile 4 der Datei (Kommentar, Leerzeile, Kopf, Daten)
        self.assertIn("viele", fehler.meldungen[0]["text"])
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(imp)

    def test_kommas_in_zahlen_und_leerzeichen_vor_euro(self):
        text = MUSTER.replace("11,04 €", "1.234,56 €")
        imp = self.starte(text)
        self.assertEqual(
            Decimal(imp.kontrollsummen["summe_kosten"]), Decimal("1244.17")
        )

    def test_datei_zweimal_hochladen_wird_erkannt(self):
        services.uebernehme(self.starte())
        zweite = self.starte()
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(zweite)

    def test_anderer_export_im_selben_monat_ersetzen(self):
        services.uebernehme(self.starte())
        neu = self.starte(MUSTER + "\n", name="zweiter.csv")
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(neu)
        services.uebernehme(neu, modus=services.ERSETZEN)
        self.assertEqual(AdsKostensatz.objects.count(), 3)
        self.assertEqual(
            sum(s.kosten_netto for s in AdsKostensatz.objects.all()), Decimal("20.65")
        )

    def test_bom_und_windows_zeilenenden(self):
        text = MUSTER.replace("\n", "\r\n")
        imp = self.starte(text)
        self.assertEqual(imp.vorlage, "Otto Product Ads")
        self.assertEqual(Decimal(imp.kontrollsummen["summe_kosten"]), Decimal("20.65"))


class Oberflaeche(Basis):
    def setUp(self):
        self.client.force_login(self.nutzer)
        Artikel.objects.create(artikelnummer="SK-1", bezeichnung="x")

    def test_upload_mit_vorlage_otto_ueber_das_formular(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        r = self.client.get(reverse("ads:hochladen"))
        self.assertContains(r, "Otto Product Ads (Artikel-Export)")
        r = self.client.post(
            reverse("ads:hochladen"),
            {
                "datei": SimpleUploadedFile(
                    "Otto_artikel.csv", MUSTER.encode("utf-8-sig")
                ),
                "kanal": self.kanal.pk,
                "kosten_basis": "netto",
                "monat": "2026-11",
                "vorlage": "otto_product_ads",
            },
        )
        imp = Import.objects.get()
        self.assertRedirects(r, reverse("imports:vorschau", args=[imp.pk]))
        seite = self.client.get(reverse("imports:vorschau", args=[imp.pk]))
        self.assertContains(seite, "AAS_Top Seller")
        self.assertContains(seite, "ohne Kosten ignoriert")
        self.assertContains(seite, "20.65")
