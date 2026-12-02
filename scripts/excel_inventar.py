"""Inventar einer Excel-Datei als Markdown (T-001).

Liest alle Blätter mit openpyxl (Formeln und gespeicherte Werte) und schreibt
je Blatt: Zellen mit Formel, Wert und Zahlenformat, harte Werte in
Formelbereichen, Rundungsaufrufe, Bezüge auf andere Blätter, Fehlerwerte und
Formeln ohne gespeicherten Wert. Dazu die Arbeitsmappen-Einstellungen, vor
allem „Genauigkeit wie angezeigt“.

Nutzung (im Repo-Root):
    uv run python scripts/excel_inventar.py datei.xlsx [-o data/inventar/name.md]

Die Ausgabe enthält Daten aus der Quelldatei und darf nur nach data/ (im
Repo ignoriert). Andere Zielpfade werden abgelehnt. Die Datei wird nur
gelesen, nie verändert.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.worksheet.formula import ArrayFormula

REPO = Path(__file__).resolve().parent.parent
DATA_DIR = REPO / "data"

MAX_TEXT = 300  # längere Formeln und Werte werden in der Tabelle gekürzt

# Rundungs- und Abschneidefunktionen, englisch (so speichert Excel sie) und deutsch.
RUNDUNG = (
    "ROUND|ROUNDUP|ROUNDDOWN|MROUND|CEILING|FLOOR|TRUNC|INT"
    "|RUNDEN|AUFRUNDEN|ABRUNDEN|VRUNDEN|OBERGRENZE|UNTERGRENZE|KÜRZEN|GANZZAHL"
)
RUNDUNG_RE = re.compile(rf"(?<![A-Za-z0-9_.])({RUNDUNG})\s*\(", re.IGNORECASE)

# Bezug auf ein anderes Blatt: 'Blatt Name'!A1 oder Blatt!A1 (auch mit Arbeitsmappe davor).
BLATTBEZUG_RE = re.compile(
    r"(?:\[[^\]]+\])?(?:'((?:[^']|'')+)'|([A-Za-z0-9_.ÄÖÜäöüß]+))!"
)

FEHLERWERTE = {"#DIV/0!", "#N/A", "#NAME?", "#NULL!", "#NUM!", "#REF!", "#VALUE!"}
ZAHL = (int, float)


def _kuerze(text: str) -> str:
    text = text.replace("\r", " ").replace("\n", " ")
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


def _zelle(text: object) -> str:
    """Markdown-Tabellenzelle: Pipes maskieren, Umbrüche entfernen, kürzen."""
    return _kuerze(str(text)).replace("|", "\\|")


def _formel_text(wert: object) -> str | None:
    """Formeltext einer Zelle (mit führendem =) oder None bei Konstanten."""
    if isinstance(wert, ArrayFormula):
        text = wert.text or ""
        return text if text.startswith("=") else "=" + text
    if isinstance(wert, str) and wert.startswith("=") and len(wert) > 1:
        return wert
    return None


def _wert_text(wert: object) -> str:
    return "" if wert is None else repr(wert) if isinstance(wert, float) else str(wert)


def _blatt_ziele(formel: str, eigenes_blatt: str) -> list[str]:
    ziele = []
    for m in BLATTBEZUG_RE.finditer(formel):
        name = (m.group(1) or m.group(2)).replace("''", "'")
        if name != eigenes_blatt:
            ziele.append(name)
    return ziele


def _tabelle(kopf: list[str], zeilen: list[list[str]]) -> list[str]:
    ausgabe = [
        "| " + " | ".join(kopf) + " |",
        "|" + "|".join("---" for _ in kopf) + "|",
    ]
    ausgabe += ["| " + " | ".join(z) + " |" for z in zeilen]
    return ausgabe


def _sha256(pfad: Path) -> str:
    h = hashlib.sha256()
    with pfad.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _harte_werte(blatt: Any, formeln: dict[str, str]) -> list[tuple[str, Any, str]]:
    """Zahlenkonstanten, die wie überschriebene Formeln aussehen (Heuristik).

    - Spalte: Mindestens die Hälfte der Zahlenzellen einer Spalte sind Formeln;
      jede Zahlenkonstante darin ist auffällig (eingetippter Wert in einer
      Formelspalte).
    - Zeile: Eine Zahlenkonstante, die links und rechts direkt neben Formeln
      steht (eingetippter Wert mitten in einer Formelzeile). Eingabespalten
      neben Formelspalten gelten bewusst nicht als auffällig.
    """
    spalten: dict[int, list[tuple[Any, bool]]] = defaultdict(list)
    for zeile in blatt.iter_rows():
        for z in zeile:
            if z.value is None:
                continue
            ist_formel = z.coordinate in formeln
            if ist_formel or (
                isinstance(z.value, ZAHL) and not isinstance(z.value, bool)
            ):
                spalten[z.column].append((z, ist_formel))
    gefunden: dict[str, tuple[Any, str]] = {}
    for eintraege in spalten.values():
        anzahl_formeln = sum(1 for _, f in eintraege if f)
        if anzahl_formeln == 0 or anzahl_formeln * 2 < len(eintraege):
            continue
        for z, ist_formel in eintraege:
            if not ist_formel:
                gefunden.setdefault(z.coordinate, (z.value, "Spalte"))
    for eintraege in spalten.values():
        for z, ist_formel in eintraege:
            if ist_formel or z.column < 2:
                continue
            links = blatt.cell(row=z.row, column=z.column - 1).coordinate in formeln
            rechts = blatt.cell(row=z.row, column=z.column + 1).coordinate in formeln
            if links and rechts:
                gefunden.setdefault(z.coordinate, (z.value, "Zeile"))
    return sorted(
        ((k, w, a) for k, (w, a) in gefunden.items()),
        key=lambda t: (blatt[t[0]].row, blatt[t[0]].column),
    )


def inventar(pfad: Path) -> str:
    """Erzeugt das Inventar als Markdown-Text."""
    wb_formeln = openpyxl.load_workbook(pfad, data_only=False)
    wb_werte = openpyxl.load_workbook(pfad, data_only=True)
    zeilen: list[str] = []
    add = zeilen.append

    add(f"# Excel-Inventar: {pfad.name}")
    add("")
    add(
        "> Enthält Daten aus der Quelldatei. Nur unter `data/` ablegen, nie einchecken "
        "(Regel: keine echten Daten im Repo)."
    )
    add("")
    add(
        f"- Datei: `{pfad.name}`, {pfad.stat().st_size} Bytes, SHA-256 `{_sha256(pfad)}`"
    )

    # Arbeitsmappe ------------------------------------------------------------------
    rechnen = wb_formeln.calculation
    voll = getattr(rechnen, "fullPrecision", None)
    add("")
    add("## Arbeitsmappe")
    add("")
    if voll is False:
        add(
            "- **Genauigkeit wie angezeigt: AN** (`fullPrecision=0`). Excel rechnet mit den "
            "gerundeten Anzeigewerten statt mit den vollen Werten. Das verändert Ergebnisse "
            "und muss im Abgleich nachgebildet werden."
        )
    else:
        add(
            "- Genauigkeit wie angezeigt: aus (volle Genauigkeit)."
            + ("" if voll is not None else " (Einstellung nicht gesetzt, Standard)")
        )
    add(
        f"- Berechnungsmodus: `{getattr(rechnen, 'calcMode', None) or 'auto (Standard)'}`"
    )
    add(f"- Iterative Berechnung: `{bool(getattr(rechnen, 'iterate', False))}`")
    add(f"- Datumssystem: `{'1904' if wb_formeln.epoch.year == 1904 else '1900'}`")
    externe = getattr(wb_formeln, "_external_links", [])
    add(
        f"- Externe Verknüpfungen: {len(externe)}"
        + (" (Bezüge auf andere Dateien!)" if externe else "")
    )
    namen = getattr(wb_formeln, "defined_names", {})
    if namen:
        add("")
        add("Definierte Namen:")
        add("")
        for name in sorted(namen):
            add(f"- `{name}` = `{_zelle(getattr(namen[name], 'attr_text', ''))}`")

    # Pro Blatt sammeln ---------------------------------------------------------------
    verweise: Counter[tuple[str, str]] = Counter()
    beispiele: dict[tuple[str, str], str] = {}
    abschnitte: list[list[str]] = []
    uebersicht: list[list[str]] = []

    for blatt in wb_formeln.worksheets:
        werte_blatt = wb_werte[blatt.title]
        formeln: dict[str, str] = {}
        konstanten = 0
        for zeile in blatt.iter_rows():
            for z in zeile:
                if z.value is None:
                    continue
                f = _formel_text(z.value)
                if f is not None:
                    formeln[z.coordinate] = f
                else:
                    konstanten += 1
        uebersicht.append(
            [
                _zelle(blatt.title),
                blatt.sheet_state,
                _zelle(blatt.dimensions),
                str(len(formeln)),
                str(konstanten),
                str(len(blatt.merged_cells.ranges)),
            ]
        )

        a: list[str] = []
        a.append(f"## Blatt: {blatt.title}")
        a.append("")
        a.append(
            f"Bereich `{blatt.dimensions}`, {len(formeln)} Formeln, {konstanten} Konstanten, "
            f"Sichtbarkeit `{blatt.sheet_state}`."
        )

        # Formeln mit Wert und Zahlenformat
        a.append("")
        a.append("### Zellen mit Formel")
        a.append("")
        if formeln:
            reihe = []
            for koordinate, formel in formeln.items():
                gespeichert = werte_blatt[koordinate].value
                reihe.append(
                    [
                        koordinate,
                        f"`{_zelle(formel)}`",
                        _zelle(_wert_text(gespeichert))
                        if gespeichert is not None
                        else "*(kein Wert)*",
                        f"`{_zelle(blatt[koordinate].number_format)}`",
                    ]
                )
            a += _tabelle(
                ["Zelle", "Formel", "Gespeicherter Wert", "Zahlenformat"], reihe
            )
        else:
            a.append("Keine Formeln.")

        # Harte Werte in Formelbereichen
        a.append("")
        a.append("### Harte Werte in Formelbereichen")
        a.append("")
        harte = _harte_werte(blatt, formeln)
        if harte:
            a.append(
                "Zahlenkonstanten in Spalten oder Zeilen, die überwiegend Formeln enthalten (Heuristik):"
            )
            a.append("")
            a += _tabelle(
                ["Zelle", "Wert", "Zahlenformat", "Auffällig in"],
                [
                    [
                        k,
                        _zelle(_wert_text(w)),
                        f"`{_zelle(blatt[k].number_format)}`",
                        art,
                    ]
                    for k, w, art in harte
                ],
            )
        else:
            a.append("Keine gefunden.")

        # Rundungsaufrufe
        a.append("")
        a.append("### Rundungsaufrufe")
        a.append("")
        runden = [
            (k, f, [m.group(1).upper() for m in RUNDUNG_RE.finditer(f)])
            for k, f in formeln.items()
            if RUNDUNG_RE.search(f)
        ]
        if runden:
            a += _tabelle(
                ["Zelle", "Funktion(en)", "Formel"],
                [
                    [k, ", ".join(sorted(set(fn))), f"`{_zelle(f)}`"]
                    for k, f, fn in runden
                ],
            )
        else:
            a.append("Keine.")

        # Bezüge auf andere Blätter
        a.append("")
        a.append("### Bezüge auf andere Blätter")
        a.append("")
        eigene: Counter[str] = Counter()
        for k, f in formeln.items():
            for ziel in _blatt_ziele(f, blatt.title):
                eigene[ziel] += 1
                verweise[(blatt.title, ziel)] += 1
                beispiele.setdefault((blatt.title, ziel), f"{k}: {f}")
        if eigene:
            a += _tabelle(
                ["Zielblatt", "Formeln", "Beispiel"],
                [
                    [_zelle(z), str(n), f"`{_zelle(beispiele[(blatt.title, z)])}`"]
                    for z, n in sorted(eigene.items())
                ],
            )
        else:
            a.append("Keine.")

        # Fehlerwerte und Formeln ohne gespeicherten Wert
        a.append("")
        a.append("### Fehlerwerte und fehlende Werte")
        a.append("")
        fehler = [
            (k, werte_blatt[k].value)
            for k in formeln
            if werte_blatt[k].value in FEHLERWERTE
        ]
        ohne_wert = [k for k in formeln if werte_blatt[k].value is None]
        if fehler:
            a.append("Fehlerwerte:")
            a.append("")
            a += _tabelle(["Zelle", "Fehler"], [[k, str(w)] for k, w in fehler])
            a.append("")
        if ohne_wert:
            a.append(
                f"{len(ohne_wert)} Formeln ohne gespeicherten Wert (Datei nie in Excel berechnet "
                f"und gespeichert?): {', '.join(ohne_wert[:30])}{' …' if len(ohne_wert) > 30 else ''}"
            )
        if not fehler and not ohne_wert:
            a.append("Keine.")

        # Zahlenformate
        a.append("")
        a.append("### Zahlenformate")
        a.append("")
        formate: Counter[str] = Counter()
        for zeile in blatt.iter_rows():
            for z in zeile:
                if z.value is not None and z.number_format != "General":
                    formate[z.number_format] += 1
        if formate:
            a += _tabelle(
                ["Zahlenformat", "Zellen"],
                [[f"`{_zelle(fmt)}`", str(n)] for fmt, n in formate.most_common()],
            )
        else:
            a.append("Nur Standardformat.")
        abschnitte.append(a)

    # Gesamtübersicht -----------------------------------------------------------------
    add("")
    add("## Blätter")
    add("")
    zeilen += _tabelle(
        [
            "Blatt",
            "Sichtbarkeit",
            "Bereich",
            "Formeln",
            "Konstanten",
            "Verbundene Zellen",
        ],
        uebersicht,
    )
    add("")
    add("## Bezüge zwischen Blättern")
    add("")
    if verweise:
        zeilen += _tabelle(
            ["Von", "Nach", "Formeln"],
            [[_zelle(v), _zelle(n), str(c)] for (v, n), c in sorted(verweise.items())],
        )
    else:
        add("Keine Bezüge zwischen Blättern.")
    for a in abschnitte:
        add("")
        zeilen += a
    add("")
    return "\n".join(zeilen)


def schreibe(xlsx: Path, ausgabe: Path) -> Path:
    """Schreibt das Inventar nach `ausgabe`; nur unter data/ erlaubt."""
    ziel = ausgabe.resolve()
    if not ziel.is_relative_to(DATA_DIR.resolve()):
        raise ValueError(
            f"Ausgabe nur unter {DATA_DIR} erlaubt (echte Daten gehören nicht ins Repo): {ziel}"
        )
    text = inventar(xlsx)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(text, encoding="utf-8")
    return ziel


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inventar einer Excel-Datei als Markdown"
    )
    parser.add_argument("xlsx", type=Path, help="Excel-Datei (.xlsx), wird nur gelesen")
    parser.add_argument(
        "-o",
        "--ausgabe",
        type=Path,
        help="Zieldatei unter data/ (Standard: data/inventar/<name>.md)",
    )
    args = parser.parse_args(argv)
    if not args.xlsx.is_file():
        print(f"Datei nicht gefunden: {args.xlsx}", file=sys.stderr)
        return 2
    ausgabe = args.ausgabe or DATA_DIR / "inventar" / f"{args.xlsx.stem}.md"
    try:
        ziel = schreibe(args.xlsx, ausgabe)
    except ValueError as fehler:
        print(fehler, file=sys.stderr)
        return 2
    print(ziel)
    return 0


if __name__ == "__main__":
    sys.exit(main())
