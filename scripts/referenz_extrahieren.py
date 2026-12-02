"""Referenzmonate aus der Excel RETOUREN_OVERVIEW extrahieren (T-003, T-058).

Schreibt je Monat einen Ordner mit ``parameter.csv``, ``vorgaenge.csv`` und ``erwartet.csv``
im Format von ``calc/abgleich_vorgaenge.py``. Die Excel-Werte der Zeilen (gespeicherte
Ergebnisse) werden als Erwartung übernommen, die Summen daraus auf den Cent gerundet.

Nutzung (im Repo-Root):
    uv run python scripts/referenz_extrahieren.py "<datei>.xlsx" --monat 2026-01 --monat 2026-03

Die Ausgabe sind echte Geschäftsdaten (Beträge, Artikelnummern, Lieferländer). Sie darf nur
nach ``data/referenz/`` (im Repo ignoriert); andere Ziele werden abgelehnt. Belegnummern werden
mit einem lokalen, zufälligen Salz gehasht (``data/referenz/.salt``), Kunden- und
Auftragsnummern werden gar nicht übernommen. Danach: ``REFERENZ_DIR=data/referenz uv run pytest
tests/test_golden_vorgaenge.py``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import secrets
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

import openpyxl

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(
        0, str(REPO)
    )  # damit "calc" beim Start per Skriptpfad gefunden wird
DATA_DIR = REPO / "data"
STANDARD_AUSGABE = DATA_DIR / "referenz"
# Die Excel rechnet für diese Kanäle bis einschließlich 30.04.2026 keinen Rückversand
# (docs/rechenlogik.md, Abschnitt 9, Punkt 10). Diese Monate bekommen die Parameterzeilen
# „ohne_rueckversand;<Kanal>;1“ von selbst; ohne sie gäbe es im Abgleich viele Abweichungen.
OHNE_RUECKVERSAND_KANAELE = ("Shopify", "AVO")
OHNE_RUECKVERSAND_BIS = (
    2026,
    4,
)  # letzter Monat (Jahr, Monat), Gültigkeit bis 2026-04-30

BASIS_SPALTEN = (
    "Belegnummer",
    "MP",
    "Artikelnummer",
    "Land",
    "SUMME",
    "MENGE_Liefer",
    "Menge_Retouren",
    "EK €",
    "Gesamt SLS",
    "Monat",
    "Jahr",
)
ERWARTET_SPALTEN = {
    "netto_behalten": "Netto behalten €",
    "provision": "Provision €",
    "ek_behalten": "EK behalten €",
    "sls_hinversand": "SLS Hinversand €",
    "retourenkosten": "Retourenkosten €",
    "db": "DB €",
}
FELDER = tuple(ERWARTET_SPALTEN)
EBENEN = ("gesamt", "kanal", "land", "artikel")


class ExtraktionsFehler(ValueError):
    """Die Excel hat nicht die erwartete Gestalt."""


def _text(wert: object) -> str:
    """Zahlen ohne überflüssiges „.0“, sonst der Text."""
    if isinstance(wert, float) and wert.is_integer():
        return str(int(wert))
    return "" if wert is None else str(wert).strip()


def _dec(wert: object, ort: str) -> Decimal:
    if isinstance(wert, bool) or not isinstance(wert, int | float):
        raise ExtraktionsFehler(f"{ort}: Zahl erwartet, gefunden {wert!r}")
    return Decimal(repr(wert))


def _dec_zahl(wert: object, ort: str) -> str:
    return str(_dec(wert, ort))


def parameter(blatt: Any) -> list[tuple[str, str, str]]:
    """Kostensätze aus dem Blatt tbl_Kosten, gesucht über die Beschriftungen in Spalte A."""
    zeilen = list(blatt.iter_rows(min_row=1, max_row=60, max_col=2, values_only=True))
    ergebnis: list[tuple[str, str, str]] = []

    def suche(praefix: str, ab: int = 0) -> int:
        for i in range(ab, len(zeilen)):
            a = zeilen[i][0]
            if isinstance(a, str) and a.strip().startswith(praefix):
                return i
        raise ExtraktionsFehler(f"tbl_Kosten: Beschriftung „{praefix}“ nicht gefunden")

    i = suche("SLS-Bearbeitung")
    ergebnis.append(
        ("bearbeitung", "", _dec_zahl(zeilen[i][1], f"tbl_Kosten B{i + 1}"))
    )

    i = suche("Land")
    j = i + 1
    while j < len(zeilen) and not (
        isinstance(zeilen[j][0], str) and zeilen[j][0].startswith("Sonstige")
    ):
        if isinstance(zeilen[j][0], str) and isinstance(zeilen[j][1], int | float):
            ergebnis.append(
                (
                    "rueckversand",
                    zeilen[j][0].strip(),
                    _dec_zahl(zeilen[j][1], f"B{j + 1}"),
                )
            )
        j += 1
    if j >= len(zeilen):
        raise ExtraktionsFehler(
            "tbl_Kosten: Zeile „Sonstige / unbekannt“ nicht gefunden"
        )
    ergebnis.append(
        ("rueckversand", "Sonstige", _dec_zahl(zeilen[j][1], f"tbl_Kosten B{j + 1}"))
    )

    i = suche("MP")
    j = i + 1
    while j < len(zeilen) and isinstance(zeilen[j][0], str) and zeilen[j][0].strip():
        ergebnis.append(
            ("provision", zeilen[j][0].strip(), _dec_zahl(zeilen[j][1], f"B{j + 1}"))
        )
        j += 1

    i = suche("Umsatzsteuer")
    k = suche("Satz", i)
    ergebnis.append(("ust", "", _dec_zahl(zeilen[k][1], f"tbl_Kosten B{k + 1}")))
    return ergebnis


class Pseudonymisierer:
    """Belegnummer -> stabiles Kürzel (HMAC mit lokalem Salz), nicht umkehrbar ohne Salz."""

    def __init__(self, salz: bytes):
        self.salz = salz

    def __call__(self, wert: str) -> str:
        return (
            "b-" + hmac.new(self.salz, wert.encode(), hashlib.sha256).hexdigest()[:12]
        )


def lade_salz(ordner: Path) -> bytes:
    pfad = ordner / ".salt"
    if not pfad.exists():
        ordner.mkdir(parents=True, exist_ok=True)
        pfad.write_text(secrets.token_hex(16), encoding="ascii")
    return pfad.read_text(encoding="ascii").strip().encode()


def extrahiere(
    blatt: Any, monate: list[tuple[int, int]], pseudo: Pseudonymisierer
) -> dict[tuple[int, int], list[dict[str, str]]]:
    """Zeilen je (Jahr, Monat) aus dem Blatt Vorgänge."""
    kopf: dict[str, int] = {}
    je_monat: dict[tuple[int, int], list[dict[str, str]]] = {m: [] for m in monate}
    for i, zeile in enumerate(blatt.iter_rows(values_only=True)):
        if i == 0:
            kopf = {str(v): k for k, v in enumerate(zeile) if v is not None}
            fehlend = [
                c for c in (*BASIS_SPALTEN, *ERWARTET_SPALTEN.values()) if c not in kopf
            ]
            if fehlend:
                raise ExtraktionsFehler(
                    f"Vorgänge: Spalte(n) fehlen: {', '.join(fehlend)}"
                )
            continue
        monat = zeile[kopf["Monat"]]
        jahr = zeile[kopf["Jahr"]]
        if not isinstance(monat, int | float) or not isinstance(jahr, int | float):
            continue
        schluessel = (int(jahr), int(monat))
        if schluessel not in je_monat:
            continue
        ort = f"Vorgänge Zeile {i + 1}"
        sls = zeile[kopf["Gesamt SLS"]]
        ausgabe = {
            "excel_zeile": str(i + 1),
            "beleg": pseudo(_text(zeile[kopf["Belegnummer"]])),
            "kanal": _text(zeile[kopf["MP"]]),
            "artikelnummer": _text(zeile[kopf["Artikelnummer"]]),
            "land": _text(zeile[kopf["Land"]]),
            "summe_brutto": _dec_zahl(zeile[kopf["SUMME"]], ort),
            "menge_liefer": _dec_zahl(zeile[kopf["MENGE_Liefer"]], ort),
            "retoure_roh": _dec_zahl(zeile[kopf["Menge_Retouren"]], ort),
            "ek_stueck": _dec_zahl(zeile[kopf["EK €"]], ort),
            "sls_je_artikel": "" if sls is None or sls == "" else _dec_zahl(sls, ort),
        }
        for feld, spalte in ERWARTET_SPALTEN.items():
            ausgabe[f"erwartet_{feld}"] = _dec_zahl(zeile[kopf[spalte]], ort)
        je_monat[schluessel].append(ausgabe)
    return je_monat


def summen(
    zeilen: list[dict[str, str]],
) -> list[tuple[str, str, str, Decimal, Decimal]]:
    """Excel-Summen je Ebene und Feld: auf den Cent gerundet (halb weg von null) und roh."""
    from calc.rundung import runde

    s: dict[tuple[str, str, str], Decimal] = defaultdict(lambda: Decimal(0))
    for z in zeilen:
        schluessel = {
            "gesamt": "",
            "kanal": z["kanal"],
            "land": z["land"],
            "artikel": z["artikelnummer"],
        }
        for ebene in EBENEN:
            for feld in FELDER:
                s[(ebene, schluessel[ebene], feld)] += Decimal(z[f"erwartet_{feld}"])
    return [(e, k, f, runde(w), w) for (e, k, f), w in sorted(s.items())]


def ohne_rueckversand_fuer(
    jahr: int, monat: int, zusaetzlich: list[str] | None = None
) -> list[str]:
    """Kanäle ohne Rückversand für diesen Monat: die festen bis April 2026 plus die angegebenen."""
    kanaele = (
        list(OHNE_RUECKVERSAND_KANAELE)
        if (jahr, monat) <= OHNE_RUECKVERSAND_BIS
        else []
    )
    return kanaele + [k for k in (zusaetzlich or []) if k not in kanaele]


def schreibe_monat(
    ordner: Path,
    zeilen: list[dict[str, str]],
    params: list[tuple[str, str, str]],
    ohne_rueckversand: list[str] | None = None,
) -> None:
    ordner.mkdir(parents=True, exist_ok=True)
    with (ordner / "parameter.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["art", "schluessel", "wert"])
        w.writerows(params)
        for kanal in ohne_rueckversand or []:
            w.writerow(["ohne_rueckversand", kanal, "1"])
    spalten = [
        "excel_zeile",
        "beleg",
        "kanal",
        "artikelnummer",
        "land",
        "summe_brutto",
        "menge_liefer",
        "retoure_roh",
        "ek_stueck",
        "sls_je_artikel",
        *(f"erwartet_{f}" for f in FELDER),
    ]
    with (ordner / "vorgaenge.csv").open("w", encoding="utf-8", newline="") as f:
        dw = csv.DictWriter(f, fieldnames=spalten, delimiter=";")
        dw.writeheader()
        dw.writerows(zeilen)
    with (ordner / "erwartet.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["ebene", "schluessel", "feld", "wert", "roh"])
        for ebene, schluessel, feld, wert, roh in summen(zeilen):
            w.writerow([ebene, schluessel, feld, f"{wert:.2f}", roh])


def _monat(text: str) -> tuple[int, int]:
    try:
        jahr, monat = text.split("-")
        j, m = int(jahr), int(monat)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"Monat im Format JJJJ-MM erwartet: {text}"
        ) from None
    if not 1 <= m <= 12:
        raise argparse.ArgumentTypeError(f"Monat außerhalb 1 bis 12: {text}")
    return j, m


def extrahiere_datei(
    xlsx: Path,
    monate: list[tuple[int, int]],
    ausgabe: Path,
    ohne_rueckversand: list[str] | None = None,
) -> list[Path]:
    """Liest die Excel und schreibt je Monat einen Ordner; nur unter data/ erlaubt."""
    ziel = ausgabe.resolve()
    if not ziel.is_relative_to(DATA_DIR.resolve()):
        raise ValueError(
            f"Ausgabe nur unter {DATA_DIR} erlaubt (echte Daten gehören nicht ins Repo): {ziel}"
        )
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    for name in ("Vorgänge", "tbl_Kosten"):
        if name not in wb.sheetnames:
            raise ExtraktionsFehler(f"Blatt „{name}“ fehlt")
    params = parameter(wb["tbl_Kosten"])
    pseudo = Pseudonymisierer(lade_salz(ziel))
    je_monat = extrahiere(wb["Vorgänge"], monate, pseudo)
    ordner = []
    for (jahr, monat), zeilen in je_monat.items():
        if not zeilen:
            raise ExtraktionsFehler(f"Keine Zeilen für {jahr}-{monat:02d}")
        pfad = ziel / f"{jahr}-{monat:02d}"
        schreibe_monat(
            pfad, zeilen, params, ohne_rueckversand_fuer(jahr, monat, ohne_rueckversand)
        )
        ordner.append(pfad)
    return ordner


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Referenzmonate aus der Excel extrahieren"
    )
    parser.add_argument("xlsx", type=Path)
    parser.add_argument(
        "--monat", type=_monat, action="append", required=True, help="JJJJ-MM"
    )
    parser.add_argument("-o", "--ausgabe", type=Path, default=STANDARD_AUSGABE)
    parser.add_argument(
        "--ohne-rueckversand",
        action="append",
        default=[],
        metavar="KANAL",
        help="zusätzlicher Kanal ohne Rückversand (mehrfach); Shopify und AVO sind bis April 2026 schon voreingestellt",
    )
    args = parser.parse_args(argv)
    if not args.xlsx.is_file():
        print(f"Datei nicht gefunden: {args.xlsx}", file=sys.stderr)
        return 2
    try:
        for pfad in extrahiere_datei(
            args.xlsx, args.monat, args.ausgabe, args.ohne_rueckversand
        ):
            print(pfad)
    except (ValueError, ExtraktionsFehler) as fehler:
        print(fehler, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
