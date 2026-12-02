"""Extraktion der Referenzmonate (T-003): End-zu-End mit einer synthetischen Mappe, keine echten Daten."""

import importlib.util
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from unittest import TestCase
from unittest.mock import patch

import openpyxl

from calc.abgleich_vorgaenge import vergleiche_vorgaenge

SKRIPT = Path(__file__).resolve().parent.parent / "scripts" / "referenz_extrahieren.py"

KOPF = [
    "Belegnummer",
    "MP",
    "Artikelnummer",
    "Land",
    "SUMME",
    "MENGE_Liefer",
    "Menge_Retouren",
    "Monat",
    "Jahr",
    "EK €",
    "Gesamt SLS",
    "Netto behalten €",
    "Provision €",
    "EK behalten €",
    "SLS Hinversand €",
    "Retourenkosten €",
    "DB €",
]
# Handgerechnet wie tests/fixtures/referenz_vorgaenge/synthetisch (Januar), dazu eine Zeile im Februar.
ZEILEN = [
    [
        "GEHEIM-1",
        "AY",
        "X-1",
        "Deutschland",
        119.0,
        2,
        1,
        1,
        2026,
        10.0,
        3.0,
        50,
        7.5,
        10,
        6,
        6,
        20.5,
    ],
    [
        "GEHEIM-2",
        "AY",
        "X-1",
        "Deutschland",
        119.0,
        2,
        1,
        1,
        2026,
        10.0,
        3.0,
        50,
        7.5,
        10,
        6,
        3,
        23.5,
    ],
    [
        "GEHEIM-2",
        "AY",
        "X-2",
        "Deutschland",
        119.0,
        3,
        3,
        1,
        2026,
        10.0,
        3.0,
        0,
        0,
        0,
        9,
        9,
        -18,
    ],
    [
        "GEHEIM-3",
        "Shopify",
        1000.0,
        "unbekannt",
        11.9,
        1,
        0,
        1,
        2026,
        0,
        2.0,
        10,
        0,
        0,
        0,
        0,
        10,
    ],
    [
        "GEHEIM-3",
        "Shopify",
        "X-1",
        "unbekannt",
        119.0,
        1,
        0,
        1,
        2026,
        10.0,
        None,
        100,
        0,
        10,
        0,
        0,
        90,
    ],
    [
        "GEHEIM-9",
        "AY",
        "X-1",
        "Deutschland",
        119.0,
        1,
        0,
        2,
        2026,
        10.0,
        3.0,
        100,
        15,
        10,
        3,
        0,
        72,
    ],
]


def baue(pfad: Path, *, ohne_spalte: str | None = None) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Vorgänge"
    kopf = [k for k in KOPF if k != ohne_spalte]
    ws.append(kopf)
    for z in ZEILEN:
        ws.append([w for k, w in zip(KOPF, z, strict=True) if k != ohne_spalte])
    kosten = wb.create_sheet("tbl_Kosten")
    kosten["A1"] = "Retourenkosten (alle Beträge netto, ohne MwSt.)"
    kosten["A3"], kosten["B3"] = "SLS-Bearbeitung je retourniertem Artikel", 2.0
    kosten["A5"], kosten["B5"] = "Land", "Rückversand je Paket €"
    kosten["A6"], kosten["B6"] = "Deutschland", 4.0
    kosten["A7"], kosten["B7"] = "Österreich", 6.0
    kosten["A14"], kosten["B14"] = "Sonstige / unbekannt", 4.0
    kosten["A18"] = "Provision je Marktplatz (Kürzel wie in Spalte MP)"
    kosten["A19"], kosten["B19"] = "MP", "Provision %"
    kosten["A20"], kosten["B20"] = "AY", 0.15
    kosten["A21"], kosten["B21"] = "Shopify", 0
    kosten["A28"] = "Umsatzsteuer"
    kosten["A29"], kosten["B29"] = "Satz", 0.19
    wb.save(pfad)


class ExtraktionTest(TestCase):
    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location("referenz_extrahieren", SKRIPT)
        assert spec is not None and spec.loader is not None
        self.modul: ModuleType = importlib.util.module_from_spec(spec)
        sys.modules["referenz_extrahieren"] = self.modul
        spec.loader.exec_module(self.modul)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.xlsx = Path(self.tmp.name) / "synthetisch.xlsx"
        baue(self.xlsx)
        self.data = Path(self.tmp.name) / "data"
        patcher = patch.object(self.modul, "DATA_DIR", self.data)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ausgabe = self.data / "referenz"

    def test_ende_zu_ende_extrahiert_und_der_abgleich_ist_gruen(self):
        (ordner,) = self.modul.extrahiere_datei(self.xlsx, [(2026, 1)], self.ausgabe)
        self.assertEqual(ordner.name, "2026-01")
        a = vergleiche_vorgaenge(ordner)
        self.assertTrue(a.ok, a.bericht())
        self.assertGreater(a.verglichen, 40)

    def test_nur_der_gewaehlte_monat_wird_geschrieben(self):
        (ordner,) = self.modul.extrahiere_datei(self.xlsx, [(2026, 2)], self.ausgabe)
        zeilen = (ordner / "vorgaenge.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(zeilen), 2)  # Kopf + eine Zeile
        self.assertTrue(zeilen[1].startswith("7;"))  # Excel-Zeile 7

    def test_mehrere_monate(self):
        ordner = self.modul.extrahiere_datei(
            self.xlsx, [(2026, 1), (2026, 2)], self.ausgabe
        )
        self.assertEqual([p.name for p in ordner], ["2026-01", "2026-02"])
        for o in ordner:
            self.assertTrue(vergleiche_vorgaenge(o).ok)

    def test_belegnummern_sind_pseudonymisiert(self):
        (ordner,) = self.modul.extrahiere_datei(self.xlsx, [(2026, 1)], self.ausgabe)
        text = "".join(p.read_text(encoding="utf-8") for p in ordner.glob("*.csv"))
        self.assertNotIn("GEHEIM", text)
        zeilen = (ordner / "vorgaenge.csv").read_text(encoding="utf-8").splitlines()[1:]
        belege = [z.split(";")[1] for z in zeilen]
        self.assertTrue(all(b.startswith("b-") for b in belege))
        self.assertEqual(belege[1], belege[2])  # gleicher Beleg bleibt gleich
        self.assertNotEqual(belege[0], belege[1])

    def test_pseudonyme_sind_zwischen_laeufen_stabil_und_ohne_salz_nicht_ableitbar(
        self,
    ):
        (o1,) = self.modul.extrahiere_datei(self.xlsx, [(2026, 1)], self.ausgabe)
        erster = (o1 / "vorgaenge.csv").read_text(encoding="utf-8")
        (o2,) = self.modul.extrahiere_datei(self.xlsx, [(2026, 1)], self.ausgabe)
        self.assertEqual(erster, (o2 / "vorgaenge.csv").read_text(encoding="utf-8"))
        self.assertTrue((self.ausgabe / ".salt").is_file())
        (self.ausgabe / ".salt").unlink()
        (o3,) = self.modul.extrahiere_datei(self.xlsx, [(2026, 1)], self.ausgabe)
        self.assertNotEqual(erster, (o3 / "vorgaenge.csv").read_text(encoding="utf-8"))

    def test_artikelnummer_bleibt_und_ganze_zahlen_ohne_nachkomma(self):
        (ordner,) = self.modul.extrahiere_datei(self.xlsx, [(2026, 1)], self.ausgabe)
        spalte = [
            z.split(";")[3]
            for z in (ordner / "vorgaenge.csv")
            .read_text(encoding="utf-8")
            .splitlines()[1:]
        ]
        self.assertIn("X-1", spalte)
        self.assertIn("1000", spalte)  # 1000.0 aus der Excel

    def test_fehlender_hinversand_bleibt_leer(self):
        (ordner,) = self.modul.extrahiere_datei(self.xlsx, [(2026, 1)], self.ausgabe)
        zeilen = (ordner / "vorgaenge.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(zeilen[5].split(";")[9], "")

    def test_parameter_aus_den_beschriftungen(self):
        (ordner,) = self.modul.extrahiere_datei(self.xlsx, [(2026, 1)], self.ausgabe)
        text = (ordner / "parameter.csv").read_text(encoding="utf-8")
        for zeile in (
            "bearbeitung;;2",
            "rueckversand;Deutschland;4",
            "rueckversand;Sonstige;4",
            "provision;AY;0.15",
            "provision;Shopify;0",
            "ust;;0.19",
        ):
            self.assertIn(zeile, text)

    def test_roh_summen_stehen_neben_den_gerundeten(self):
        (ordner,) = self.modul.extrahiere_datei(self.xlsx, [(2026, 1)], self.ausgabe)
        kopf, erste = (
            (ordner / "erwartet.csv").read_text(encoding="utf-8").splitlines()[:2]
        )
        self.assertEqual(kopf, "ebene;schluessel;feld;wert;roh")
        self.assertEqual(len(erste.split(";")), 5)

    def test_kanal_ohne_rueckversand_wird_in_die_parameter_geschrieben(self):
        (ordner,) = self.modul.extrahiere_datei(
            self.xlsx, [(2026, 1)], self.ausgabe, ohne_rueckversand=["Shopify"]
        )
        self.assertIn(
            "ohne_rueckversand;Shopify;1",
            (ordner / "parameter.csv").read_text(encoding="utf-8"),
        )
        self.assertTrue(vergleiche_vorgaenge(ordner).ok)

    def test_bis_april_2026_stehen_shopify_und_avo_ohne_rueckversand_von_selbst(self):
        (ordner,) = self.modul.extrahiere_datei(self.xlsx, [(2026, 1)], self.ausgabe)
        zeilen = (ordner / "parameter.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            [z for z in zeilen if z.startswith("ohne_rueckversand")],
            ["ohne_rueckversand;Shopify;1", "ohne_rueckversand;AVO;1"],
        )

    def test_zusaetzlicher_kanal_wird_nicht_doppelt_geschrieben(self):
        (ordner,) = self.modul.extrahiere_datei(
            self.xlsx, [(2026, 1)], self.ausgabe, ohne_rueckversand=["Shopify", "AY"]
        )
        zeilen = (ordner / "parameter.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            [z for z in zeilen if z.startswith("ohne_rueckversand")],
            [
                "ohne_rueckversand;Shopify;1",
                "ohne_rueckversand;AVO;1",
                "ohne_rueckversand;AY;1",
            ],
        )

    def test_grenze_ist_der_30_april_2026(self):
        f = self.modul.ohne_rueckversand_fuer
        self.assertEqual(f(2026, 4), ["Shopify", "AVO"])
        self.assertEqual(f(2025, 12), ["Shopify", "AVO"])
        self.assertEqual(f(2026, 5), [])
        self.assertEqual(f(2027, 1), [])
        self.assertEqual(f(2026, 5, ["AY"]), ["AY"])

    def test_ausgabe_ausserhalb_von_data_wird_abgelehnt(self):
        with self.assertRaises(ValueError):
            self.modul.extrahiere_datei(
                self.xlsx, [(2026, 1)], Path(self.tmp.name) / "woanders"
            )
        self.assertFalse((Path(self.tmp.name) / "woanders").exists())

    def test_fehlende_spalte_nennt_den_namen(self):
        baue(self.xlsx, ohne_spalte="Gesamt SLS")
        with self.assertRaises(self.modul.ExtraktionsFehler) as ctx:
            self.modul.extrahiere_datei(self.xlsx, [(2026, 1)], self.ausgabe)
        self.assertIn("Gesamt SLS", str(ctx.exception))

    def test_monat_ohne_zeilen_wird_gemeldet(self):
        with self.assertRaises(self.modul.ExtraktionsFehler):
            self.modul.extrahiere_datei(self.xlsx, [(2026, 7)], self.ausgabe)

    def test_kommandozeile(self):
        self.assertEqual(
            self.modul.main(
                [str(self.xlsx), "--monat", "2026-01", "-o", str(self.ausgabe)]
            ),
            0,
        )
        self.assertEqual(
            self.modul.main(
                [str(self.xlsx), "--monat", "2026-01", "-o", "/tmp/nicht-data"]
            ),
            2,
        )
        self.assertEqual(
            self.modul.main(
                [str(Path(self.tmp.name) / "fehlt.xlsx"), "--monat", "2026-01"]
            ),
            2,
        )

    def test_monat_format(self):
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            self.modul.main([str(self.xlsx), "--monat", "2026/01"])
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            self.modul.main([str(self.xlsx), "--monat", "2026-13"])
