"""Altdaten laden (T-105): synthetische Arbeitsmappen, nie die echten Dateien."""

import io
import tempfile
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from openpyxl import Workbook

from . import altdaten
from .models import Artikel, Datenzeile, Import, Kanal, Periode
from .test_wawi import KOPF_R, KOPF_V, rz, vz
from .wawi import RETOUREN, VORGAENGE


def mappe(pfad: Path, vorgaenge=(), retouren=(), zusatzblatt=True) -> Path:
    """Arbeitsmappe mit den Blättern wie in der Excel (Vorgänge, Retouren, ein Fremdblatt)."""
    wb = Workbook()
    ws = wb.create_sheet("Vorgänge")
    wb.remove(wb.worksheets[0])  # das leere Standardblatt
    ws.append(["Kostensätze (alle Beträge netto) – hier ändern", *KOPF_V[1:]])
    for z in vorgaenge:
        ws.append(z)
    wr = wb.create_sheet("Retouren")
    wr.append(KOPF_R)
    for z in retouren:
        wr.append(z)
    if zusatzblatt:
        wb.create_sheet("tbl_SLS Rechnungen").append(["Historydatum", "Belegnummer"])
    wb.save(pfad)
    return pfad


V1 = [
    vz(beleg="1001", datum="2026-01-05", artikel="A-1", liefer="2", preis="10,00"),
    vz(
        beleg="1002",
        datum="2026-01-20",
        artikel="A-2",
        liefer="1",
        preis="5,50",
        art="TB_OT_X",
    ),
    vz(beleg="1003", datum="2026-02-03", artikel="A-1", liefer="1", preis="10,00"),
]
R1 = [rz(beleg="RET_9001", datum="2026-02-10", artikel="A-1", menge=1)]
V2 = [
    *V1,
    vz(
        beleg="1004",
        datum="2026-02-25",
        artikel="A-3",
        liefer="3",
        preis="2,00",
        art="TB_AY_Y",
    ),
    vz(beleg="1005", datum="2026-03-01", artikel="A-1", liefer="1", preis="10,00"),
]
R2 = [*R1, rz(beleg="RET_9002", datum="2026-03-05", artikel="A-3", menge=2)]


class Zusammenfuehren(SimpleTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def lies(self, *dateien):
        st = altdaten.Statistik()
        liste = [altdaten.lese_datei(p, i, st) for i, p in enumerate(dateien)]
        return st, altdaten.vereinige(liste, st)

    def test_liest_beide_blaetter_und_ignoriert_fremdblaetter(self):
        st, e = self.lies(mappe(self.dir / "a.xlsx", V1, R1))
        self.assertEqual({x.art for x in e}, {VORGAENGE, RETOUREN})
        self.assertEqual(
            (len(e), st.zeilen_je_datei[0][VORGAENGE], st.zeilen_je_datei[0][RETOUREN]),
            (4, 3, 1),
        )
        self.assertEqual(st.dateien, ["a.xlsx"])

    def test_zwei_dateien_ohne_doppelungen(self):
        st, e = self.lies(
            mappe(self.dir / "a.xlsx", V1, R1), mappe(self.dir / "b.xlsx", V2, R2)
        )
        self.assertEqual(len(e), 5 + 2)  # Vereinigung, nicht Summe (4 + 7)
        self.assertEqual(
            (st.in_beiden, st.abweichend), (4, 0)
        )  # 3 Vorgänge + 1 Retoure in beiden
        self.assertEqual(len({(x.art, *x.zeile) for x in e}), len(e))

    def test_reihenfolge_der_dateien_ist_egal_fuer_gleiche_inhalte(self):
        a, b = mappe(self.dir / "a.xlsx", V1, R1), mappe(self.dir / "b.xlsx", V2, R2)
        _, ab = self.lies(a, b)
        _, ba = self.lies(b, a)
        self.assertEqual({(x.art, x.zeile) for x in ab}, {(x.art, x.zeile) for x in ba})

    def test_spaetere_datei_gilt_bei_abweichendem_inhalt(self):
        alt = [
            vz(
                beleg="1001",
                datum="2026-01-05",
                artikel="A-1",
                liefer="2",
                preis="10,00",
            )
        ]
        neu = [
            vz(
                beleg="1001",
                datum="2026-01-05",
                artikel="A-1",
                liefer="2",
                preis="12,00",
            )
        ]
        st, e = self.lies(
            mappe(self.dir / "a.xlsx", alt), mappe(self.dir / "b.xlsx", neu)
        )
        self.assertEqual((len(e), st.abweichend, st.in_beiden), (1, 1, 0))
        self.assertEqual(e[0].zeile[altdaten.IDX_BETRAG], "24.00")  # 12,00 × 2

    def test_gleiche_positionen_innerhalb_einer_datei_bleiben_erhalten(self):
        doppelt = [vz(beleg="1001", artikel="A-1")] * 2
        _, e = self.lies(mappe(self.dir / "a.xlsx", doppelt))
        self.assertEqual(len(e), 2)
        _, e = self.lies(
            mappe(self.dir / "a.xlsx", doppelt), mappe(self.dir / "b.xlsx", doppelt)
        )
        self.assertEqual(len(e), 2)  # nicht 4

    def test_leerzeilen_werden_gezaehlt_nicht_geladen(self):
        st, e = self.lies(mappe(self.dir / "a.xlsx", [*V1, [None] * 15], R1))
        self.assertEqual((len(e), st.leerzeilen), (4, 1))

    def test_fehlendes_blatt_und_falsches_blatt(self):
        wb = Workbook()
        wb.create_sheet("Vorgänge").append(["a", "b"])
        wb.remove(wb.worksheets[0])
        pfad = self.dir / "kaputt.xlsx"
        wb.save(pfad)
        with self.assertRaisesRegex(ValueError, "Blatt"):
            altdaten.lese_datei(pfad)


class Monate(SimpleTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        st = altdaten.Statistik()
        d = [
            altdaten.lese_datei(
                mappe(
                    Path(tmp.name) / "b.xlsx",
                    V2 + [vz(beleg="1006", datum="kaputt")],
                    R2,
                ),
                0,
                st,
            )
        ]
        self.st = st
        self.monate = altdaten.nach_monaten(altdaten.vereinige(d, st), st)

    def test_teilung_nach_monat_der_belegzeit(self):
        self.assertEqual(
            [m.schluessel for m in self.monate], ["2026-01", "2026-02", "2026-03"]
        )
        je = {m.schluessel: len(m.zeilen) for m in self.monate}
        self.assertEqual(je, {"2026-01": 2, "2026-02": 3, "2026-03": 2})

    def test_zeilen_ohne_lesbares_datum_werden_gezaehlt(self):
        self.assertEqual(dict(self.st.ohne_datum), {VORGAENGE: 1})

    def test_retouren_stehen_im_monat_ihres_datums(self):
        feb = next(m for m in self.monate if m.schluessel == "2026-02")
        self.assertEqual(sum(1 for e in feb.zeilen if e.art == RETOUREN), 1)

    def test_summe_brutto_und_zeilen_je_kanal(self):
        jan = self.monate[0]
        self.assertEqual(jan.summe_brutto(), Decimal("25.50"))  # 2 × 10,00 + 1 × 5,50
        je = jan.je_kanal()
        self.assertEqual(set(je), {"Avocado Store", "Otto"})

    def test_monatsdatei_ist_deterministisch(self):
        m = self.monate[1]
        self.assertEqual(altdaten.monatsdatei(m), altdaten.monatsdatei(m))
        kopf = altdaten.monatsdatei(m).decode().splitlines()[0]
        self.assertEqual(
            kopf,
            "Bestellnummer;Position;Belegzeit;Kanal;Artikel;Betrag;Basis;Steuersatz;Menge",
        )
        self.assertEqual(altdaten.monatsname(m), "altdaten_2026-02.csv")

    def filtere(self, vorgaenge, retouren=()):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        st = altdaten.Statistik()
        p = mappe(Path(tmp.name) / "x.xlsx", vorgaenge, retouren)
        e = altdaten.ohne_unbekannte_kanaele(
            altdaten.vereinige([altdaten.lese_datei(p, 0, st)]), st
        )
        return e, st

    def test_b2b_vorgaenge_werden_uebersprungen_und_gezaehlt(self):
        e, st = self.filtere(
            [
                vz(art="B2B_NO"),
                vz(beleg="2", art="B2B_NO"),
                vz(beleg="3", art="B2B_VO"),
                vz(beleg="4"),
            ]
        )
        self.assertEqual([x.zeile[altdaten.IDX_POSITION] for x in e], ["4"])
        self.assertEqual(dict(st.uebersprungen_kanal), {"B2B_NO": 2, "B2B_VO": 1})

    def test_retouren_zu_uebersprungenen_vorgaengen_werden_mit_uebersprungen(self):
        e, st = self.filtere(
            [vz(auftrag="b2b-1", art="B2B_NO"), vz(auftrag="c2c-1", beleg="2")],
            [
                rz(auftrag="b2b-1", beleg="RET_1"),
                rz(auftrag="c2c-1", beleg="RET_2"),
                rz(
                    auftrag="alt-9", beleg="RET_3"
                ),  # Bestellung außerhalb der Datei: bleibt
            ],
        )
        retouren = sorted(
            x.zeile[altdaten.IDX_POSITION] for x in e if x.art == RETOUREN
        )
        self.assertEqual(retouren, ["RET_2", "RET_3"])
        self.assertEqual(st.uebersprungen_retouren, 1)

    def test_retoure_mit_mehreren_auftragsnummern_bleibt_wenn_ein_c2c_treffer_dabei_ist(
        self,
    ):
        e, st = self.filtere(
            [vz(auftrag="b2b-1", art="B2B_NO"), vz(auftrag="c2c-1", beleg="2")],
            [rz(auftrag="b2b-1,c2c-1", beleg="RET_1")],
        )
        self.assertEqual(st.uebersprungen_retouren, 0)
        self.assertEqual(sum(1 for x in e if x.art == RETOUREN), 1)

    def test_bekannte_kanaele_bleiben(self):
        e, st = self.filtere(
            [
                vz(art=k, beleg=str(i))
                for i, k in enumerate(
                    [
                        "B2C_Avocado",
                        "B2C_SHOPIFY",
                        "TB_AY_1",
                        "TB_OT_2",
                        "TB_LM_3",
                        "TB_GL_4",
                        "TB_BO_5",
                    ]
                )
            ]
        )
        self.assertEqual((len(e), sum(st.uebersprungen_kanal.values())), (7, 0))

    def test_teilmonat_und_nur_retouren_im_bericht(self):
        vorgaenge = [
            vz(beleg="1", datum="2026-10-02"),
            vz(beleg="2", datum="2026-10-26"),
            vz(beleg="3", datum="2026-09-30"),
        ]
        retouren = [rz(beleg="RET_1", datum="2026-11-05")]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        st = altdaten.Statistik()
        p = mappe(Path(tmp.name) / "x.xlsx", vorgaenge, retouren)
        monate = altdaten.nach_monaten(
            altdaten.vereinige([altdaten.lese_datei(p, 0, st)]), st
        )
        hinweise = altdaten.monatsart(monate)
        self.assertEqual(set(hinweise), {"2026-10", "2026-11"})
        self.assertIn("Teilmonat bis 26.10.2026", hinweise["2026-10"])
        self.assertEqual(hinweise["2026-11"], "nur Retouren")
        text = altdaten.bericht(st, monate)
        self.assertIn("[Teilmonat bis 26.10.2026, Monatsende 31.10.]", text)
        self.assertIn("[nur Retouren]", text)

    def test_voller_letzter_monat_ist_kein_teilmonat(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        st = altdaten.Statistik()
        p = mappe(Path(tmp.name) / "x.xlsx", [vz(datum="2026-10-31")])
        monate = altdaten.nach_monaten(
            altdaten.vereinige([altdaten.lese_datei(p, 0, st)]), st
        )
        self.assertEqual(altdaten.monatsart(monate), {})


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class Laden(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.nutzer = get_user_model().objects.create_user("u", password="x")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.a = mappe(self.dir / "a.xlsx", V1, R1)
        self.b = mappe(self.dir / "b.xlsx", V2, R2)

    def befehl(self, *args, **kw):
        aus = io.StringIO()
        call_command("altdaten_laden", *map(str, args), stdout=aus, **kw)
        return aus.getvalue()

    def test_trockenlauf_schreibt_nichts_und_berichtet(self):
        text = self.befehl(self.a, self.b)
        self.assertEqual(
            (Import.objects.count(), Artikel.objects.count(), Kanal.objects.count()),
            (0, 0, 0),
        )
        self.assertIn("Trockenlauf: nichts geschrieben", text)
        self.assertIn("2026-01", text)
        self.assertIn("Zeilen je Kanal", text)
        self.assertIn("Avocado Store", text)
        self.assertIn(
            "gleiche Schlüssel in mehreren Dateien: 4 (inhaltsgleich), 0 (abweichend",
            text,
        )

    def test_laden_je_monat_ein_import_mit_protokoll(self):
        text = self.befehl(self.a, self.b, ausfuehren=True)
        importe = Import.objects.order_by("periode__monat")
        self.assertEqual([i.periode.monat for i in importe], [1, 2, 3])
        self.assertTrue(all(i.status == Import.Status.UEBERNOMMEN for i in importe))
        self.assertTrue(
            all(
                i.datei_name.startswith("altdaten_2026-") and i.datei_hash
                for i in importe
            )
        )
        self.assertTrue(all("a.xlsx + b.xlsx" in i.quelle for i in importe))
        self.assertEqual(Datenzeile.objects.count(), 7)
        self.assertIn("geladen", text)
        self.assertIn("Neu angelegt: 3 Artikel", text)

    def test_monatssumme_in_der_datenbank_gleich_bericht(self):
        self.befehl(self.a, self.b, ausfuehren=True)
        jan = Import.objects.get(periode__monat=1)
        summe = sum((z.betrag for z in jan.zeilen.all()), Decimal(0))
        self.assertEqual(summe, Decimal("25.50"))
        self.assertEqual(Decimal(jan.kontrollsummen["summe_betrag"]), summe)

    def test_kanaele_je_zeile_und_retouren_im_kanal_des_imports(self):
        self.befehl(self.a, self.b, ausfuehren=True)
        kanaele = {z.kanal.name for z in Datenzeile.objects.all()}
        self.assertEqual(
            kanaele, {"Avocado Store", "Otto", "About You", "Warenwirtschaft"}
        )
        ret = Datenzeile.objects.filter(menge__lt=0)
        self.assertEqual({z.kanal.name for z in ret}, {"Warenwirtschaft"})
        self.assertEqual(ret.count(), 2)
        self.assertTrue(all(z.betrag == 0 for z in ret))

    def test_zweiter_lauf_laedt_nichts_doppelt(self):
        self.befehl(self.a, self.b, ausfuehren=True)
        text = self.befehl(self.a, self.b, ausfuehren=True)
        self.assertEqual((Import.objects.count(), Datenzeile.objects.count()), (3, 7))
        self.assertEqual(text.count("bereits_geladen"), 3)

    def test_beide_dateien_einzeln_nacheinander_ergibt_dasselbe_wie_zusammen(self):
        self.befehl(self.b, ausfuehren=True)
        zusammen = sorted(
            Datenzeile.objects.values_list(
                "bestellnummer", "position", "betrag", "menge"
            )
        )
        Datenzeile.objects.all().delete()
        Import.objects.all().delete()
        self.befehl(self.a, self.b, ausfuehren=True)
        self.assertEqual(
            sorted(
                Datenzeile.objects.values_list(
                    "bestellnummer", "position", "betrag", "menge"
                )
            ),
            zusammen,
        )

    def test_aenderung_in_neuer_datei_braucht_ersetzen(self):
        self.befehl(self.a, ausfuehren=True)  # Januar und Februar aus der älteren Datei
        with self.assertRaises(CommandError):
            self.befehl(
                self.b, ausfuehren=True
            )  # Februar und März; Februar hat jetzt mehr Zeilen
        self.assertEqual(
            Datenzeile.objects.filter(import_lauf__periode__monat=2).count(), 2
        )
        self.befehl(self.b, ausfuehren=True, ersetzen=True)
        feb = Datenzeile.objects.filter(
            import_lauf__periode__monat=2, import_lauf__status="uebernommen"
        )
        self.assertEqual(feb.count(), 3)

    def test_b2b_wird_nicht_geladen_aber_im_bericht_gezaehlt(self):
        p = mappe(
            self.dir / "c.xlsx",
            [
                vz(beleg="1", art="B2B_NO", datum="2026-04-02"),
                vz(beleg="2", datum="2026-05-02"),
            ],
        )
        text = self.befehl(p, ausfuehren=True)
        self.assertEqual(
            list(Import.objects.values_list("periode__monat", flat=True)), [5]
        )
        self.assertFalse(Kanal.objects.filter(name="B2B_NO").exists())
        self.assertIn(
            "nicht B2C, wie in der Excel übersprungen: 1 Vorgänge (B2B_NO 1)", text
        )

    def test_nur_b2b_in_der_datei_ergibt_keinen_monat_ohne_fehler(self):
        p = mappe(
            self.dir / "c.xlsx", [vz(beleg="1", art="B2B_NO", datum="2026-04-02")]
        )
        text = self.befehl(p, ausfuehren=True)
        self.assertEqual(Import.objects.count(), 0)
        self.assertIn("nicht B2C", text)

    def test_bericht_nennt_teilmonat(self):
        text = self.befehl(self.b)
        self.assertIn("Teilmonat bis 01.03.2026", text)

    def test_abgeschlossener_monat_wird_nicht_beruehrt(self):
        from . import abschluss

        self.befehl(self.a, ausfuehren=True)
        abschluss.abschliessen(Periode.objects.get(monat=1), self.nutzer)
        neu = mappe(
            self.dir / "n.xlsx", [*V1, vz(beleg="1009", datum="2026-01-09")], R1
        )
        with self.assertRaisesRegex(CommandError, "nicht geladen"):
            self.befehl(neu, ausfuehren=True, ersetzen=True)
        self.assertEqual(
            Datenzeile.objects.filter(import_lauf__periode__monat=1).count(), 2
        )

    def test_fehlerhafte_zeilen_stoppen_den_monat_und_werden_gruppiert(self):
        p = mappe(
            self.dir / "f.xlsx",
            [
                vz(beleg="1", liefer="x", datum="2026-04-02"),
                vz(beleg="2", datum="2026-05-02"),
            ],
        )
        with self.assertRaises(CommandError):
            self.befehl(p, ausfuehren=True)
        april = Import.objects.get(periode__monat=4)
        self.assertEqual(april.status, Import.Status.VORSCHAU)
        self.assertFalse(Datenzeile.objects.filter(import_lauf=april).exists())
        self.assertEqual(
            Import.objects.get(periode__monat=5).status, Import.Status.UEBERNOMMEN
        )

    def test_wiederholter_lauf_raeumt_alte_vorschau_der_fehlerhaften_monate_weg(self):
        p = mappe(self.dir / "f.xlsx", [vz(beleg="1", liefer="x", datum="2026-04-02")])
        for _ in range(2):
            with self.assertRaises(CommandError):
                self.befehl(p, ausfuehren=True)
        self.assertEqual(Import.objects.filter(periode__monat=4).count(), 1)

    def test_nutzer_steht_im_protokoll_und_unbekannter_nutzer_wird_abgelehnt(self):
        self.befehl(self.a, ausfuehren=True, nutzer="u")
        self.assertTrue(all(i.nutzer == self.nutzer for i in Import.objects.all()))
        with self.assertRaisesRegex(CommandError, "gibt es nicht"):
            self.befehl(self.a, ausfuehren=True, nutzer="niemand")

    def test_datei_nicht_gefunden_und_kein_wawi_blatt(self):
        with self.assertRaisesRegex(CommandError, "nicht gefunden"):
            self.befehl(self.dir / "gibt_es_nicht.xlsx")
        wb = Workbook()
        wb.create_sheet("Etwas")
        wb.remove(wb.worksheets[0])
        pfad = self.dir / "x.xlsx"
        wb.save(pfad)
        with self.assertRaisesRegex(CommandError, "Blatt"):
            self.befehl(pfad)

    def test_abstimmung_je_monat(self):
        from . import services

        self.befehl(self.a, ausfuehren=True)
        for i in Import.objects.all():
            self.assertEqual(services.stimme_ab(i), [])

    def test_stammdaten_werden_nur_einmal_angelegt(self):
        self.befehl(self.a, self.b, ausfuehren=True)
        self.assertEqual(Artikel.objects.filter(artikelnummer="A-1").count(), 1)
        self.assertEqual(Artikel.objects.get(artikelnummer="A-1").bezeichnung, "A-1")

    def test_leere_eingabe_ohne_monate(self):
        p = mappe(self.dir / "leer.xlsx", [], [])
        text = self.befehl(p, ausfuehren=True)
        self.assertEqual(Import.objects.count(), 0)
        self.assertIn("gesamt", text)
