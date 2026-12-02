import io
from decimal import Decimal
from typing import Any

import pytest
from openpyxl import load_workbook

from apps.reports.xlsx_export import (
    GELD_FORMAT,
    Spalte,
    entschaerfen,
    summen,
    tabelle_zu_xlsx,
    xlsx_antwort,
)

SPALTEN = [Spalte("Artikel"), Spalte("Umsatz", "geld"), Spalte("Menge", "zahl")]
D = Decimal


def _lesen(daten: bytes) -> Any:
    return load_workbook(io.BytesIO(daten)).active


def test_beträge_sind_zahlen_mit_geldformat() -> None:
    blatt = _lesen(tabelle_zu_xlsx(SPALTEN, [["A", D("1234.56"), D("3")]]))
    zelle = blatt["B2"]
    assert isinstance(zelle.value, int | float)
    assert zelle.number_format == GELD_FORMAT
    assert (
        zelle.number_format == '#,##0.00 "€"'
    )  # entspricht #.##0,00 € im deutschen Excel


def test_ruecklese_summen_identisch() -> None:
    zeilen = [[f"A{i}", D(i * 7) / D(100) + D("0.01"), D(i)] for i in range(1, 501)]
    erwartet = summen(SPALTEN, zeilen)
    blatt = _lesen(tabelle_zu_xlsx(SPALTEN, zeilen, summenzeile=True))
    assert blatt.max_row == 502
    assert D(str(blatt["B502"].value)) == erwartet[1]
    # Einzelwerte exakt zurück, Summe der gelesenen Zeilen = Summe der Plattform
    gelesen = [D(str(blatt.cell(row=r, column=2).value)) for r in range(2, 502)]
    assert sum(gelesen, D(0)) == erwartet[1]
    assert gelesen == [z[1] for z in zeilen]


@pytest.mark.parametrize(
    "text",
    [
        "=1+1",
        "+1",
        "-1+2",
        "@SUM(A1)",
        "\t=1",
        "\r=1",
        "\n=1",
        "＝1+1",
        "＋1",
        "－1",
        "＠x",
    ],
)
def test_formeln_werden_entschaerft(text: str) -> None:
    blatt = _lesen(tabelle_zu_xlsx(SPALTEN, [[text, D("1.00"), D("1")]]))
    # OOXML schreibt CR als _x000D_ (Excel liest es als Zeilenumbruch zurück)
    wert = str(blatt["A2"].value).replace("_x000D_", "\r")
    assert wert == "'" + text
    assert blatt["A2"].data_type == "s"  # Text, nie Formel


def test_normale_texte_bleiben_unveraendert() -> None:
    assert entschaerfen("Kaffee 1=2") == "Kaffee 1=2"
    assert entschaerfen("Müller & Söhne") == "Müller & Söhne"


def test_echte_negative_zahlen_bleiben_zahlen() -> None:
    blatt = _lesen(tabelle_zu_xlsx(SPALTEN, [["Retoure", D("-12.50"), D("-1")]]))
    assert blatt["B2"].data_type == "n"
    assert D(str(blatt["B2"].value)) == D("-12.50")


def test_kopfzeile_wird_ebenfalls_entschaerft() -> None:
    blatt = _lesen(tabelle_zu_xlsx([Spalte("=EVIL()")], [["x"]]))
    assert blatt["A1"].value == "'=EVIL()"


def test_zu_genaue_werte_werden_abgelehnt() -> None:
    with pytest.raises(ValueError):
        tabelle_zu_xlsx(SPALTEN, [["A", D("12345678901234567.89"), D("1")]])


def test_float_statt_decimal_wird_abgelehnt() -> None:
    with pytest.raises(TypeError):
        tabelle_zu_xlsx(SPALTEN, [["A", 1.5, D("1")]])


def test_falsche_zeilenlaenge_und_blattname() -> None:
    with pytest.raises(ValueError):
        tabelle_zu_xlsx(SPALTEN, [["A", D("1")]])
    with pytest.raises(ValueError):
        tabelle_zu_xlsx(SPALTEN, [], blattname="a/b")
    with pytest.raises(ValueError):
        tabelle_zu_xlsx(SPALTEN, [], blattname="x" * 32)


def test_leere_zellen_und_leere_tabelle() -> None:
    blatt = _lesen(tabelle_zu_xlsx(SPALTEN, [[None, None, None]]))
    assert blatt["A2"].value is None


def test_download_antwort() -> None:
    r = xlsx_antwort(b"x", 'Rangliste "Q1"/../x')
    assert r["Content-Disposition"] == 'attachment; filename="Rangliste__Q1__.._x.xlsx"'
    assert "spreadsheetml" in r["Content-Type"]
