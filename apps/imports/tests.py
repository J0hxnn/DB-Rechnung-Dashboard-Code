import io
import tempfile
import zipfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, override_settings
from openpyxl import Workbook

from .forms import UploadForm
from .uploads import pruefe_upload, speichere_upload


def xlsx_bytes():
    wb = Workbook()
    wb.active.append(["Artikel", "Umsatz"])
    wb.active.append(["A-1", 12])
    puffer = io.BytesIO()
    wb.save(puffer)
    return puffer.getvalue()


def zip_mit(extra):
    """Gültige xlsx plus zusätzliche Dateien."""
    puffer = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(xlsx_bytes())) as quelle,
        zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as ziel,
    ):
        for info in quelle.infolist():
            ziel.writestr(info.filename, quelle.read(info))
        for name, inhalt in extra.items():
            ziel.writestr(name, inhalt)
    return puffer.getvalue()


def pruefe(inhalt, name):
    return pruefe_upload(io.BytesIO(inhalt), name)


class EndungenUndInhalt(SimpleTestCase):
    def test_xlsx_und_csv_werden_angenommen(self):
        self.assertEqual(pruefe(xlsx_bytes(), "a.xlsx").art, "xlsx")
        self.assertEqual(
            pruefe("Artikel;Umsatz\nA-1;1,5\n".encode(), "a.csv").art, "csv"
        )
        self.assertEqual(pruefe("Müller;€\n".encode("cp1252"), "B.CSV").art, "csv")

    def test_unerlaubte_endungen_werden_abgelehnt(self):
        for name in ("a.xlsm", "a.xls", "a.exe", "a.txt", "a"):
            with self.subTest(name=name), self.assertRaises(ValidationError):
                pruefe(xlsx_bytes(), name)

    def test_xlsm_inhalt_unter_xlsx_endung_wird_abgelehnt(self):
        with self.assertRaises(ValidationError):
            pruefe(zip_mit({"xl/vbaProject.bin": b"x"}), "a.xlsx")

    def test_umbenannte_exe_wird_abgelehnt(self):
        for name in ("a.xlsx", "a.csv"):
            with self.subTest(name=name), self.assertRaises(ValidationError):
                pruefe(b"MZ\x90\x00" + b"\x00" * 200, name)

    def test_umbenannte_alte_xls_wird_abgelehnt(self):
        with self.assertRaises(ValidationError):
            pruefe(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100, "a.xlsx")

    def test_beliebiger_text_als_xlsx_wird_abgelehnt(self):
        with self.assertRaises(ValidationError):
            pruefe(b"kein zip", "a.xlsx")

    def test_binaerdatei_als_csv_wird_abgelehnt(self):
        with self.assertRaises(ValidationError):
            pruefe(b"a;b\x00\x01\x02", "a.csv")

    def test_leere_datei_wird_abgelehnt(self):
        with self.assertRaises(ValidationError):
            pruefe(b"", "a.csv")

    def test_content_type_zaehlt_nicht(self):
        form = UploadForm(
            files={
                "datei": SimpleUploadedFile(
                    "a.xlsx",
                    b"MZ" + b"\x00" * 50,
                    content_type="application/vnd.ms-excel",
                )
            }
        )
        self.assertFalse(form.is_valid())


class Groessenlimits(SimpleTestCase):
    @override_settings(IMPORT_MAX_UPLOAD_BYTES=100)
    def test_zu_grosse_datei_wird_abgelehnt(self):
        with self.assertRaises(ValidationError):
            pruefe(b"a;b\n" * 100, "a.csv")

    @override_settings(IMPORT_MAX_UPLOAD_BYTES=100)
    def test_formular_prueft_groesse_eigenstaendig(self):
        form = UploadForm(files={"datei": SimpleUploadedFile("a.csv", b"a;b\n" * 100)})
        self.assertFalse(form.is_valid())
        self.assertIn("größer", form.errors["datei"][0])

    @override_settings(IMPORT_MAX_UNPACKED_BYTES=1024 * 1024)
    def test_zip_bombe_wird_abgelehnt(self):
        bombe = zip_mit({"xl/worksheets/gross.xml": b"0" * (5 * 1024 * 1024)})
        self.assertLess(len(bombe), 100 * 1024)  # klein gepackt, groß entpackt
        with self.assertRaises(ValidationError):
            pruefe(bombe, "a.xlsx")

    @override_settings(IMPORT_MAX_UNPACKED_BYTES=1024 * 1024)
    def test_zip_bombe_mit_falscher_headergroesse(self):
        bombe = zip_mit({"xl/worksheets/gross.xml": b"0" * (5 * 1024 * 1024)})
        # file_size im Header auf 1 Byte fälschen: reales Entpacken muss trotzdem greifen
        daten = bytearray(bombe)
        with zipfile.ZipFile(io.BytesIO(bombe)) as z:
            info = z.getinfo("xl/worksheets/gross.xml")
        gross = (5 * 1024 * 1024).to_bytes(4, "little")
        klein = (1).to_bytes(4, "little")
        for pos in range(len(daten) - 3):
            if daten[pos : pos + 4] == gross:
                daten[pos : pos + 4] = klein
        with self.assertRaises(ValidationError):
            pruefe(bytes(daten), "a.xlsx")

    @override_settings(IMPORT_MAX_ZIP_MEMBERS=3)
    def test_zu_viele_zipteile(self):
        with self.assertRaises(ValidationError):
            pruefe(xlsx_bytes(), "a.xlsx")


class Speicherung(SimpleTestCase):
    def test_zufaelliger_name_ausserhalb_des_webverzeichnisses(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            override_settings(IMPORT_UPLOAD_DIR=Path(tmp) / "uploads"),
        ):
            a = speichere_upload(io.BytesIO(b"a;b\n"), "csv")
            b = speichere_upload(io.BytesIO(b"a;b\n"), "csv")
            self.assertNotEqual(a.name, b.name)
            self.assertEqual(a.read_bytes(), b"a;b\n")
            self.assertEqual(a.suffix, ".csv")
            self.assertEqual(len(a.stem), 32)
            self.assertEqual(a.parent, Path(tmp) / "uploads")

    def test_upload_verzeichnis_liegt_nicht_unter_static_oder_media(self):
        from django.conf import settings

        pfad = Path(settings.IMPORT_UPLOAD_DIR).resolve()
        self.assertFalse(
            hasattr(settings, "MEDIA_ROOT")
            and settings.MEDIA_ROOT
            and pfad.is_relative_to(Path(settings.MEDIA_ROOT).resolve())
        )
        self.assertFalse(
            settings.STATIC_ROOT
            and pfad.is_relative_to(Path(settings.STATIC_ROOT).resolve())
        ) if getattr(settings, "STATIC_ROOT", None) else None
