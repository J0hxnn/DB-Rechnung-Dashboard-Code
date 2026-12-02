"""Vorgänge aus den Importen bauen und gegen die Excel abgleichen (T-134, B35).

Aus den Datenzeilen eines WaWi-Imports (Verkäufe und Retouren), dem Artikelstamm (EK je Stil-Nummer)
und den SLS-Rechnungen (Land, Versand je Artikel) entstehen die Vorgänge für `calc.vorgang`, genau
die Eingaben, die die Excel aus ihren Rohdaten bildet:

- Beleg, Kanal, Artikelnummer, Summe brutto, Liefermenge, rohe Retourenmenge: aus dem WaWi-Import
  (`wawi_eingaben`).
- EK je Stück: `stammdaten.ek_stueck_am` (erste 11 Zeichen der Artikelnummer, Artikel 1000 = 0).
- Land und Versand je Artikel: aus `sls_je_beleg` (Vorgangs-Belegnummer = SLS-Auftragsnummer, erster
  Treffer); ohne Treffer „unbekannt“ und kein Versand. Artikel 1000 hat kein Land und keinen Versand.

Der Abgleich schreibt diese Vorgänge im Referenzformat (`calc/abgleich_vorgaenge.py`) in einen
Ordner; Parameter (tbl_Kosten) und die Excel-Werte der Zeilen kommen aus dem Referenzmonat. Danach
rechnet `vergleiche_vorgaenge` und nennt jede Abweichung. Referenzmonate liegen nur lokal
(`data/referenz/`), nie im Repo.
"""

import csv
import shutil
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from calc.abgleich_vorgaenge import FELDER, VorgangsAbgleich, vergleiche_vorgaenge
from calc.vorgang import Vorgang

from .models import Datenzeile
from .stammdaten import ARTIKEL_VERSAND, ek_stueck_am
from .wawi_eingaben import eingaben

NULL = Decimal(0)
UNBEKANNTES_LAND = "unbekannt"
KUERZEL_JE_KANAL = {  # Kanalname -> Kürzel der Provisionssätze in tbl_Kosten der Excel
    "Avocado Store": "AVO",
    "Shopify": "Shopify",
    "About You": "AY",
    "Otto": "OTT",
    "Limango": "LIM",
    "Galeria": "GAL",
    "Bol": "BOL",
}


class SlsTreffer(Protocol):
    """Form des Ergebnisses von `apps.sls.verknuepfung.sls_je_beleg` (je_artikel, land)."""

    @property
    def je_artikel(self) -> Decimal: ...

    @property
    def land(self) -> str: ...


def baue_vorgaenge(
    verkaeufe: list[Datenzeile],
    retouren: list[Datenzeile],
    stichtag: date,
    sls_je_beleg: Callable[[list[str]], Mapping[str, SlsTreffer]],
    versand_als_zahl: bool = False,
) -> list[tuple[int, Vorgang]]:
    """[(Zeile in der Quelldatei, Vorgang)] in der Reihenfolge der Datei.

    `versand_als_zahl`: nur für den Abgleich von Monaten, in denen die Excel die Artikelnummer 1000
    als Zahl führt (Januar/Februar 2026, bekannter Excel-Fehler, siehe docs/rechenlogik.md): Dort
    setzt die Excel Umsatz und Menge der 1000-Zeilen auf 0. Die Plattform rechnet immer mit dem
    Versanderlös; alle anderen Zellen werden unverändert geprüft."""
    zeilen = eingaben(verkaeufe, retouren)
    sls = sls_je_beleg(sorted({e.beleg for e in zeilen if e.beleg}))
    ergebnis = []
    for e in zeilen:
        versand = e.artikelnummer == ARTIKEL_VERSAND
        info = None if versand else sls.get(e.beleg)
        ek = NULL if versand else (ek_stueck_am(e.artikelnummer, stichtag) or NULL)
        ergebnis.append(
            (
                e.zeile_nr,
                Vorgang(
                    beleg=e.beleg,
                    kanal=KUERZEL_JE_KANAL.get(e.kanal, e.kanal),
                    artikelnummer=e.artikelnummer,
                    summe_brutto=NULL
                    if versand and versand_als_zahl
                    else e.summe_brutto,
                    menge_liefer=NULL
                    if versand and versand_als_zahl
                    else e.menge_liefer,
                    retoure_roh=e.retoure_roh,
                    ek_stueck=ek,
                    sls_je_artikel=NULL
                    if versand
                    else (info.je_artikel if info else None),
                    land="" if versand else (info.land if info else UNBEKANNTES_LAND),
                ),
            )
        )
    return ergebnis


def schreibe_abgleich_ordner(
    vorgaenge: list[tuple[int, Vorgang]], referenz: Path, ziel: Path
) -> Path:
    """Schreibt `vorgaenge.csv` aus den gebauten Vorgängen; Parameter, Erwartung und die
    Excel-Werte je Zeile (in Dateireihenfolge) kommen aus dem Referenzmonat."""
    ziel.mkdir(parents=True, exist_ok=True)
    for name in ("parameter.csv", "erwartet.csv"):
        shutil.copyfile(referenz / name, ziel / name)
    with open(referenz / "vorgaenge.csv", newline="", encoding="utf-8") as f:
        ref = list(csv.DictReader(f, delimiter=";"))
    if len(ref) != len(vorgaenge):
        raise ValueError(
            f"{len(vorgaenge)} Vorgänge aus den Importen, aber {len(ref)} Zeilen in der Referenz"
        )
    kopf = [
        "excel_zeile", "beleg", "kanal", "artikelnummer", "land", "summe_brutto",
        "menge_liefer", "retoure_roh", "ek_stueck", "sls_je_artikel",
        *[f"erwartet_{feld}" for feld in FELDER],
    ]  # fmt: skip
    with open(ziel / "vorgaenge.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(kopf)
        for (zeile_nr, v), r in zip(vorgaenge, ref, strict=True):
            w.writerow(
                [
                    r["excel_zeile"], v.beleg, v.kanal, v.artikelnummer, v.land, v.summe_brutto,
                    v.menge_liefer, v.retoure_roh, v.ek_stueck,
                    "" if v.sls_je_artikel is None else v.sls_je_artikel,
                    *[r[f"erwartet_{feld}"] for feld in FELDER],
                ]
            )  # fmt: skip
    return ziel


def vergleiche_aus_importen(
    verkaeufe: list[Datenzeile],
    retouren: list[Datenzeile],
    stichtag: date,
    sls_je_beleg: Callable[[list[str]], Mapping[str, SlsTreffer]],
    referenz: Path,
    ziel: Path,
    versand_als_zahl: bool = False,
) -> VorgangsAbgleich:
    vorgaenge = baue_vorgaenge(
        verkaeufe, retouren, stichtag, sls_je_beleg, versand_als_zahl
    )
    return vergleiche_vorgaenge(schreibe_abgleich_ordner(vorgaenge, referenz, ziel))
