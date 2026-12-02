"""Test für scripts/excel_inventar.py mit einer synthetischen Arbeitsmappe (keine echten Daten)."""

import hashlib
import importlib.util
import sys
import tempfile
import zipfile
from pathlib import Path
from types import ModuleType
from unittest import TestCase
from unittest.mock import patch

import openpyxl

SKRIPT = Path(__file__).resolve().parent.parent / "scripts" / "excel_inventar.py"


def lade_skript() -> ModuleType:
    spec = importlib.util.spec_from_file_location("excel_inventar", SKRIPT)
    assert spec is not None and spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    sys.modules["excel_inventar"] = modul
    spec.loader.exec_module(modul)
    return modul


def baue_mappe(pfad: Path, *, genauigkeit_wie_angezeigt: bool = True) -> None:
    wb = openpyxl.Workbook()
    daten = wb.active
    assert daten is not None
    daten.title = "Daten"
    daten["A1"], daten["B1"] = "Wert", "Doppelt"
    for zeile, wert in enumerate((10, 20, 30, 40), start=2):
        daten[f"A{zeile}"] = wert
    daten["B2"], daten["B3"], daten["B4"] = "=A2*2", "=A3*2", "=A4*2"
    daten["B5"] = 99  # harter Wert in einer Formelspalte
    daten["C2"] = "=ROUND(A2/3,2)"
    daten["C2"].number_format = "0.00"
    daten["D2"] = "=RUNDEN(A2/3,2)"
    daten["E2"] = "=1/0"
    auswertung = wb.create_sheet("Auswertung")
    auswertung["A1"] = "=SUM(Daten!B2:B5)"
    auswertung["A2"] = "='Daten'!C2*1"
    auswertung["A3"] = "='Blatt X'!A1+Daten!A2"
    blatt_x = wb.create_sheet("Blatt X")
    blatt_x["A1"] = 5
    blatt_x.sheet_state = "hidden"
    if genauigkeit_wie_angezeigt:
        wb.calculation.fullPrecision = False
    wb.save(pfad)
    # openpyxl speichert keine berechneten Werte: B2 und einen Fehlerwert von Hand nachtragen.
    quelle = pfad.with_suffix(".tmp")
    pfad.rename(quelle)
    with (
        zipfile.ZipFile(quelle) as z_in,
        zipfile.ZipFile(pfad, "w", zipfile.ZIP_DEFLATED) as z_out,
    ):
        for eintrag in z_in.infolist():
            daten_bytes = z_in.read(eintrag.filename)
            if eintrag.filename == "xl/worksheets/sheet1.xml":
                text = daten_bytes.decode()
                text = text.replace("<f>A2*2</f><v />", "<f>A2*2</f><v>20</v>")
                text = text.replace(
                    '<c r="E2"><f>1/0</f><v /></c>',
                    '<c r="E2" t="e"><f>1/0</f><v>#DIV/0!</v></c>',
                )
                daten_bytes = text.encode()
            z_out.writestr(eintrag, daten_bytes)
    quelle.unlink()


class InventarTest(TestCase):
    modul: ModuleType
    tmp: tempfile.TemporaryDirectory[str]
    xlsx: Path
    text: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.modul = lade_skript()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.xlsx = Path(cls.tmp.name) / "synthetisch.xlsx"
        baue_mappe(cls.xlsx)
        cls.text = cls.modul.inventar(cls.xlsx)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_genauigkeit_wie_angezeigt_wird_gemeldet(self):
        self.assertIn("Genauigkeit wie angezeigt: AN", self.text)

    def test_ohne_einstellung_volle_genauigkeit(self):
        pfad = Path(self.tmp.name) / "normal.xlsx"
        baue_mappe(pfad, genauigkeit_wie_angezeigt=False)
        text = self.modul.inventar(pfad)
        self.assertNotIn("Genauigkeit wie angezeigt: AN", text)
        self.assertIn("Genauigkeit wie angezeigt: aus", text)

    def test_alle_blaetter_sind_aufgefuehrt_auch_versteckte(self):
        for name in ("Daten", "Auswertung", "Blatt X"):
            self.assertIn(f"## Blatt: {name}", self.text)
        self.assertIn("| Blatt X | hidden |", self.text)

    def test_formel_wert_und_zahlenformat(self):
        zeile = next(z for z in self.text.splitlines() if z.startswith("| B2 |"))
        self.assertIn("`=A2*2`", zeile)
        self.assertIn("| 20 |", zeile)
        zeile_c2 = next(z for z in self.text.splitlines() if z.startswith("| C2 |"))
        self.assertIn("`=ROUND(A2/3,2)`", zeile_c2)
        self.assertIn("`0.00`", zeile_c2)

    def test_formel_ohne_gespeicherten_wert_wird_benannt(self):
        zeile = next(z for z in self.text.splitlines() if z.startswith("| B3 |"))
        self.assertIn("*(kein Wert)*", zeile)
        self.assertIn("Formeln ohne gespeicherten Wert", self.text)

    def test_fehlerwert_wird_gemeldet(self):
        self.assertIn("| E2 | #DIV/0! |", self.text)

    def test_harter_wert_in_formelbereich(self):
        abschnitt = self.text.split("## Blatt: Daten")[1].split("## Blatt: Auswertung")[
            0
        ]
        harte = abschnitt.split("### Harte Werte in Formelbereichen")[1].split("###")[0]
        self.assertIn("| B5 | 99 |", harte)
        self.assertNotIn("| B2 |", harte)
        self.assertNotIn("| A2 |", harte)  # Eingabespalte ohne Formeln

    def test_konstante_mitten_in_einer_formelzeile(self):
        pfad = Path(self.tmp.name) / "zeile.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws["A1"], ws["B1"], ws["C1"] = "=1+1", 7, "=3+3"
        ws["D2"], ws["E2"] = 5, 6  # Eingabewerte in Spalten ohne Formeln
        wb.save(pfad)
        text = self.modul.inventar(pfad)
        harte = text.split("### Harte Werte in Formelbereichen")[1].split("###")[0]
        self.assertIn("| B1 | 7 |", harte)
        self.assertIn("| Zeile |", harte)
        self.assertNotIn("| D2 |", harte)
        self.assertNotIn("| E2 |", harte)

    def test_rundungsaufrufe_englisch_und_deutsch(self):
        abschnitt = self.text.split("## Blatt: Daten")[1].split("## Blatt: Auswertung")[
            0
        ]
        runden = abschnitt.split("### Rundungsaufrufe")[1].split("###")[0]
        self.assertIn("| C2 | ROUND |", runden)
        self.assertIn("| D2 | RUNDEN |", runden)
        self.assertNotIn("| B2 |", runden)

    def test_bezuege_auf_andere_blaetter(self):
        auswertung = self.text.split("## Blatt: Auswertung")[1].split(
            "## Blatt: Blatt X"
        )[0]
        bezuege = auswertung.split("### Bezüge auf andere Blätter")[1].split("###")[0]
        self.assertIn("| Blatt X | 1 |", bezuege)
        self.assertIn("| Daten | 3 |", bezuege)  # A1, A2 und A3 verweisen auf Daten
        self.assertIn("| Auswertung | Blatt X | 1 |", self.text)
        self.assertIn("| Auswertung | Daten | 3 |", self.text)

    def test_blatt_ohne_bezuege(self):
        daten = self.text.split("## Blatt: Daten")[1].split("## Blatt: Auswertung")[0]
        self.assertIn(
            "Keine.", daten.split("### Bezüge auf andere Blätter")[1].split("###")[0]
        )

    def test_pipes_in_formeln_werden_maskiert(self):
        self.assertEqual(self.modul._zelle("a|b"), "a\\|b")

    def test_lange_formeln_werden_gekuerzt(self):
        self.assertLessEqual(len(self.modul._zelle("x" * 1000)), 300)

    def test_ausgabe_ist_deterministisch(self):
        self.assertEqual(self.text, self.modul.inventar(self.xlsx))

    def test_quelldatei_bleibt_unveraendert(self):
        vorher = hashlib.sha256(self.xlsx.read_bytes()).hexdigest()
        self.modul.inventar(self.xlsx)
        self.assertEqual(vorher, hashlib.sha256(self.xlsx.read_bytes()).hexdigest())
        self.assertIn(vorher, self.text)

    def test_hinweis_auf_daten_im_inventar(self):
        self.assertIn("Nur unter `data/` ablegen", self.text)


class AusgabeTest(TestCase):
    def setUp(self) -> None:
        self.modul = lade_skript()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.xlsx = Path(self.tmp.name) / "synthetisch.xlsx"
        baue_mappe(self.xlsx)
        self.data = Path(self.tmp.name) / "data"

    def test_ausgabe_ausserhalb_von_data_wird_abgelehnt(self):
        with patch.object(self.modul, "DATA_DIR", self.data):
            with self.assertRaises(ValueError):
                self.modul.schreibe(self.xlsx, Path(self.tmp.name) / "inventar.md")
            self.assertFalse((Path(self.tmp.name) / "inventar.md").exists())

    def test_ausbruch_per_punkt_punkt_wird_abgelehnt(self):
        with (
            patch.object(self.modul, "DATA_DIR", self.data),
            self.assertRaises(ValueError),
        ):
            self.modul.schreibe(self.xlsx, self.data / ".." / "raus.md")

    def test_schreibt_unter_data_und_legt_ordner_an(self):
        with patch.object(self.modul, "DATA_DIR", self.data):
            ziel = self.modul.schreibe(self.xlsx, self.data / "inventar" / "x.md")
        self.assertTrue(
            ziel.read_text(encoding="utf-8").startswith(
                "# Excel-Inventar: synthetisch.xlsx"
            )
        )

    def test_kommandozeile_standardziel_unter_data(self):
        with patch.object(self.modul, "DATA_DIR", self.data):
            code = self.modul.main([str(self.xlsx)])
        self.assertEqual(code, 0)
        self.assertTrue((self.data / "inventar" / "synthetisch.md").is_file())

    def test_kommandozeile_fehlende_datei(self):
        self.assertEqual(
            self.modul.main([str(Path(self.tmp.name) / "gibt_es_nicht.xlsx")]), 2
        )

    def test_kommandozeile_abgelehntes_ziel(self):
        with patch.object(self.modul, "DATA_DIR", self.data):
            code = self.modul.main(
                [str(self.xlsx), "-o", str(Path(self.tmp.name) / "raus.md")]
            )
        self.assertEqual(code, 2)
