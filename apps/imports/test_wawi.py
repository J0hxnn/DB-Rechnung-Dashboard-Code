"""WaWi-Import-Vorlage (T-098/T-100): ausschließlich synthetische Daten."""

import io
import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from openpyxl import Workbook

from . import services
from .models import Artikel, Datenzeile, Import, Kanal, Periode
from .wawi import (
    KOPF_STANDARD,
    RETOUREN,
    VORGAENGE,
    erkenne_wawi,
    kanal_aus_kennung,
    zu_standardtabelle,
)

D = Decimal
KOPF_V = [
    "Ist Gesperrt", "Adressnummer", "Auftragsnummer", "Belegnummer", "Art des Vorganges (B2B, D2C)",
    "Vorgangsbezeichnung", "Lieferdatum", "Artikelnummer", "Artikel->Barcode", "Menge",
    "Liefermenge", "Einzelpreis", "Saisonjahr", "Saison (SS, FW)", "Vorgangsart",
]  # fmt: skip
KOPF_R = [
    "Rabatt (in %)", "Ist Gesperrt", "Adressnummer", "Auftragsnummer", "Belegnummer", "Datum",
    "Artikelnummer", "Artikel->Barcode", "Menge", "Liefermenge", "Einzelpreis", "Saisonjahr",
    "Saison (SS, FW)", "Vorgangsart",
]  # fmt: skip


def vz(
    auftrag="a1b2c3d4",
    beleg="1000001",
    art="B2C_Avocado",
    datum="2026-01-05",
    artikel="000027_8058_C9792",
    menge="1",
    liefer="1",
    preis="19,99",
    adresse="K-123",
):
    return [None, adresse, auftrag, beleg, art, "BC1", datum, artikel, None, menge, liefer, preis, None, None, "Shopbestellung"]  # fmt: skip


def rz(
    auftrag="a1b2c3d4",
    beleg="RET_1000009",
    datum="2026-01-20",
    artikel="000027_8058_C9792",
    menge=1,
):
    return [None, None, "K-123", auftrag, beleg, datum, artikel, None, menge, None, "", None, None, "Retoure"]  # fmt: skip


class ErkennenTest(TestCase):
    def test_vorgaenge_und_retouren_werden_am_kopf_erkannt(self):
        self.assertEqual(erkenne_wawi(KOPF_V), VORGAENGE)
        self.assertEqual(erkenne_wawi(KOPF_R), RETOUREN)

    def test_andere_dateien_werden_nicht_erkannt(self):
        self.assertIsNone(erkenne_wawi(["Bestellnummer", "Datum", "Betrag"]))
        self.assertIsNone(erkenne_wawi(["Datum", "Plattform", "Kampagne", "Kosten"]))
        self.assertIsNone(zu_standardtabelle([]))
        self.assertIsNone(zu_standardtabelle([["a", "b"], [1, 2]]))

    def test_kopf_mit_zusatzspalten_und_langem_titel_der_excel_wird_erkannt(self):
        kopf = [
            "Kostensätze (alle Beträge netto)",
            *KOPF_V[1:],
            "Menge_Retouren",
            "SUMME",
        ]
        self.assertEqual(erkenne_wawi(kopf), VORGAENGE)

    def test_kanalkennungen(self):
        faelle = {
            "B2C_Avocado": "Avocado Store", "b2c_shopify": "Shopify", "TB_AY_B2C_DE": "About You",
            "TB_AY_B2C_BENL": "About You", "TB_OT_B2C": "Otto", "TB_LM_B2C_DE": "Limango",
            "TB_GL_B2C_CH": "Galeria", "TB_BO_B2C_NL": "Bol", " TB_BO_B2C_BE ": "Bol",
        }  # fmt: skip
        for kennung, name in faelle.items():
            self.assertEqual(kanal_aus_kennung(kennung), name, kennung)
        for unbekannt in ("B2B", "", None, "Shopbestellung", "TB_XX_B2C"):
            self.assertIsNone(kanal_aus_kennung(unbekannt))


class UmformenVorgaengeTest(TestCase):
    def umgeformt(self, *zeilen):
        erg = zu_standardtabelle([KOPF_V, *zeilen])
        assert erg is not None and erg.art == VORGAENGE
        self.assertEqual(erg.tabelle[0], KOPF_STANDARD)
        return erg.tabelle[1:]

    def test_auftrag_beleg_kanal_betrag_brutto_menge(self):
        (z,) = self.umgeformt(vz(liefer="2", preis="19,99"))
        self.assertEqual(
            z, ["a1b2c3d4", "1000001", "2026-01-05", "Avocado Store", "000027_8058_C9792", "39.98", "brutto", "0.19", "2"]
        )  # fmt: skip

    def test_versandartikel_1000_zaehlt_im_betrag_nicht_in_der_menge(self):
        # Der Versanderlös (Artikel 1000) zählt in jedem Monat im Umsatz mit, aber nicht in der Menge.
        a, b, c, d = self.umgeformt(
            vz(artikel=1000, preis="4,90", liefer="1"),
            vz(artikel="1000", preis=4.9, liefer=2),
            vz(artikel="10001", preis="4,90", liefer="1"),
            vz(artikel="1000", preis="", liefer="1"),  # Preis leer: Betrag 0
        )
        self.assertEqual((a[4], a[5], a[8]), ("1000", "4.90", "0"))
        self.assertEqual((b[5], b[8]), ("9.80", "0"))
        self.assertEqual((c[5], c[8]), ("4.90", "1"))
        self.assertEqual((d[5], d[8]), ("0.00", "0"))

    def test_adressnummer_wird_nicht_uebernommen(self):
        (z,) = self.umgeformt(vz(adresse="K-SEHR-GEHEIM"))
        self.assertNotIn("K-SEHR-GEHEIM", [str(c) for c in z])

    def test_gemischte_typen(self):
        zeilen = self.umgeformt(
            vz(beleg=1000002, auftrag=2608554.0, artikel=1000, menge=3, liefer=3, preis=4.5),  # Zahlen
            vz(datum=datetime(2026, 1, 6, 0, 0), preis="1.234,50", liefer="1"),  # datetime, Tausenderpunkt
            vz(datum=46028, artikel=" 000027_8058_C9793 "),  # Excel-Seriendatum, Leerraum
            vz(preis=19.99, liefer="2"),  # Gleitkommazelle aus Excel
        )  # fmt: skip
        self.assertEqual(zeilen[0][:2], ["2608554", "1000002"])
        self.assertEqual(
            (zeilen[0][4], zeilen[0][5], zeilen[0][8]),
            ("1000", "13.50", "0"),  # Versand zählt mit
        )
        self.assertEqual((zeilen[1][2], zeilen[1][5]), ("2026-01-06", "1234.50"))
        self.assertEqual(
            (zeilen[2][2], zeilen[2][4]), ("2026-01-06", "000027_8058_C9793")
        )
        self.assertEqual(zeilen[3][5], "39.98")  # 19.99 * 2 exakt, kein Gleitkomma-Rest

    def test_leerer_preis_und_leere_liefermenge_zaehlen_null(self):
        a, b, c = self.umgeformt(
            vz(preis=""), vz(preis=None), vz(liefer=None, preis="9,99")
        )
        self.assertEqual((a[5], b[5]), ("0.00", "0.00"))
        self.assertEqual((c[5], c[8]), ("0.00", "0"))

    def test_unbekannter_kanal_und_ungueltiges_bleiben_fuer_die_pruefung_stehen(self):
        (z,) = self.umgeformt(vz(art="TB_XX_B2C", datum="gestern", preis="zwölf"))
        self.assertEqual(z[3], "TB_XX_B2C")
        self.assertEqual(z[2], "gestern")
        self.assertEqual(z[5], "zwölf")

    def test_kanal_ersatzweise_aus_vorgangsart(self):
        kopf = [k for k in KOPF_V if not k.startswith("Art des")]
        z = list(vz())
        del z[4]
        z[-1] = "TB_OT_B2C"
        erg = zu_standardtabelle([kopf, z])
        assert erg is not None
        self.assertEqual(erg.tabelle[1][3], "Otto")

    def test_leerzeile_bleibt_leerzeile_und_zeilen_bleiben_in_ordnung(self):
        tab = self.umgeformt(vz(beleg="1"), [None] * 15, vz(beleg="3"))
        self.assertEqual([z[1] for z in tab], ["1", "", "3"])
        self.assertTrue(all(c == "" for c in tab[1]))

    def test_kurze_zeile_wird_aufgefuellt(self):
        (z,) = self.umgeformt(vz()[:8])
        self.assertEqual(
            (z[0], z[4], z[5], z[8]), ("a1b2c3d4", "000027_8058_C9792", "0.00", "0")
        )


class UmformenRetourenTest(TestCase):
    def test_retoure_ist_negative_menge_ohne_betrag_und_ohne_kanal(self):
        erg = zu_standardtabelle([KOPF_R, rz(menge=2)])
        assert erg is not None and erg.art == RETOUREN
        self.assertEqual(
            erg.tabelle[1], ["a1b2c3d4", "RET_1000009", "2026-01-20", "", "000027_8058_C9792", "0.00", "brutto", "0.19", "-2"]
        )  # fmt: skip

    def test_menge_null_und_text(self):
        erg = zu_standardtabelle([KOPF_R, rz(menge=0), rz(menge="3"), rz(menge="x")])
        assert erg is not None
        self.assertEqual([z[8] for z in erg.tabelle[1:]], ["0", "-3", "x"])


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class ImportBasis(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.nutzer = get_user_model().objects.create_user("u", password="x")
        cls.wawi = Kanal.objects.create(name="Warenwirtschaft")
        for name in ("Avocado Store", "Shopify", "About You"):
            Kanal.objects.create(name=name)
        cls.periode = Periode.objects.create(
            jahr=2026, monat=1, beginn="2026-01-01", ende="2026-01-31"
        )
        for nr in ("000027_8058_C9792", "000027_8058_C9793", "1000"):
            Artikel.objects.create(artikelnummer=nr, bezeichnung=nr)

    def csv(self, kopf, zeilen):
        def zelle(c):
            return "" if c is None else str(c)

        return "\n".join(";".join(zelle(c) for c in z) for z in [kopf, *zeilen]) + "\n"

    def starte(self, text, name="wawi.csv", kanal=None):
        return services.starte_import(
            io.BytesIO(text.encode()),
            name,
            self.periode,
            kanal or self.wawi,
            self.nutzer,
        )


class DurchDieImportStreckeTest(ImportBasis):
    def test_vorgaenge_csv_wird_ohne_zuordnung_erkannt_und_uebernommen(self):
        text = self.csv(
            KOPF_V,
            [
                vz(auftrag="aaaa0001", beleg="1000001", art="B2C_Avocado", liefer="2", preis="19,99"),
                vz(auftrag="bbbb0002", beleg="1000002", art="B2C_SHOPIFY", artikel="000027_8058_C9793", preis="10,00"),
                vz(auftrag="cccc0003", beleg="1000003", art="TB_AY_B2C_DE", artikel="1000", liefer="1", preis=""),
            ],
        )  # fmt: skip
        imp = self.starte(text)
        self.assertEqual(
            (imp.zeilen_ok, imp.zeilen_warnung, imp.zeilen_fehler), (3, 0, 0)
        )
        self.assertEqual(
            D(imp.kontrollsummen["summe_betrag"]), D("49.98")
        )  # Summe brutto laut Datei
        self.assertEqual(services.uebernehme(imp), 3)
        z = {
            x.bestellnummer: x
            for x in Datenzeile.objects.select_related("kanal", "artikel")
        }
        self.assertEqual(z["aaaa0001"].kanal.name, "Avocado Store")
        self.assertEqual(z["bbbb0002"].kanal.name, "Shopify")
        self.assertEqual(z["cccc0003"].kanal.name, "About You")
        self.assertEqual(
            (z["aaaa0001"].position, z["aaaa0001"].betrag), ("1000001", D("39.98"))
        )
        self.assertEqual(
            (z["aaaa0001"].basis, z["aaaa0001"].steuersatz, z["aaaa0001"].menge),
            ("brutto", D("0.19"), D(2)),
        )
        self.assertEqual(z["cccc0003"].artikel.artikelnummer, "1000")
        self.assertEqual((z["cccc0003"].betrag, z["cccc0003"].menge), (D("0.00"), D(0)))
        self.assertEqual(
            Datenzeile.objects.filter(bestellnummer__contains="K-123").count(), 0
        )  # keine Adressnummer

    def test_xlsx_mit_gemischten_zellentypen(self):
        wb = Workbook()
        ws = wb.active
        ws.append(KOPF_V)
        ws.append(
            vz(
                beleg=1000001,
                auftrag=2608554.0,
                menge=1,
                liefer=1,
                preis=19.99,
                datum=datetime(2026, 1, 5),
            )
        )
        ws.append(
            vz(beleg="1000002", datum=46028, preis="9,99", artikel="000027_8058_C9793")
        )
        puffer = io.BytesIO()
        wb.save(puffer)
        puffer.seek(0)
        imp = services.starte_import(
            puffer, "wawi.xlsx", self.periode, self.wawi, self.nutzer
        )
        self.assertEqual((imp.zeilen_ok, imp.zeilen_fehler), (2, 0))
        self.assertEqual(D(imp.kontrollsummen["summe_betrag"]), D("29.98"))
        services.uebernehme(imp)
        self.assertEqual(
            sorted(Datenzeile.objects.values_list("bestellnummer", "position")),
            [("2608554", "1000001"), ("a1b2c3d4", "1000002")],
        )

    def test_retouren_werden_negative_mengen_mit_kanal_des_imports(self):
        imp = self.starte(
            self.csv(
                KOPF_R,
                [
                    rz(menge=2),
                    rz(beleg="RET_1000010", artikel="000027_8058_C9793", menge=1),
                ],
            ),
            "ret.csv",
        )
        self.assertEqual((imp.zeilen_ok, imp.zeilen_fehler), (2, 0))
        services.uebernehme(imp)
        zeilen = list(Datenzeile.objects.select_related("kanal").order_by("zeile_nr"))
        self.assertEqual([z.menge for z in zeilen], [D(-2), D(-1)])
        self.assertEqual({z.kanal.name for z in zeilen}, {"Warenwirtschaft"})
        self.assertEqual({z.betrag for z in zeilen}, {D("0.00")})
        self.assertEqual(zeilen[0].position, "RET_1000009")

    def test_unbekannter_kanal_und_fehlerhafte_zeile_nennen_die_quellzeile(self):
        text = self.csv(
            KOPF_V,
            [vz(), vz(art="TB_XX_B2C", beleg="2"), vz(beleg="3", datum="kein Datum")],
        )
        imp = self.starte(text)
        self.assertEqual(imp.zeilen_fehler, 2)
        nummern = {z.zeile_nr for z in imp.vorschau_zeilen.filter(status="fehler")}
        self.assertEqual(nummern, {3, 4})  # Kopfzeile = Zeile 1
        with self.assertRaises(services.ImportFehler):
            services.uebernehme(imp)

    def test_zweiter_import_derselben_datei_erzeugt_keine_dubletten(self):
        text = self.csv(KOPF_V, [vz()])
        erster = self.starte(text)
        services.uebernehme(erster)
        zweiter = self.starte(text)
        with self.assertRaisesMessage(services.ImportFehler, "bereits übernommen"):
            services.uebernehme(zweiter)
        self.assertEqual(Datenzeile.objects.count(), 1)

    def test_neu_pruefen_liest_die_gespeicherte_datei_ebenfalls_als_wawi(self):
        imp = self.starte(self.csv(KOPF_V, [vz(artikel="000027_8058_C9793")]))
        services.neu_pruefen(imp)
        imp.refresh_from_db()
        self.assertEqual((imp.zeilen_ok, imp.zeilen_fehler), (1, 0))

    def test_rucknahme(self):
        imp = self.starte(self.csv(KOPF_V, [vz()]))
        services.uebernehme(imp)
        services.nimm_zurueck(imp, self.nutzer, "Test")
        self.assertEqual(Datenzeile.objects.count(), 0)
        self.assertEqual(
            Import.objects.get(pk=imp.pk).status, Import.Status.ZURUECKGENOMMEN
        )


class EingabenTest(ImportBasis):
    """Eingabewerte der Excel-Kette aus Verkaufs- und Retourenzeilen (synthetisch)."""

    def lade(self, verkaeufe, retouren):
        iv = self.starte(self.csv(KOPF_V, verkaeufe), "v.csv")
        services.lege_stammdaten_an(iv)
        services.uebernehme(iv)
        ir = self.starte(self.csv(KOPF_R, retouren), "r.csv")
        services.lege_stammdaten_an(ir)
        services.uebernehme(ir, services.HINZUFUEGEN)
        return iv, ir

    def test_retourenmenge_je_zeile_mit_komma_auftraegen(self):
        from .wawi_eingaben import auftragsnummern, eingaben, ist_retoure

        iv, ir = self.lade(
            [
                vz(auftrag="ext111,9001", beleg="1000001", artikel="000027_8058_C9792", liefer="2", preis="10,00"),
                vz(auftrag="ext222,9002", beleg="1000002", artikel="000027_8058_C9792", liefer="1", preis="10,00"),
                vz(auftrag="ext111,9001", beleg="1000001", artikel="1000", liefer="1", preis="4,90"),
                vz(auftrag="ext333,9003", art="TB_AY_B2C_DE", beleg="1000003", artikel="000027_8058_C9793", preis="5,00"),
            ],
            [
                rz(auftrag="9001", beleg="RET_1", artikel="000027_8058_C9792", menge=1),
                rz(auftrag="ext111", beleg="RET_2", artikel="000027_8058_C9792", menge=1),  # andere Nummer derselben Zeile
                rz(auftrag="9999", beleg="RET_3", artikel="000027_8058_C9792", menge=5),  # kein Treffer
            ],
        )  # fmt: skip
        verkauf = list(
            Datenzeile.objects.filter(import_lauf=iv).select_related("artikel", "kanal")
        )
        retouren = list(
            Datenzeile.objects.filter(import_lauf=ir).select_related("artikel", "kanal")
        )
        self.assertTrue(all(ist_retoure(r) for r in retouren))
        self.assertFalse(any(ist_retoure(v) for v in verkauf))
        e = eingaben(verkauf, retouren)
        self.assertEqual([x.zeile_nr for x in e], [2, 3, 4, 5])  # Kopfzeile = 1
        self.assertEqual(
            (
                e[0].artikelnummer,
                e[0].summe_brutto,
                e[0].menge_liefer,
                e[0].retoure_roh,
            ),
            ("000027_8058_C9792", D("20.00"), D(2), D(1)),
        )  # Schlüssel wie Excel: nur die erste Nummer ("ext111"), die Retoure "9001" zählt nicht
        self.assertEqual(e[1].retoure_roh, D(0))  # ext222/9002 hat keine Retoure
        self.assertEqual(
            (
                e[2].artikelnummer,
                e[2].summe_brutto,
                e[2].menge_liefer,
                e[2].retoure_roh,
            ),
            (
                "1000",
                D("4.90"),
                D(0),
                D(0),
            ),  # Versanderlös im Betrag, nicht in der Menge
        )
        self.assertEqual((e[3].kanal, e[3].beleg), ("About You", "1000003"))
        self.assertEqual(
            auftragsnummern(" a , b,a,, "), ["a", "b"]
        )  # Dubletten und Leerraum weg

    def test_baue_vorgaenge_setzt_ek_land_und_versandzeile(self):
        import datetime as dt
        from types import SimpleNamespace

        from .models import StilEinstandspreis
        from .vorgaenge_abgleich import UNBEKANNTES_LAND, baue_vorgaenge

        StilEinstandspreis.objects.create(
            nummer="000027_8058", gueltig_ab=dt.date(2026, 1, 1), preis=D("4.50")
        )
        iv, ir = self.lade(
            [
                vz(auftrag="ext111", beleg="1000001", liefer="2", preis="10,00"),
                vz(auftrag="ext111", beleg="1000001", artikel="1000", preis="4,90"),
                vz(auftrag="ext222", beleg="1000002", preis="10,00"),
            ],
            [rz(auftrag="ext111", beleg="RET_1", menge=1)],
        )
        verkauf = list(
            Datenzeile.objects.filter(import_lauf=iv).select_related("artikel", "kanal")
        )
        retouren = list(
            Datenzeile.objects.filter(import_lauf=ir).select_related("artikel", "kanal")
        )
        sls = {"1000001": SimpleNamespace(je_artikel=D("1.20"), land="Deutschland")}
        erg = baue_vorgaenge(
            verkauf, retouren, dt.date(2026, 1, 15), lambda belege: sls
        )
        v = [x for _, x in erg]
        self.assertEqual(
            (v[0].kanal, v[0].ek_stueck, v[0].sls_je_artikel, v[0].land),
            ("AVO", D("4.50"), D("1.20"), "Deutschland"),
        )
        self.assertEqual(v[0].retoure_roh, D(1))
        self.assertEqual(
            (v[1].ek_stueck, v[1].sls_je_artikel, v[1].land), (D(0), D(0), "")
        )  # Versandartikel
        self.assertEqual(
            (v[2].sls_je_artikel, v[2].land), (None, UNBEKANNTES_LAND)
        )  # kein SLS-Treffer
        self.assertEqual((v[1].summe_brutto, v[1].menge_liefer), (D("4.90"), D(0)))
        # Abgleich Januar/Februar: die Excel führt 1000 als Zahl und setzt Umsatz und Menge 0
        w = baue_vorgaenge(
            verkauf, retouren, dt.date(2026, 1, 15), lambda belege: sls, True
        )
        self.assertEqual((w[1][1].summe_brutto, w[1][1].menge_liefer), (D(0), D(0)))
        self.assertEqual(
            w[0][1].summe_brutto, v[0].summe_brutto
        )  # andere Zeilen gleich

    def test_vorgangsbezeichnung(self):
        from .wawi_eingaben import vorgangsbezeichnung

        self.assertEqual(vorgangsbezeichnung("ext,int"), "ext")
        self.assertEqual(vorgangsbezeichnung("21621638.1"), "21621638")
        self.assertEqual(vorgangsbezeichnung("21621638,1"), "21621638")
        self.assertEqual(vorgangsbezeichnung(" A.B "), "A.B")
        self.assertEqual(vorgangsbezeichnung(""), "")

    def test_retourenzeile_zaehlt_je_verkaufszeile_nur_einmal(self):
        from .wawi_eingaben import eingaben

        iv, ir = self.lade(
            [vz(auftrag="ext111,9001", beleg="1000001", preis="10,00")],
            [
                rz(auftrag="ext111,9001", beleg="RET_1", menge=1)
            ],  # beide Nummern der Zeile in einer Retoure
        )
        verkauf = list(
            Datenzeile.objects.filter(import_lauf=iv).select_related("artikel", "kanal")
        )
        retouren = list(
            Datenzeile.objects.filter(import_lauf=ir).select_related("artikel", "kanal")
        )
        (x,) = eingaben(verkauf, retouren)
        self.assertEqual(
            x.retoure_roh, D(1)
        )  # eine Retourenzeile zählt je Verkaufszeile einmal
