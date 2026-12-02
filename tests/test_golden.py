"""Golden-File-Abgleich (T-058): jeder Ordner unter tests/fixtures/referenz/ wird nachgerechnet.

Als unittest geschrieben, damit auch scripts/check_calc_coverage.sh (Django-Runner) die Tests
von calc/abgleich.py mitzählt; pytest führt sie ebenso aus.
"""

import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from calc.abgleich import (
    Abgleich,
    ReferenzFehler,
    berechne_zellen,
    referenzmonate,
    vergleiche_monat,
)
from calc.stufen import StufenFehler

WURZEL = Path(__file__).parent / "fixtures" / "referenz"
MONATE = referenzmonate(WURZEL)
ZIEL_MONATE = 3  # T-058: mindestens drei Monate
ERGEBNISSE: list[Abgleich] = []


class Referenzmonate(unittest.TestCase):
    def test_es_gibt_mindestens_einen_referenzmonat(self) -> None:
        self.assertTrue(MONATE, f"Kein Referenzmonat unter {WURZEL}")

    def test_jeder_referenzmonat_stimmt_centgenau(self) -> None:
        for monat in MONATE:
            with self.subTest(monat=monat.name):
                ergebnis = vergleiche_monat(monat)
                ERGEBNISSE.append(ergebnis)
                self.assertTrue(ergebnis.ok, "\n" + ergebnis.bericht())
                self.assertGreater(ergebnis.verglichen, 0)


class PruefungDesPruefers(unittest.TestCase):
    """Der Abgleich muss Abweichungen und kaputte Eingaben wirklich finden."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.kopie = Path(tmp.name) / "monat"
        shutil.copytree(MONATE[0], self.kopie)

    def ersetze(self, datei: str, alt: str, neu: str) -> None:
        pfad = self.kopie / datei
        text = pfad.read_text(encoding="utf-8")
        self.assertIn(alt, text)
        pfad.write_text(text.replace(alt, neu, 1), encoding="utf-8")

    def test_ein_cent_abweichung_wird_gefunden(self) -> None:
        self.ersetze(
            "erwartet.csv", "kanal;Shop A;db:DB I;48.40", "kanal;Shop A;db:DB I;48.41"
        )
        ergebnis = vergleiche_monat(self.kopie)
        self.assertFalse(ergebnis.ok)
        (a,) = ergebnis.abweichungen
        self.assertEqual(a.zelle, "kanal/Shop A/db:DB I")
        self.assertEqual(
            (a.erwartet, a.berechnet, a.differenz),
            (Decimal("48.41"), Decimal("48.40"), Decimal("-0.01")),
        )
        self.assertIn(
            "Excel 48.41, Plattform 48.40, Differenz -0.01", ergebnis.bericht()
        )

    def test_geaenderte_rohdaten_fuehren_zu_abweichungen(self) -> None:
        self.ersetze(
            "daten.csv", "Shop A;A-1;;100.00;netto;", "Shop A;A-1;;100.01;netto;"
        )
        ergebnis = vergleiche_monat(self.kopie)
        zellen = {a.zelle for a in ergebnis.abweichungen}
        self.assertLessEqual(
            {"gesamt//erloese", "kanal/Shop A/erloese", "artikel/A-1/erloese"}, zellen
        )
        self.assertEqual(ergebnis.verglichen, 25)

    def test_nicht_berechnete_zelle_wird_gemeldet(self) -> None:
        with (self.kopie / "erwartet.csv").open("a", encoding="utf-8") as f:
            f.write("artikel;A-9;erloese;1.00\n")
        (a,) = vergleiche_monat(self.kopie).abweichungen
        self.assertEqual(a.zelle, "artikel/A-9/erloese")
        self.assertIsNone(a.berechnet)
        self.assertIn("nicht berechnet", a.zeile())

    def test_zusaetzliche_berechnete_zellen_sind_keine_abweichung(self) -> None:
        pfad = self.kopie / "erwartet.csv"
        zeilen = pfad.read_text(encoding="utf-8").splitlines()
        pfad.write_text(
            "\n".join(z for z in zeilen if not z.startswith("artikel;A-2")) + "\n",
            encoding="utf-8",
        )
        ergebnis = vergleiche_monat(self.kopie)
        self.assertTrue(ergebnis.ok)
        self.assertEqual(ergebnis.zusaetzlich, 5)

    def test_rundung_halb_nach_oben_wie_excel(self) -> None:
        # 0,005 netto ist ein Halb-Fall: Excel rundet weg von der Null, also 0,01 (nicht 0,00).
        (self.kopie / "daten.csv").write_text(
            "kanal;artikel;kostenart;betrag;basis;steuersatz\nK;X;;0.005;netto;\n",
            encoding="utf-8",
        )
        self.assertEqual(
            berechne_zellen(self.kopie)["gesamt//erloese"], Decimal("0.01")
        )

    def test_zahlen_sind_decimal(self) -> None:
        self.assertTrue(
            all(isinstance(w, Decimal) for w in berechne_zellen(self.kopie).values())
        )

    def test_fehlerhafte_referenzordner_werden_abgelehnt(self) -> None:
        faelle = [
            (
                "erwartet.csv",
                "ebene;schluessel;feld;wert\nquatsch;;erloese;1\n",
                "Ebene",
            ),
            (
                "erwartet.csv",
                "ebene;schluessel;feld;wert\ngesamt;;erloese;x\n",
                "keine Zahl",
            ),
            ("erwartet.csv", "ebene;schluessel;feld;wert\n", "keine Zellen"),
            (
                "erwartet.csv",
                "ebene;schluessel;feld;wert\ngesamt;;erloese;1\ngesamt;;erloese;2\n",
                "doppelt",
            ),
            ("erwartet.csv", "ebene;feld;wert\n", r"Spalte\(n\) fehlen"),
            (
                "daten.csv",
                "kanal;artikel;kostenart;betrag;basis;steuersatz\nK;A;;1;zwischen;\n",
                "Basis",
            ),
        ]
        for datei, inhalt, teil in faelle:
            with self.subTest(datei=datei, teil=teil):
                original = (self.kopie / datei).read_text(encoding="utf-8")
                (self.kopie / datei).write_text(inhalt, encoding="utf-8")
                with self.assertRaisesRegex(ReferenzFehler, teil):
                    vergleiche_monat(self.kopie)
                (self.kopie / datei).write_text(original, encoding="utf-8")

    def test_fehlende_datei(self) -> None:
        (self.kopie / "stufen.csv").unlink()
        with self.assertRaisesRegex(ReferenzFehler, "fehlt"):
            vergleiche_monat(self.kopie)

    def test_kostenart_ohne_stufe_blockiert(self) -> None:
        self.ersetze("kostenarten.csv", "Miete;DB II\n", "")
        with self.assertRaises(StufenFehler):
            vergleiche_monat(self.kopie)
