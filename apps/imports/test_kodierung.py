from django.test import SimpleTestCase

from .formate import FormatFehler, lese_csv_text
from .kodierung import dekodiere, erkenne_kodierung

INHALT = "Artikel;Größe;Preis\nMüller;XL;12,50 €\n"


class Kodierung(SimpleTestCase):
    def test_drei_kodierungen_ergeben_identische_daten(self):
        varianten = {
            "utf-8": INHALT.encode("utf-8"),
            "utf-8-sig": INHALT.encode("utf-8-sig"),
            "cp1252": INHALT.encode("cp1252"),
        }
        ergebnisse = {n: lese_csv_text(dekodiere(d)[0]) for n, d in varianten.items()}
        erwartet = [["Artikel", "Größe", "Preis"], ["Müller", "XL", "12,50 €"]]
        for name, zeilen in ergebnisse.items():
            with self.subTest(name=name):
                self.assertEqual(zeilen, erwartet)

    def test_erkannte_namen(self):
        self.assertEqual(erkenne_kodierung(INHALT.encode("utf-8")), "utf-8")
        self.assertEqual(erkenne_kodierung(INHALT.encode("utf-8-sig")), "utf-8-sig")
        self.assertEqual(erkenne_kodierung(INHALT.encode("cp1252")), "cp1252")

    def test_bom_landet_nicht_im_ersten_spaltennamen(self):
        zeilen = lese_csv_text(dekodiere(INHALT.encode("utf-8-sig"))[0])
        self.assertEqual(zeilen[0][0], "Artikel")
        self.assertFalse(zeilen[0][0].startswith("﻿"))

    def test_utf16_mit_bom(self):
        text, name = dekodiere(INHALT.encode("utf-16"))
        self.assertEqual(text, INHALT)
        self.assertEqual(name, "utf-16")

    def test_reines_ascii_ist_utf8(self):
        self.assertEqual(erkenne_kodierung(b"a;b\n1;2\n"), "utf-8")

    def test_unlesbare_bytes(self):
        with self.assertRaises(FormatFehler):
            erkenne_kodierung(b"\x81\x8d\x8f\x90\x9d")
