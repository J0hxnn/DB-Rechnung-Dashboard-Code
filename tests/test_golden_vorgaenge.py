"""Excel-Abgleich der Vorgangskette (T-058): synthetischer Monat im Repo, echte Monate über REFERENZ_DIR."""

import os
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest import TestCase, skipUnless

from calc.abgleich import ReferenzFehler
from calc.abgleich_vorgaenge import vergleiche_vorgaenge

SYNTHETISCH = (
    Path(__file__).resolve().parent / "fixtures" / "referenz_vorgaenge" / "synthetisch"
)
REFERENZ_DIR = os.environ.get("REFERENZ_DIR", "")


class SynthetischerMonatTest(TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ordner = Path(self.tmp.name) / "monat"
        shutil.copytree(SYNTHETISCH, self.ordner)

    def ersetze(self, datei: str, alt: str, neu: str) -> None:
        pfad = self.ordner / datei
        text = pfad.read_text(encoding="utf-8")
        self.assertIn(alt, text)
        pfad.write_text(text.replace(alt, neu, 1), encoding="utf-8")

    def test_handgerechneter_monat_stimmt_centgenau(self):
        a = vergleiche_vorgaenge(SYNTHETISCH)
        self.assertTrue(a.ok, a.bericht())
        self.assertGreater(a.verglichen, 30)  # 5 Zeilen x 6 Felder + Summen

    def test_abweichung_in_einer_zeile_nennt_zelle_und_differenz(self):
        self.ersetze("vorgaenge.csv", ";6;3;23.5", ";6;3;23.6")
        a = vergleiche_vorgaenge(self.ordner)
        self.assertFalse(a.ok)
        zeilen = [x.zeile() for x in a.abweichungen]
        self.assertTrue(
            any("Zeile 3" in z and "db" in z and "-0.1" in z for z in zeilen), zeilen
        )

    def test_abweichung_in_der_summe_wird_gemeldet(self):
        self.ersetze("erwartet.csv", "gesamt;;db;126.00", "gesamt;;db;126.01")
        a = vergleiche_vorgaenge(self.ordner)
        (x,) = a.abweichungen
        self.assertEqual(x.zelle, "gesamt//db")
        self.assertEqual(x.erwartet, Decimal("126.01"))
        self.assertEqual(x.berechnet, Decimal("126.00"))
        self.assertEqual(x.differenz, Decimal("-0.01"))

    def test_summe_wird_erst_am_ende_gerundet(self):
        # Excel-Gleitkommaspuren in den Zeilen dürfen keine Cent-Abweichung der Summe erzeugen.
        self.ersetze(
            "vorgaenge.csv",
            ";50;7.5;10;6;6;20.5\n",
            ";50.0000000000001;7.5;10;6;6;20.5\n",
        )
        self.assertTrue(vergleiche_vorgaenge(self.ordner).ok)

    def test_rundungsgrenzfall_wird_getrennt_gemeldet_und_nicht_als_abweichung(self):
        # Excel-Summe liegt (Gleitkommaspur) knapp unter der Cent-Hälfte, Decimal exakt darauf.
        self.ersetze("erwartet.csv", "gesamt;;db;126.00", "gesamt;;db;125.99")
        a = vergleiche_vorgaenge(self.ordner)
        self.assertFalse(a.ok)  # ohne Rohwert ist es eine echte Abweichung
        (self.ordner / "erwartet.csv").write_text(
            "ebene;schluessel;feld;wert;roh\ngesamt;;db;125.99;125.9999999999999\n",
            encoding="utf-8",
        )
        b = vergleiche_vorgaenge(self.ordner)
        self.assertTrue(b.ok, b.bericht())
        (g,) = b.grenzfaelle
        self.assertEqual(g.zelle, "gesamt//db")
        self.assertIn("Rundungsgrenzfall", b.bericht())

    def test_roh_wert_der_wirklich_abweicht_bleibt_eine_abweichung(self):
        (self.ordner / "erwartet.csv").write_text(
            "ebene;schluessel;feld;wert;roh\ngesamt;;db;125.99;125.99\n",
            encoding="utf-8",
        )
        self.assertFalse(vergleiche_vorgaenge(self.ordner).ok)

    def test_kanal_ohne_rueckversand_aus_den_parametern(self):
        pfad = self.ordner / "parameter.csv"
        pfad.write_text(
            pfad.read_text(encoding="utf-8") + "ohne_rueckversand;AY;1\n",
            encoding="utf-8",
        )
        self.assertFalse(
            vergleiche_vorgaenge(self.ordner).ok
        )  # Erwartung rechnet mit Rückversand

    def test_fehlende_datei(self):
        (self.ordner / "parameter.csv").unlink()
        with self.assertRaises(ReferenzFehler):
            vergleiche_vorgaenge(self.ordner)

    def test_zahl_mit_ort_in_der_meldung(self):
        self.ersetze("vorgaenge.csv", ";119.00;2;1;10.00;", ";abc;2;1;10.00;")
        with self.assertRaises(ReferenzFehler) as ctx:
            vergleiche_vorgaenge(self.ordner)
        self.assertIn("vorgaenge.csv", str(ctx.exception))
        self.assertIn("abc", str(ctx.exception))

    def test_ohne_zeilenerwartung_nur_summen(self):
        text = (self.ordner / "vorgaenge.csv").read_text(encoding="utf-8").splitlines()
        kopf = text[0].split(";")[:10]
        (self.ordner / "vorgaenge.csv").write_text(
            "\n".join(";".join(z.split(";")[:10]) for z in text) + "\n",
            encoding="utf-8",
        )
        self.assertEqual(kopf[-1], "sls_je_artikel")
        a = vergleiche_vorgaenge(self.ordner)
        self.assertTrue(a.ok, a.bericht())

    def test_bericht_nennt_monat_und_zahlen(self):
        self.assertIn("monat", vergleiche_vorgaenge(self.ordner).bericht())


@skipUnless(
    REFERENZ_DIR,
    "Referenzmonate fehlen: REFERENZ_DIR nicht gesetzt (echte Daten liegen nicht im Repo)",
)
class EchteReferenzmonateTest(TestCase):
    def test_alle_monate_stimmen_mit_der_excel_ueberein(self):
        monate = sorted(
            p for p in Path(REFERENZ_DIR).iterdir() if (p / "vorgaenge.csv").is_file()
        )
        self.assertTrue(
            monate, f"Keine Monatsordner mit vorgaenge.csv in {REFERENZ_DIR}"
        )
        for ordner in monate:
            with self.subTest(monat=ordner.name):
                a = vergleiche_vorgaenge(ordner)
                self.assertTrue(a.ok, a.bericht())
