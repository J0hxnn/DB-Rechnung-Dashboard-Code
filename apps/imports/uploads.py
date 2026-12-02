"""Sichere Annahme von Importdateien (T-059).

Geprüft wird der Inhalt, nie der Content-Type oder allein die Endung:
Eine Datei gilt nur dann als xlsx, wenn sie ein gültiges, nicht makrofähiges
OOXML-Archiv ist und sich einlesen lässt; als csv nur, wenn sie Text ist.
"""

import csv
import io
import secrets
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError

ERLAUBTE_ENDUNGEN = (".xlsx", ".csv")
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # alte .xls
_MAKRO_TYPEN = (b"macroEnabled", b"vbaProject")
_BLOCK = 1024 * 1024


@dataclass(frozen=True)
class GeprueftDatei:
    art: str  # 'xlsx' | 'csv'
    groesse: int


def _fehler(text):
    return ValidationError(text, code="upload_abgelehnt")


def _lies_kopf(datei, n=8):
    datei.seek(0)
    kopf = datei.read(n)
    datei.seek(0)
    return kopf


def _pruefe_groesse(datei):
    datei.seek(0, io.SEEK_END)
    groesse = datei.tell()
    datei.seek(0)
    if groesse == 0:
        raise _fehler("Die Datei ist leer.")
    if groesse > settings.IMPORT_MAX_UPLOAD_BYTES:
        mb = settings.IMPORT_MAX_UPLOAD_BYTES // (1024 * 1024)
        raise _fehler(f"Die Datei ist größer als {mb} MB.")
    return groesse


def _pruefe_xlsx(datei):
    try:
        archiv = zipfile.ZipFile(datei)
    except zipfile.BadZipFile:
        raise _fehler("Die Datei ist keine gültige Excel-Datei (.xlsx).") from None
    with archiv:
        infos = archiv.infolist()
        if len(infos) > settings.IMPORT_MAX_ZIP_MEMBERS:
            raise _fehler("Die Excel-Datei enthält zu viele Bestandteile.")
        # Header-Angaben können lügen: erst grob prüfen, dann real zählen.
        if sum(i.file_size for i in infos) > settings.IMPORT_MAX_UNPACKED_BYTES:
            raise _fehler("Die Excel-Datei ist entpackt zu groß.")
        namen = {i.filename for i in infos}
        if "[Content_Types].xml" not in namen or "xl/workbook.xml" not in namen:
            raise _fehler("Die Datei ist keine gültige Excel-Datei (.xlsx).")
        if any("vbaproject" in n.lower() for n in namen):
            raise _fehler("Dateien mit Makros (.xlsm) werden nicht angenommen.")
        gelesen = 0
        try:
            for info in infos:
                with archiv.open(info) as teil:
                    if info.filename == "[Content_Types].xml":
                        inhalt = teil.read(_BLOCK)
                        gelesen += len(inhalt)
                        if any(m in inhalt for m in _MAKRO_TYPEN):
                            raise _fehler(
                                "Dateien mit Makros (.xlsm) werden nicht angenommen."
                            )
                    while block := teil.read(_BLOCK):
                        gelesen += len(block)
                        if gelesen > settings.IMPORT_MAX_UNPACKED_BYTES:
                            raise _fehler("Die Excel-Datei ist entpackt zu groß.")
        except zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError:
            raise _fehler("Die Excel-Datei ist beschädigt.") from None
    # Erfolgreiches Einlesen: openpyxl, ohne Formelauswertung, ohne Makros.
    from openpyxl import load_workbook

    datei.seek(0)
    try:
        mappe = load_workbook(datei, read_only=True, data_only=True, keep_vba=False)
        mappe.close()
    except Exception:  # noqa: BLE001 - openpyxl wirft je nach Defekt viele Typen
        raise _fehler("Die Excel-Datei lässt sich nicht einlesen.") from None
    finally:
        datei.seek(0)


def _pruefe_csv(datei):
    probe = datei.read(_BLOCK)
    datei.seek(0)
    if b"\x00" in probe:
        raise _fehler("Die Datei ist keine Textdatei (.csv).")
    text = None
    for kodierung in ("utf-8-sig", "cp1252"):
        try:
            text = probe.decode(kodierung)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise _fehler("Die CSV-Datei hat eine unbekannte Zeichenkodierung.")
    try:
        list(
            csv.reader(
                io.StringIO(text),
                delimiter=";" if text.count(";") >= text.count(",") else ",",
            )
        )
    except csv.Error:
        raise _fehler("Die CSV-Datei lässt sich nicht einlesen.") from None


def pruefe_upload(datei, dateiname):
    """Prüft eine hochgeladene Datei; wirft ValidationError mit deutscher Meldung."""
    endung = Path(dateiname or "").suffix.lower()
    if endung not in ERLAUBTE_ENDUNGEN:
        raise _fehler("Erlaubt sind nur .xlsx- und .csv-Dateien.")
    groesse = _pruefe_groesse(datei)
    kopf = _lies_kopf(datei)
    if kopf.startswith(_OLE_MAGIC):
        raise _fehler("Alte Excel-Dateien (.xls) werden nicht angenommen.")
    if kopf[:2] == b"MZ":
        raise _fehler("Ausführbare Dateien werden nicht angenommen.")
    if endung == ".xlsx":
        _pruefe_xlsx(datei)
        return GeprueftDatei("xlsx", groesse)
    _pruefe_csv(datei)
    return GeprueftDatei("csv", groesse)


def speichere_upload(datei, art):
    """Speichert unter zufälligem Namen außerhalb des Web-Verzeichnisses."""
    ziel_dir = Path(settings.IMPORT_UPLOAD_DIR)
    ziel_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    ziel = ziel_dir / f"{secrets.token_hex(16)}.{art}"
    datei.seek(0)
    with open(ziel, "xb") as out:
        while block := datei.read(_BLOCK):
            out.write(block)
    ziel.chmod(0o600)
    return ziel
