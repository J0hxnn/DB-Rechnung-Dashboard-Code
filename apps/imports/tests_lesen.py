import io
import zipfile

from django.test import SimpleTestCase
from openpyxl import Workbook

from .lesen import DateiNichtLesbar, lese_xlsx, pruefe_xml_schutz


def mappe_mit_formel():
    wb = Workbook()
    ws = wb.active
    ws.append(["a", "b"])
    ws.append([2, "=A2*21"])
    ws.append([1, '=HYPERLINK("http://x","y")'])
    puffer = io.BytesIO()
    wb.save(puffer)
    return puffer.getvalue()


def mit_ersetztem_blatt(xlsx, blatt_xml):
    puffer = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(xlsx)) as q,
        zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z,
    ):
        for info in q.infolist():
            daten = q.read(info)
            if info.filename == "xl/worksheets/sheet1.xml":
                daten = blatt_xml
            z.writestr(info.filename, daten)
    return puffer.getvalue()


class SicheresEinlesen(SimpleTestCase):
    def test_defusedxml_ist_installiert(self):
        pruefe_xml_schutz()
        import defusedxml

        self.assertTrue(defusedxml.__version__)

    def test_formeln_werden_nie_ausgewertet(self):
        zeilen = lese_xlsx(io.BytesIO(mappe_mit_formel()))
        # Kein gespeicherter Wert vorhanden -> None, nicht 42 und keine Formel
        self.assertEqual(zeilen[1], (2, None))
        self.assertEqual(zeilen[2], (1, None))

    def test_gespeicherter_wert_wird_gelesen_nicht_die_formel(self):
        xlsx = mappe_mit_formel()
        blatt = (
            '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/'
            'spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1"><f>1+1</f><v>7</v>'
            "</c></row></sheetData></worksheet>"
        ).encode()
        zeilen = lese_xlsx(io.BytesIO(mit_ersetztem_blatt(xlsx, blatt)))
        self.assertEqual(zeilen[0], (7,))  # gespeicherter Wert, nicht 2

    def test_entity_expansion_wird_abgewehrt(self):
        bombe = (
            '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaaaaaaaa">'
            '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
            '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>&c;</t></is></c></row>'
            "</sheetData></worksheet>"
        ).encode()
        with self.assertRaises(DateiNichtLesbar):
            lese_xlsx(io.BytesIO(mit_ersetztem_blatt(mappe_mit_formel(), bombe)))

    def test_xxe_externe_entitaet_wird_abgewehrt(self):
        xxe = (
            '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>&x;</t></is></c></row>'
            "</sheetData></worksheet>"
        ).encode()
        with self.assertRaises(DateiNichtLesbar):
            lese_xlsx(io.BytesIO(mit_ersetztem_blatt(mappe_mit_formel(), xxe)))

    def test_kein_office_im_projekt(self):
        import importlib.util

        for name in ("uno", "win32com", "xlwings"):
            self.assertIsNone(importlib.util.find_spec(name), name)
