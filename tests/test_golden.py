"""Golden-File-Abgleich (T-058): jeder Ordner unter tests/fixtures/referenz/ wird nachgerechnet."""

import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from calc.abgleich import (
    Abgleich,
    ReferenzFehler,
    berechne_zellen,
    referenzmonate,
    vergleiche_monat,
)

WURZEL = Path(__file__).parent / "fixtures" / "referenz"
MONATE = referenzmonate(WURZEL)
ZIEL_MONATE = 3  # T-058: mindestens drei Monate
ERGEBNISSE: list[Abgleich] = []


@pytest.mark.parametrize("monat", MONATE, ids=lambda p: p.name)
def test_referenzmonat_stimmt_centgenau(monat: Path) -> None:
    ergebnis = vergleiche_monat(monat)
    ERGEBNISSE.append(ergebnis)
    assert ergebnis.ok, "\n" + ergebnis.bericht()
    assert ergebnis.verglichen > 0


def test_es_gibt_mindestens_einen_referenzmonat() -> None:
    assert MONATE, f"Kein Referenzmonat unter {WURZEL}"


# ---- Prüfung des Prüfers: der Abgleich muss Abweichungen wirklich finden ----------------


@pytest.fixture
def kopie(tmp_path: Path) -> Path:
    ziel = tmp_path / "monat"
    shutil.copytree(MONATE[0], ziel)
    return ziel


def _ersetze(datei: Path, alt: str, neu: str) -> None:
    text = datei.read_text(encoding="utf-8")
    assert alt in text
    datei.write_text(text.replace(alt, neu, 1), encoding="utf-8")


def test_ein_cent_abweichung_wird_gefunden(kopie: Path) -> None:
    _ersetze(
        kopie / "erwartet.csv",
        "kanal;Shop A;db:DB I;48.40",
        "kanal;Shop A;db:DB I;48.41",
    )
    ergebnis = vergleiche_monat(kopie)
    assert not ergebnis.ok
    (a,) = ergebnis.abweichungen
    assert a.zelle == "kanal/Shop A/db:DB I"
    assert (a.erwartet, a.berechnet, a.differenz) == (
        Decimal("48.41"),
        Decimal("48.40"),
        Decimal("-0.01"),
    )
    assert "Excel 48.41, Plattform 48.40, Differenz -0.01" in ergebnis.bericht()


def test_geaenderte_rohdaten_fuehren_zu_abweichungen(kopie: Path) -> None:
    _ersetze(
        kopie / "daten.csv", "Shop A;A-1;;100.00;netto;", "Shop A;A-1;;100.01;netto;"
    )
    ergebnis = vergleiche_monat(kopie)
    zellen = {a.zelle for a in ergebnis.abweichungen}
    assert {"gesamt//erloese", "kanal/Shop A/erloese", "artikel/A-1/erloese"} <= zellen
    assert ergebnis.verglichen == 25


def test_nicht_berechnete_zelle_wird_gemeldet(kopie: Path) -> None:
    with (kopie / "erwartet.csv").open("a", encoding="utf-8") as f:
        f.write("artikel;A-9;erloese;1.00\n")
    (a,) = vergleiche_monat(kopie).abweichungen
    assert a.zelle == "artikel/A-9/erloese"
    assert a.berechnet is None
    assert "nicht berechnet" in a.zeile()


def test_zusaetzliche_berechnete_zellen_sind_keine_abweichung(kopie: Path) -> None:
    lines = (kopie / "erwartet.csv").read_text(encoding="utf-8").splitlines()
    (kopie / "erwartet.csv").write_text(
        "\n".join(z for z in lines if not z.startswith("artikel;A-2")) + "\n",
        encoding="utf-8",
    )
    ergebnis = vergleiche_monat(kopie)
    assert ergebnis.ok
    assert ergebnis.zusaetzlich == 5


def test_rundung_halb_nach_oben_wie_excel(kopie: Path) -> None:
    # 0,005 netto ist ein Halb-Fall: Excel rundet weg von der Null, also 0,01 (nicht 0,00).
    (kopie / "daten.csv").write_text(
        "kanal;artikel;kostenart;betrag;basis;steuersatz\nK;X;;0.005;netto;\n",
        encoding="utf-8",
    )
    assert berechne_zellen(kopie)["gesamt//erloese"] == Decimal("0.01")


def test_zahlen_sind_decimal(kopie: Path) -> None:
    assert all(isinstance(w, Decimal) for w in berechne_zellen(kopie).values())


@pytest.mark.parametrize(
    ("datei", "inhalt", "teil"),
    [
        ("erwartet.csv", "ebene;schluessel;feld;wert\nquatsch;;erloese;1\n", "Ebene"),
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
    ],
)
def test_fehlerhafte_referenzordner_werden_abgelehnt(
    kopie: Path, datei: str, inhalt: str, teil: str
) -> None:
    (kopie / datei).write_text(inhalt, encoding="utf-8")
    with pytest.raises(ReferenzFehler, match=teil):
        vergleiche_monat(kopie)


def test_fehlende_datei(kopie: Path) -> None:
    (kopie / "stufen.csv").unlink()
    with pytest.raises(ReferenzFehler, match="fehlt"):
        vergleiche_monat(kopie)


def test_kostenart_ohne_stufe_blockiert(kopie: Path) -> None:
    _ersetze(kopie / "kostenarten.csv", "Miete;DB II\n", "")
    from calc.stufen import StufenFehler

    with pytest.raises(StufenFehler):
        vergleiche_monat(kopie)
