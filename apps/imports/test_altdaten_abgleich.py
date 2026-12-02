"""Abgleich der Altdaten gegen die Excel (T-058): synthetische Arbeitsmappen mit Rechenspalten."""

import io
import tempfile
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from openpyxl import Workbook

from . import altdaten_abgleich as ab
from .models import Datenzeile
from .test_wawi import KOPF_R, KOPF_V, rz, vz

D = Decimal
MP = {
    "B2C_Avocado": "AVO",
    "TB_OT_X": "OTT",
    "TB_AY_Y": "AY",
    "B2B_NO": "B2B",
    "B2C_SHOPIFY": "Shopify",
}
RECHENSPALTEN = ["B2C/B2B", "MP", "MENGE_Liefer", "Monat", "Jahr", "SUMME", "DB €"]
LAENDER = ["Deutschland", "Österreich"]


def zeile(
    art="B2C_Avocado",
    artikel="A-1",
    liefer=1,
    preis=10.0,
    datum="2026-01-05",
    monat=None,
    db=0.0,
    **kw,
):
    """Vorgangszeile mit den Rechenwerten der Excel (SUMME = Einzelpreis × Liefermenge)."""
    tag = datum.split("-")
    basis = vz(
        art=art,
        artikel=artikel,
        liefer=str(liefer),
        preis=str(preis).replace(".", ","),
        datum=datum,
        **kw,
    )
    summe = float(preis * liefer)
    return basis + [
        "B2B" if art.startswith("B2B") else "B2C",
        MP[art],
        liefer,
        monat if monat is not None else int(tag[1]),
        int(tag[0]),
        summe,
        db,
    ]


def mappe(pfad: Path, vorgaenge, retouren=(), ueberblick=None) -> Path:
    wb = Workbook()
    wb.remove(wb.worksheets[0])
    wv = wb.create_sheet("Vorgänge")
    wv.append(["Kostensätze – hier ändern", *KOPF_V[1:], *RECHENSPALTEN])
    for z in vorgaenge:
        wv.append(z)
    wr = wb.create_sheet("Retouren")
    wr.append(KOPF_R)
    for z in retouren:
        wr.append(z)
    wu = wb.create_sheet("Überblick")
    wu.append([])
    wu.append([None, None, *LAENDER])
    zeilen = ueberblick or {}
    for mp in ("AY", "Shopify", "AVO", "LIM", "OTT", "GAL", "BOL"):
        werte = zeilen.get(mp, [0, 0])
        wu.append([None, mp, *werte, sum(werte)])  # letzte Spalte: Summe ohne Kopf
    wb.save(pfad)
    return pfad


V = [
    zeile(artikel="A-1", liefer=2, preis=10.0, datum="2026-01-05", db=5.0),
    zeile(
        art="TB_OT_X",
        artikel="A-2",
        liefer=1,
        preis=5.5,
        datum="2026-01-20",
        beleg="1002",
        db=2.0,
    ),
    zeile(
        artikel="A-1", liefer=1, preis=10.0, datum="2026-02-03", beleg="1003", db=3.0
    ),
]
R = [rz(beleg="RET_9001", datum="2026-02-10", artikel="A-1", menge=1)]


class Rechnen(SimpleTestCase):
    def test_excel_summen_trennen_versand(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mappe(
            Path(tmp.name) / "x.xlsx",
            [
                zeile(artikel="A-1"),
                zeile(artikel="1000", liefer=1, preis=7.95, beleg="2"),
                zeile(art="B2B_NO", beleg="3"),
            ],
        )
        zeilen = ab.lese_excel_vorgaenge(p)
        self.assertEqual(len(zeilen), 2)  # B2B zählt die Excel nicht
        s = ab.excel_summen(zeilen)[(2026, 1, "Avocado Store")]
        self.assertEqual(
            (s.umsatz, s.versand, s.menge, s.zeilen), (D("17.95"), D("7.95"), D(1), 2)
        )

    def test_vergleiche_rundet_umsatz_auf_cent_menge_und_zeilen_exakt(self):
        z = (2026, 1, "Otto")
        e = {z: ab.Summen(D("10.004"), D(2), 3)}
        self.assertTrue(ab.vergleiche(e, {z: ab.Summen(D("10.00"), D(2), 3)}).ok)
        erg = ab.vergleiche(e, {z: ab.Summen(D("10.01"), D(3), 4)})
        self.assertEqual(
            {a.feld for a in erg.abweichungen}, {"umsatz", "menge", "zeilen"}
        )
        self.assertEqual(erg.verglichen, 3)

    def test_zelle_nur_auf_einer_seite_ist_eine_abweichung(self):
        erg = ab.vergleiche({}, {(2026, 3, "Shopify"): ab.Summen(D(5), D(1), 1)})
        self.assertEqual(len(erg.unerklaert), 3)

    def test_versand_wird_als_erklaerung_erkannt(self):
        z = (2026, 3, "Shopify")
        e = {z: ab.Summen(D("107.95"), D(2), 3, D("7.95"))}
        erg = ab.vergleiche(e, {z: ab.Summen(D("100.00"), D(2), 3)})
        self.assertEqual(len(erg.erklaert), 1)
        self.assertEqual(erg.erklaert[0].differenz, D("-7.95"))
        self.assertIn("Artikel 1000", erg.erklaert[0].erklaerung)
        self.assertTrue(erg.ok)

    def test_versand_erklaert_nicht_jede_differenz(self):
        z = (2026, 3, "Shopify")
        e = {z: ab.Summen(D("107.95"), D(2), 3, D("7.95"))}
        erg = ab.vergleiche(e, {z: ab.Summen(D("99.00"), D(2), 3)})
        self.assertEqual(len(erg.unerklaert), 1)
        self.assertFalse(erg.ok)

    def test_retouren_vergleich(self):
        monat = (2026, 2)
        self.assertEqual(
            ab.vergleiche_retouren({monat: (3, D(4))}, {monat: (3, D(4))})[0][3], "ok"
        )
        erklaert = ab.vergleiche_retouren(
            {monat: (3, D(4))}, {monat: (2, D(3))}, {monat: [1, D(1)]}
        )
        self.assertTrue(erklaert[0][3].startswith("erklärt"))
        falsch = ab.vergleiche_retouren(
            {monat: (3, D(4))}, {monat: (2, D(3))}, {monat: [1, D(2)]}
        )
        self.assertEqual(falsch[0][3], "ABWEICHUNG")
        self.assertEqual(
            ab.vergleiche_retouren({monat: (1, D(1))}, {})[0][3], "ABWEICHUNG"
        )

    def test_fehlende_spalten(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        wb = Workbook()
        wb.remove(wb.worksheets[0])
        wb.create_sheet("Vorgänge").append(["a", "b"])
        p = Path(tmp.name) / "k.xlsx"
        wb.save(p)
        with self.assertRaisesRegex(ValueError, "Spalten fehlen"):
            ab.lese_excel_vorgaenge(p)


@override_settings(IMPORT_UPLOAD_DIR=Path(tempfile.mkdtemp()))
class Befehl(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.nutzer = get_user_model().objects.create_user("u", password="x")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def lade(self, pfad):
        call_command("altdaten_laden", str(pfad), ausfuehren=True, stdout=io.StringIO())

    def abgleich(self, pfad):
        aus = io.StringIO()
        call_command("altdaten_abgleich", str(pfad), stdout=aus)
        return aus.getvalue()

    def test_geladene_daten_stimmen_mit_der_excel_ueberein(self):
        p = mappe(self.dir / "a.xlsx", V, R)
        self.lade(p)
        text = self.abgleich(p)
        self.assertIn("0 unerklärte, 0 erklärte Abweichung(en)", text)
        self.assertIn("2026-01  Avocado Store", text)
        self.assertIn("2026-01  Otto", text)
        self.assertIn("Retouren je Monat", text)
        self.assertNotIn("<--", text)

    def test_b2b_zeilen_zaehlen_auf_keiner_seite(self):
        p = mappe(
            self.dir / "a.xlsx", [*V, zeile(art="B2B_NO", beleg="99", preis=100.0)], R
        )
        self.lade(p)
        text = self.abgleich(p)
        self.assertIn("0 unerklärte, 0 erklärte", text)
        self.assertNotIn(
            "B2B", text.split("Retouren je Monat")[0].split("Monat    Kanal")[1]
        )

    def test_versandposition_ist_erklaert_und_beendet_den_befehl_nicht(self):
        versand = zeile(
            artikel="1000", liefer=1, preis=7.95, beleg="1100", datum="2026-03-04"
        )
        p = mappe(
            self.dir / "a.xlsx",
            [*V, zeile(datum="2026-03-03", beleg="1101"), versand],
            R,
        )
        self.lade(p)
        text = self.abgleich(p)
        self.assertIn("0 unerklärte, 1 erklärte Abweichung(en)", text)
        self.assertIn("Erklärte Abweichungen: 1 Zellen (Σ Differenz -7.95)", text)
        self.assertIn("Versandposition (Artikel 1000)", text)

    def test_geaenderte_plattformdaten_werden_unerklaert_gemeldet(self):
        p = mappe(self.dir / "a.xlsx", V, R)
        self.lade(p)
        z = Datenzeile.objects.get(position="1000001")
        z.betrag += D("0.01")
        z.save()
        with self.assertRaisesRegex(CommandError, "1 unerklärte"):
            self.abgleich(p)

    def test_fehlende_zeile_in_der_plattform(self):
        p = mappe(self.dir / "a.xlsx", V, R)
        self.lade(p)
        Datenzeile.objects.get(position="1002").delete()
        with self.assertRaisesRegex(CommandError, "unerklärte"):
            self.abgleich(p)

    def test_retouren_abweichung_beendet_den_befehl(self):
        p = mappe(self.dir / "a.xlsx", V, R)
        self.lade(p)
        Datenzeile.objects.filter(position__startswith="RET").delete()
        with self.assertRaisesRegex(CommandError, "1 bei Retouren"):
            self.abgleich(p)

    def test_retouren_zu_b2b_sind_erklaert(self):
        vorgaenge = [
            *V,
            zeile(
                art="B2B_NO", beleg="77", preis=3.0, datum="2026-02-05", auftrag="b2b-9"
            ),
        ]
        retouren = [
            *R,
            rz(
                auftrag="b2b-9",
                beleg="RET_77",
                datum="2026-02-12",
                artikel="A-1",
                menge=1,
            ),
        ]
        p = mappe(self.dir / "a.xlsx", vorgaenge, retouren)
        self.lade(p)
        text = self.abgleich(p)
        self.assertIn("erklärt: 1 Retouren zu B2B-Vorgängen übersprungen", text)

    def test_monatsspalte_der_excel_weicht_ab(self):
        abweichend = zeile(artikel="A-1", datum="2026-02-07", monat=7, beleg="1200")
        p = mappe(self.dir / "a.xlsx", [*V, abweichend], R)
        self.lade(p)
        text = self.abgleich(p)
        self.assertIn("passt bei 1 Zeilen nicht zum Lieferdatum", text)
        self.assertIn("Lieferdatum 2026-02, Excel-Monat 2026-07: 1 Zeilen", text)
        self.assertIn(
            "0 unerklärte", text
        )  # die Plattform bucht nach Lieferdatum, wie geladen

    def test_ueberblick_gegenprobe(self):
        p = mappe(
            self.dir / "a.xlsx",
            [zeile(db=5.0), zeile(beleg="1", db=2.5)],
            (),
            ueberblick={"AVO": [7.5, 0]},
        )
        self.lade(p)
        text = self.abgleich(p)
        self.assertIn(
            "Avocado Store  Überblick         7.50  Σ DB €         7.50  Differenz 0.00",
            text,
        )

    def test_ueberblick_abweichung_wird_berichtet_nicht_als_fehler(self):
        p = mappe(
            self.dir / "a.xlsx", [zeile(db=5.0)], (), ueberblick={"AVO": [4.0, 0]}
        )
        self.lade(p)
        text = self.abgleich(p)
        self.assertIn("Differenz -1.00", text)

    def test_datei_nicht_gefunden_und_kein_wawi_blatt(self):
        with self.assertRaisesRegex(CommandError, "nicht gefunden"):
            call_command("altdaten_abgleich", str(self.dir / "gibt_es_nicht.xlsx"))

    def test_nichts_geladen_ergibt_abweichungen(self):
        p = mappe(self.dir / "a.xlsx", V, R)
        with self.assertRaises(CommandError):
            self.abgleich(p)
