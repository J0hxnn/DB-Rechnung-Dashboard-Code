import io
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from openpyxl import load_workbook

from .formate import lese_csv_text
from .kodierung import dekodiere
from .pruefung import FEHLER, WARNUNG, fehlerliste_xlsx, pruefe_tabelle
from .spalten import schlage_zuordnung_vor

FIXTURES = Path(settings.BASE_DIR) / "tests" / "fixtures" / "import"
STAMM = {"artikel": {"A-100", "A-200"}}


def lade(name, stamm=STAMM):
    tabelle = lese_csv_text(dekodiere((FIXTURES / name).read_bytes())[0])
    zuordnung = schlage_zuordnung_vor(tabelle[0])
    return pruefe_tabelle(tabelle, zuordnung, stamm, standard_basis="netto")


class Testdateien(SimpleTestCase):
    def test_gueltige_datei(self):
        e = lade("gueltig.csv")
        self.assertEqual(e.meldungen, [])
        self.assertFalse(e.blockiert)
        self.assertEqual(e.anzahl("ok"), 2)
        self.assertEqual(e.zeilen[0]["werte"]["betrag"], Decimal("1234.56"))
        self.assertEqual(e.zeilen[0]["werte"]["menge"], Decimal(2))

    def test_fehlende_spalte(self):
        e = lade("fehlende_spalte.csv")
        self.assertTrue(e.blockiert)
        m = e.meldungen[0]
        self.assertEqual((m.kategorie, m.schwere), ("struktur", FEHLER))
        self.assertIn("Pflichtspalte", m.text)
        self.assertIn("betrag", m.text)
        self.assertEqual(e.zeilen, [])

    def test_text_in_zahlenspalte(self):
        e = lade("text_in_zahlenspalte.csv")
        self.assertTrue(e.blockiert)
        texte = [m.text for m in e.meldungen]
        self.assertIn(
            "Zeile 2, Spalte „Nettoumsatz“, Wert „zwölf Euro“: Erwartet wird eine Zahl: „zwölf Euro“ ist kein gültiger Betrag.",
            texte,
        )
        self.assertTrue(
            any(
                "Zeile 3" in t and "Bestelldatum" in t and "32.03.2026" in t
                for t in texte
            )
        )
        self.assertTrue(
            any("Zeile 3" in t and "Anzahl" in t and "viele" in t for t in texte)
        )
        self.assertEqual(e.anzahl(FEHLER), 2)

    def test_dublette(self):
        e = lade("dublette.csv")
        self.assertFalse(e.blockiert)
        self.assertEqual(e.anzahl("ok"), 1)
        self.assertEqual(e.anzahl(WARNUNG), 1)
        m = e.meldungen[0]
        self.assertEqual((m.zeile, m.kategorie), (3, "dublette"))
        self.assertIn("Zeile 2", m.ursache)

    def test_leerzeilen(self):
        e = lade("leerzeilen.csv")
        self.assertFalse(e.blockiert)
        self.assertEqual(e.anzahl("ok"), 2)
        self.assertEqual(e.anzahl("leer"), 3)
        self.assertEqual([m.zeile for m in e.meldungen], [3, 4, 6])
        self.assertTrue(all(m.kategorie == "leerzeile" for m in e.meldungen))


class Regeln(SimpleTestCase):
    def test_unbekannter_artikel_blockiert_und_bietet_anlegen_an(self):
        e = lade("gueltig.csv", {"artikel": {"A-100"}})
        self.assertTrue(e.blockiert)
        m = e.meldungen[0]
        self.assertEqual(m.kategorie, "stammdaten")
        self.assertEqual(m.anlegbar, "artikel")
        self.assertIn("jetzt anlegen", m.ursache)
        self.assertEqual(e.anzulegen, {"artikel": {"A-200"}})

    def test_ohne_stammdatenbestand_wird_nicht_geprueft(self):
        self.assertFalse(lade("gueltig.csv", None).blockiert)

    def test_pflichtfeld_leer(self):
        tab = [["Datum", "Betrag"], ["01.03.2026", ""]]
        e = pruefe_tabelle(tab, schlage_zuordnung_vor(tab[0]), standard_basis="netto")
        self.assertTrue(e.blockiert)
        self.assertEqual(e.meldungen[0].kategorie, "pflichtfeld")

    def test_float_zelle_ohne_rundung(self):
        tab = [["Datum", "Betrag"], ["01.03.2026", 0.1]]
        e = pruefe_tabelle(tab, schlage_zuordnung_vor(tab[0]), standard_basis="netto")
        self.assertEqual(e.zeilen[0]["werte"]["betrag"], Decimal("0.1"))

    def test_steuersatz_prozent(self):
        tab = [
            ["Datum", "Betrag", "MwSt"],
            ["01.03.2026", "1", "19 %"],
            ["01.03.2026", "1", "0,19"],
        ]
        e = pruefe_tabelle(tab, schlage_zuordnung_vor(tab[0]), standard_basis="netto")
        self.assertEqual(e.zeilen[0]["werte"]["steuersatz"], Decimal("0.19"))
        self.assertEqual(e.zeilen[1]["werte"]["steuersatz"], Decimal("0.19"))

    def test_leere_datei(self):
        self.assertTrue(pruefe_tabelle([], {}).blockiert)

    def test_kurze_zeile_wird_aufgefuellt(self):
        tab = [["Datum", "Betrag"], ["01.03.2026"]]
        e = pruefe_tabelle(tab, schlage_zuordnung_vor(tab[0]), standard_basis="netto")
        self.assertEqual(e.meldungen[0].kategorie, "pflichtfeld")


class Gruppierung(SimpleTestCase):
    def test_fehler_gruppiert_und_gezaehlt(self):
        tab = [["Datum", "Betrag"]] + [["01.03.2026", "x"]] * 3 + [["01.03.2026", "y"]]
        e = pruefe_tabelle(tab, schlage_zuordnung_vor(tab[0]), standard_basis="netto")
        gruppen = dict(e.gruppen())
        self.assertEqual(sum(gruppen.values()), 4)
        self.assertEqual(len(gruppen), 1)

    def test_fehlerliste_als_excel(self):
        e = lade("text_in_zahlenspalte.csv")
        wb = load_workbook(io.BytesIO(fehlerliste_xlsx(e)))
        self.assertEqual(wb.sheetnames, ["Meldungen", "Zusammenfassung"])
        zeilen = list(wb["Meldungen"].iter_rows(values_only=True))
        self.assertEqual(zeilen[0][:4], ("Zeile", "Spalte", "Wert", "Schwere"))
        self.assertEqual(len(zeilen) - 1, len(e.meldungen))
        self.assertEqual(zeilen[1][0], 2)


class BasisRegel(SimpleTestCase):
    def test_fehlt_basis_ueberall_blockiert(self):
        tab = [["Datum", "Betrag"], ["01.03.2026", "1"]]
        e = pruefe_tabelle(tab, schlage_zuordnung_vor(tab[0]))
        self.assertTrue(e.blockiert)
        self.assertIn("Basis", e.meldungen[0].text)

    def test_basis_aus_vorlage(self):
        tab = [["Datum", "Betrag"], ["01.03.2026", "1"]]
        e = pruefe_tabelle(tab, schlage_zuordnung_vor(tab[0]), standard_basis="brutto")
        self.assertFalse(e.blockiert)
        self.assertEqual(e.zeilen[0]["werte"]["basis"], "brutto")

    def test_basis_aus_spalte_hat_vorrang(self):
        tab = [["Datum", "Betrag", "Basis"], ["01.03.2026", "1", "netto"]]
        e = pruefe_tabelle(tab, schlage_zuordnung_vor(tab[0]), standard_basis="brutto")
        self.assertEqual(e.zeilen[0]["werte"]["basis"], "netto")

    def test_leere_basiszelle_ohne_vorlage_ist_fehler(self):
        tab = [["Datum", "Betrag", "Basis"], ["01.03.2026", "1", ""]]
        e = pruefe_tabelle(tab, schlage_zuordnung_vor(tab[0]))
        self.assertTrue(e.blockiert)
        self.assertEqual(e.meldungen[0].kategorie, "pflichtfeld")

    def test_ungueltige_basis(self):
        tab = [["Datum", "Betrag", "Basis"], ["01.03.2026", "1", "xyz"]]
        e = pruefe_tabelle(tab, schlage_zuordnung_vor(tab[0]), standard_basis="netto")
        self.assertTrue(e.blockiert)
